"""便签插件自测：python selftest.py

两段：
  1) notelib 纯函数单测（脏数据收敛、排序、派生标题）
  2) 假宿主 + 真进程的端到端（sdk 握手、读写私有配置、速记开窗）

端到端不依赖 MyLauncher 本体，用本地 HTTP 假装网关，测的是
「插件进程 + sdk + handler」这条真实链路。
"""

import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import notelib

HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN = "selftest-token"
failures = []


def check(name, cond, detail=""):
    if cond:
        print("  ok   %s" % name)
    else:
        failures.append(name)
        print("  FAIL %s %s" % (name, detail))


# ════════════════════════════════════════════
# 1) 数据层
# ════════════════════════════════════════════

print("1) normalize 收敛脏数据")
raw = {
    "notes": [
        {"id": "a", "title": "A", "body": "x", "color": "blue", "pinned": True},
        {"id": "a", "title": "重复 id"},
        {"id": ""},
        "不是对象",
        {"id": "b", "color": "rainbow-on-acid"},
    ]
}
state = notelib.normalize(raw)
check("保留 2 条", len(state["notes"]) == 2, len(state["notes"]))
check("非法颜色回落到默认", state["notes"][1]["color"] == notelib.DEFAULT_COLOR, state["notes"][1]["color"])
check("缺失标题补空串", state["notes"][1]["title"] == "")
check("pinned 归一为布尔", state["notes"][0]["pinned"] is True)
check("空输入可用", notelib.normalize(None) == {"version": 1, "notes": []})

print("2) 新建 / 打补丁 / 删除")
state = notelib.normalize({})
state, note = notelib.new_note(state, title="买菜", body="西红柿\n鸡蛋")
check("插入到最前", state["notes"][0]["id"] == note["id"])
check("id 12 位", len(note["id"]) == 12, note["id"])
check("时间戳齐全", bool(note["created_at"]) and bool(note["updated_at"]))
state, second = notelib.new_note(state, body="第二条")
check("新的在最前", state["notes"][0]["id"] == second["id"])
check("颜色默认黄", second["color"] == "yellow", second["color"])

patched = notelib.patch_note(state, note["id"], {"title": "买菜（改）", "pinned": True})
check("标题改掉", patched["title"] == "买菜（改）", patched["title"])
check("置顶生效", patched["pinned"] is True)
notelib.patch_note(state, note["id"], {"color": "不存在"})
check("非法颜色不动原值", patched["color"] == "yellow", patched["color"])
check("不存在的 id 返回 None", notelib.patch_note(state, "nope", {"title": "x"}) is None)
check("删除命中", notelib.delete_note(state, second["id"]) is True)
check("删除不存在的返回 False", notelib.delete_note(state, second["id"]) is False)

print("3) 派生标题与摘要")
check("有标题用标题", notelib.display_title({"title": "标题", "body": "x"}) == "标题")
check("无标题取正文首行", notelib.display_title({"title": "", "body": "\n  第一行  \n第二行"}) == "第一行")
check("全空给占位", notelib.display_title({"title": "", "body": "   "}) == notelib.EMPTY_TITLE)
long_line = "字" * 80
check("首行截断 40", len(notelib.display_title({"title": "", "body": long_line})) == 40)
check("摘要去掉重复标题",
      notelib.snippet({"title": "标题", "body": "标题后面的话"}) == "后面的话",
      notelib.snippet({"title": "标题", "body": "标题后面的话"}))

print("4) 排序与搜索")
state = notelib.normalize({})
state, old = notelib.new_note(state, title="旧便签")
time.sleep(0.01)
state, fresh = notelib.new_note(state, title="新便签", body="含有关键词 keyword")
state, pinned = notelib.new_note(state, title="置顶便签", body="普通内容")
notelib.patch_note(state, pinned["id"], {"pinned": True})
ordered = notelib.visible_notes(state)
check("置顶在最前", ordered[0]["id"] == pinned["id"], [n["title"] for n in ordered])
check("其余按更新时间倒序", ordered[1]["id"] == fresh["id"], [n["title"] for n in ordered])
check("搜索命中正文", [n["id"] for n in notelib.visible_notes(state, "KEYWORD")] == [fresh["id"]])
check("搜索无结果为空", notelib.visible_notes(state, "zzz") == [])
check("统计正确", notelib.stats(state) == {"total": 3, "pinned": 1}, notelib.stats(state))


# ════════════════════════════════════════════
# 2) 端到端：假宿主网关 + 真插件进程
# ════════════════════════════════════════════

