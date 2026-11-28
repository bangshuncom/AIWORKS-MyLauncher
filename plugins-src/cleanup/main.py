"""清理冗余资源插件入口。

窗口（index.html）通过网关直接调用宿主受控 API：
  plugin_scan_garbage  -> 未被引用的资源清单（只读）
  plugin_clean_garbage -> 把选中的文件移入回收站（宿主会复查引用与白名单）

插件进程自身只提供 /health 与 ping，便于宿主探活与自检。
"""

import sdk


def handle_ping(params):
    return {"pong": True, "plugin": sdk.PLUGIN_ID}


if __name__ == "__main__":
    sdk.serve({"ping": handle_ping})
