"""MyLauncher 插件 SDK（零第三方依赖）。

宿主启动插件时注入环境变量，SDK 负责：
  1. 调宿主受控 API —— host("method", params)
  2. 起本地服务 —— serve({"方法名": 处理函数})
  3. 接收宿主事件 —— serve(..., on_event=fn)

插件只想写业务逻辑，不需要关心 HTTP、token、端口。
"""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

GATEWAY = os.environ.get("MYLAUNCHER_GATEWAY_URL", "")
TOKEN = os.environ.get("MYLAUNCHER_PLUGIN_TOKEN", "")
PLUGIN_ID = os.environ.get("MYLAUNCHER_PLUGIN_ID", "")
PLUGIN_DIR = os.environ.get("MYLAUNCHER_PLUGIN_DIR", "")
DATA_DIR = os.environ.get("MYLAUNCHER_DATA_DIR", "")
PORT = int(os.environ.get("MYLAUNCHER_PLUGIN_PORT", "0") or 0)

_REQUEST_ID = 0


class HostError(Exception):
    """宿主拒绝或调用失败。"""


def host(method, params=None, timeout=30):
    """调用宿主受控 API，失败抛 HostError。

    timeout 可放宽：批量导入（图标提取 + 封面下载）单次可能超过默认 30s。
    """
    global _REQUEST_ID
    if not GATEWAY:
        raise HostError("缺少网关地址：插件必须由 MyLauncher 启动")
    _REQUEST_ID += 1
    body = json.dumps({"id": _REQUEST_ID, "method": method, "params": params or {}}).encode("utf-8")
    req = Request(
        GATEWAY + "/rpc",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "X-Plugin-Token": TOKEN},
    )
    try:
        with urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        raise HostError("网关返回 %s" % exc.code) from exc
    except OSError as exc:
        raise HostError("无法连接宿主网关: %s" % exc) from exc
    if not payload.get("ok"):
        raise HostError(payload.get("error") or "调用失败")
    return payload.get("data")


def config_get():
    return host("plugin_get_config")


def config_set(config):
    return host("plugin_set_config", {"config": config})


def serve(handlers, on_event=None, host_addr="127.0.0.1"):
    """启动插件服务：/health 探活、/invoke 宿主调用、/event 事件通知。"""
    if PORT <= 0:
        raise SystemExit("缺少 MYLAUNCHER_PLUGIN_PORT：插件必须由 MyLauncher 启动")

    handler_cls = _make_handler(handlers, on_event)
    server = ThreadingHTTPServer((host_addr, PORT), handler_cls)
    print("[%s] listening on %s:%d" % (PLUGIN_ID, host_addr, PORT), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def _make_handler(handlers, on_event):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # 静默，日志交给宿主收集
            return

        def _send(self, code, payload):
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Plugin-Token")
            self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
            self.end_headers()
            self.wfile.write(data)

        def _authorized(self):
            return TOKEN and self.headers.get("X-Plugin-Token", "") == TOKEN

        def _body(self):
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            try:
                return json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return {}

        def do_OPTIONS(self):
            # 预检：204 不写 body（带 body 的 204 会被浏览器判为非法响应）
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Plugin-Token")
            self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            if self.path == "/health":
                self._send(200, {"ok": True, "id": PLUGIN_ID})
            else:
                self._send(404, {"ok": False, "error": "not found"})

        def do_POST(self):
            if not self._authorized():
                self._send(401, {"ok": False, "error": "token 无效"})
                return
            payload = self._body()
            if self.path == "/event":
                name = payload.get("event", "")
                if on_event:
                    try:
                        on_event(name)
                    except Exception as exc:  # 事件处理失败不影响宿主
                        print("[%s] 事件处理失败 %s: %s" % (PLUGIN_ID, name, exc), flush=True)
                self._send(200, {"ok": True})
                return
            if self.path != "/invoke":
                self._send(404, {"ok": False, "error": "not found"})
                return
            method = payload.get("method", "")
            fn = handlers.get(method)
            if fn is None:
                self._send(200, {"id": payload.get("id"), "ok": False, "error": "unknown method: %s" % method})
                return
            try:
                data = fn(payload.get("params") or {})
                self._send(200, {"id": payload.get("id"), "ok": True, "data": data})
            except Exception as exc:  # 插件异常回传给宿主，不炸服务
                self._send(200, {"id": payload.get("id"), "ok": False, "error": str(exc)})

    return Handler