class FakeHost:
    """只实现便签用到的三个宿主方法。"""

    def __init__(self):
        self.config = {}
        self.opened_window_at = None
        self.methods = []
        host_ref = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt, *args):
                return

            def _reply(self, payload):
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                if self.headers.get("X-Plugin-Token") != TOKEN:
                    self._reply({"ok": False, "error": "token 无效"})
                    return
                length = int(self.headers.get("Content-Length", "0") or 0)
                req = json.loads(self.rfile.read(length).decode("utf-8"))
                method = req.get("method")
                host_ref.methods.append(method)
                if method == "plugin_get_config":
                    self._reply({"ok": True, "data": host_ref.config})
                elif method == "plugin_set_config":
                    host_ref.config = (req.get("params") or {}).get("config") or {}
                    self._reply({"ok": True, "data": {"saved": True}})
                elif method == "plugin_open_window":
                    host_ref.opened_window_at = time.time()
                    self._reply({"ok": True, "data": {"label": "plugin-note", "reused": False}})
                else:
                    self._reply({"ok": False, "error": "unknown: %s" % method})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def post_json(url, payload, token=None):
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Plugin-Token"] = token
    req = urllib.request.Request(url, data=data, method="POST", headers=headers)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def wait_health(port, deadline=10.0):
    end = time.time() + deadline
    while time.time() < end:
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=0.5) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, OSError):
            time.sleep(0.15)
    return False


print("5) 端到端：进程 + sdk + 私有配置")
host = FakeHost()
plugin_port = free_port()
env = dict(os.environ)
env.update({
    "MYLAUNCHER_GATEWAY_URL": "http://127.0.0.1:%d" % host.port,
    "MYLAUNCHER_PLUGIN_TOKEN": TOKEN,
    "MYLAUNCHER_PLUGIN_ID": "note",
    "MYLAUNCHER_PLUGIN_DIR": HERE,
    "MYLAUNCHER_DATA_DIR": HERE,
    "MYLAUNCHER_PLUGIN_PORT": str(plugin_port),
})
proc = subprocess.Popen([sys.executable, "main.py"], cwd=HERE, env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
try:
    check("插件 10s 内 /health 就绪", wait_health(plugin_port))
    base = "http://127.0.0.1:%d/invoke" % plugin_port

    def invoke(method, params=None):
        res = post_json(base, {"id": 1, "method": method, "params": params or {}}, TOKEN)
        if not res.get("ok"):
            raise AssertionError("%s 失败: %s" % (method, res.get("error")))
        return res["data"]

    ping = invoke("ping")
    check("ping 返回自身 id", ping.get("plugin") == "note", ping)

    created = invoke("note.create", {"title": "端到端", "body": "第一行"})
    check("创建返回 note", created["note"]["title"] == "端到端", created["note"])
    check("落盘到宿主私有配置", len(host.config.get("notes") or []) == 1, host.config)
    note_id = created["note"]["id"]

    updated = invoke("note.update", {"id": note_id, "patch": {"body": "改过的正文", "pinned": True}})
    check("更新生效", updated["note"]["body"] == "改过的正文" and updated["note"]["pinned"] is True, updated["note"])
    check("更新已落盘", host.config["notes"][0]["body"] == "改过的正文")

    listed = invoke("note.state", {"query": "改过"})
    check("state 按关键词过滤", len(listed["notes"]) == 1 and listed["notes"][0]["id"] == note_id, listed)
    check("state 带派生标题", listed["notes"][0]["display_title"] == "端到端", listed["notes"][0])
    check("搜索不中返回空", invoke("note.state", {"query": "zzz"})["notes"] == [])

    quick = invoke("note.quick")
    check("速记新建便签", quick["note"]["id"] != note_id and len(quick["note"]["id"]) == 12, quick.get("note"))
    check("速记请求宿主开窗", quick["opened"] is True and host.opened_window_at is not None, quick)
    check("速记也落盘", len(host.config["notes"]) == 2, host.config)

    deleted = invoke("note.delete", {"id": note_id})
    check("删除后只剩速记那条", [n["id"] for n in deleted["notes"]] == [quick["note"]["id"]], deleted)

    try:
        invoke("note.update", {"id": "nope", "patch": {"title": "x"}})
        check("更新不存在应报错", False)
    except AssertionError as exc:
        check("更新不存在回传错误", "便签不存在" in str(exc), exc)

    try:
        invoke("note.create", {"title": "x" * 500})
        check("超长标题被截断", len(host.config["notes"][0]["title"]) <= notelib.MAX_TITLE)
    except AssertionError as exc:
        check("超长标题被截断", False, exc)
finally:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    host.server.shutdown()

print()
if failures:
    print("失败 %d 项：%s" % (len(failures), ", ".join(failures)))
    sys.exit(1)
print("全部通过")
