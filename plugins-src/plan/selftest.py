"""待办插件自测：python selftest.py

两段：
  1) planlib 纯函数单测（脏数据收敛、分组、排序、统计）
  2) 假宿主 + 真进程的端到端（sdk 握手、读写私有配置、增删改查）

分组用固定日期算（2026-11-27 是周五，本周日 2026-11-29），
不依赖跑测试当天是星期几，避免周一/周日跑出不同结果。
"""

import datetime
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import planlib

HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN = "selftest-token"
failures = []

FRIDAY = datetime.date(2026, 11, 27)


def check(name, cond, detail=""):
    if cond:
        print("  ok   %s" % name)
    else:
        failures.append(name)
        print("  FAIL %s %s" % (name, detail))


def make_task(title, due="", done=False, priority="normal", created="2026-11-01T09:00:00"):
    """直接造一条规范任务，省得每个用例都走 new_task。"""
    return {
        "id": planlib.new_id(),
        "title": title,
        "note": "",
        "priority": priority,
        "due": due,
        "done": done,
        "created_at": created,
        "updated_at": created,
        "done_at": "2026-11-26T18:00:00" if done else "",
    }


# ════════════════════════════════════════════
# 1) 数据层
# ════════════════════════════════════════════

print("1) normalize 收敛脏数据")
raw = {
    "tasks": [
        {"id": "aaaabbbbcccc", "title": "A", "priority": "high", "due": "2026-11-27", "done": True},
        {"id": "aaaabbbbcccc", "title": "重复 id"},
        {"id": "bad id!"},
        {"id": "dddd00001111", "priority": "urgent", "due": "2026-13-40"},
        "不是对象",
        {"id": "eeee11112222", "title": "", "done": "yes"},
    ]
}
state = planlib.normalize(raw)
check("保留 3 条（重复/非法 id/非对象被丢）", len(state["tasks"]) == 3, len(state["tasks"]))
check("非法优先级回落 normal", state["tasks"][1]["priority"] == "normal", state["tasks"][1]["priority"])
check("非法日期回落空串", state["tasks"][1]["due"] == "", state["tasks"][1]["due"])
check("缺标题补默认名", state["tasks"][2]["title"] == "未命名事项", state["tasks"][2]["title"])
check("done 只认布尔", state["tasks"][2]["done"] is False)
check("已完成但缺 done_at 补上", bool(state["tasks"][0]["done_at"]), state["tasks"][0])
check("空输入可用", planlib.normalize(None) == {"version": 1, "tasks": []})

print("2) 新建 / 补丁 / 完成 / 删除")
state = planlib.normalize({})
state, first = planlib.new_task(state, "写周报", due="2026-11-27")
check("插入到最前", state["tasks"][0]["id"] == first["id"])
check("id 12 位十六进制", len(first["id"]) == 12 and planlib._ID_RE.match(first["id"]), first["id"])
check("默认优先级 normal", first["priority"] == "normal")
check("空标题兜底", planlib.new_task(state, "   ")[1]["title"] == "未命名事项")

patched = planlib.patch_task(state, first["id"], {"title": "写周报（终版）", "priority": "high", "due": "2026-11-30"})
check("标题改掉", patched["title"] == "写周报（终版）", patched["title"])
check("优先级改掉", patched["priority"] == "high")
check("日期改掉", patched["due"] == "2026-11-30")
planlib.patch_task(state, first["id"], {"priority": "冒烟", "due": "2026-02-31"})
check("非法优先级不动原值", patched["priority"] == "high", patched["priority"])
check("非法日期收敛成空", patched["due"] == "", patched["due"])
check("不存在的 id 返回 None", planlib.patch_task(state, "nope", {"title": "x"}) is None)

done = planlib.set_done(state, first["id"], True)
check("标记完成", done["done"] is True and bool(done["done_at"]))
planlib.set_done(state, first["id"], False)
check("撤回完成清掉时间", done["done"] is False and done["done_at"] == "")

state, extra = planlib.new_task(state, "临时事项")
planlib.set_done(state, extra["id"], True)
check("清空已完成返回条数", planlib.clear_done(state) == 1)
check("清理后只剩未完成", len(state["tasks"]) == 2 and not any(t["done"] for t in state["tasks"]),
      [t["title"] for t in state["tasks"]])
check("删除命中", planlib.delete_task(state, first["id"]) is True)
check("删除不存在的返回 False", planlib.delete_task(state, first["id"]) is False)

print("3) 分组（锚点：2026-11-27 周五，本周日 2026-11-29）")
state = {"version": 1, "tasks": [
    make_task("逾期三天", due="2026-11-24"),
    make_task("今天到期", due="2026-11-27"),
    make_task("本周内", due="2026-11-29"),
    make_task("下周", due="2026-12-01"),
    make_task("没排期"),
    make_task("已做完", due="2026-11-25", done=True),
]}
snap = planlib.decorate(state, today=FRIDAY)
check("分组计数正确", snap["groups"] == {
    "overdue": 1, "today": 1, "week": 1, "later": 1, "someday": 1, "done": 1,
}, snap["groups"])
check("本周日仍算本周", [t["group"] for t in snap["tasks"] if t["title"] == "本周内"] == ["week"])
check("已完成排最后", snap["tasks"][-1]["title"] == "已做完", snap["tasks"][-1]["title"])

print("4) 排序：优先级 → 日期 → 创建时间")
state = {"version": 1, "tasks": [
    make_task("低-今天", due="2026-11-27", priority="low", created="2026-11-01T08:00:00"),
    make_task("中-无日期", priority="normal", created="2026-11-01T07:00:00"),
    make_task("高-下周", due="2026-12-01", priority="high", created="2026-11-01T09:00:00"),
    make_task("高-今天", due="2026-11-27", priority="high", created="2026-11-01T10:00:00"),
    make_task("高-今天早建", due="2026-11-27", priority="high", created="2026-11-01T05:00:00"),
]}
order = [t["title"] for t in planlib.decorate(state, today=FRIDAY)["tasks"]]
check("高优先级在前、同日按创建顺序",
      order == ["高-今天早建", "高-今天", "高-下周", "中-无日期", "低-今天"], order)

print("5) 统计")
state = {"version": 1, "tasks": [
    make_task("今天未做", due="2026-11-27"),
    make_task("今天已做", due="2026-11-27", done=True),
    make_task("逾期未做", due="2026-11-20"),
    make_task("以后", due="2026-12-10"),
]}
stats = planlib.decorate(state, today=FRIDAY)["stats"]
check("总数/待办/已完成", (stats["total"], stats["open"], stats["done"]) == (4, 3, 1), stats)
check("今日合计含已完成", stats["today_total"] == 2 and stats["today_done"] == 1, stats)
check("逾期数", stats["overdue"] == 1, stats)
check("today 字段回传当天", planlib.decorate(state, today=FRIDAY)["today"] == "2026-11-27")


# ════════════════════════════════════════════
# 6) 端到端：假宿主 + 真进程
# ════════════════════════════════════════════

class FakeHost:
    """只实现计划插件用到的两个宿主方法。"""

    def __init__(self):
        self.config = {}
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


def wait_health(port, timeout=10):
    deadline = time.time() + timeout
    url = "http://127.0.0.1:%d/health" % port
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=0.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.15)
    return False


print("6) 端到端：真进程 + 假宿主")
host = FakeHost()
plugin_port = free_port()
env = dict(os.environ)
env.update({
    "MYLAUNCHER_GATEWAY_URL": "http://127.0.0.1:%d" % host.port,
    "MYLAUNCHER_PLUGIN_TOKEN": TOKEN,
    "MYLAUNCHER_PLUGIN_ID": "plan",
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
    check("ping 返回自身 id", ping.get("plugin") == "plan", ping)

    created = invoke("plan.create", {"title": "端到端事项", "due": "2026-12-01", "priority": "high"})
    check("创建返回任务", created["task"]["title"] == "端到端事项", created.get("task"))
    check("落盘到宿主私有配置", len(host.config.get("tasks") or []) == 1, host.config)
    task_id = created["task"]["id"]

    updated = invoke("plan.update", {"id": task_id, "patch": {"note": "改过的备注", "due": ""}})
    check("更新生效", updated["task"]["note"] == "改过的备注" and updated["task"]["due"] == "", updated["task"])
    check("更新已落盘", host.config["tasks"][0]["note"] == "改过的备注")

    toggled = invoke("plan.toggle", {"id": task_id})
    check("勾选完成", toggled["task"]["done"] is True and bool(toggled["task"]["done_at"]), toggled["task"])
    check("完成后统计更新", toggled["stats"]["done"] == 1 and toggled["stats"]["open"] == 0, toggled["stats"])

    second = invoke("plan.create", {"title": "第二条"})
    check("未指定日期落未安排", second["task"]["due"] == "" and second["groups"]["someday"] == 1, second["groups"])

    try:
        invoke("plan.create", {"title": "   "})
        check("空标题应报错", False)
    except AssertionError as exc:
        check("空标题回传错误", "标题不能为空" in str(exc), exc)

    try:
        invoke("plan.update", {"id": "nope", "patch": {"title": "x"}})
        check("更新不存在应报错", False)
    except AssertionError as exc:
        check("更新不存在回传错误", "事项不存在" in str(exc), exc)

    cleared = invoke("plan.clear_done")
    check("清理已完成返回条数", cleared["removed"] == 1 and len(host.config["tasks"]) == 1, cleared.get("removed"))

    deleted = invoke("plan.delete", {"id": second["task"]["id"]})
    check("删除后列表为空", deleted["tasks"] == [] and host.config["tasks"] == [], deleted)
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
