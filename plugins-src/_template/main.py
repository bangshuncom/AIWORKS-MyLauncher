"""示例插件入口。

复制 _template 目录并改名（目录名即插件 id），按需扩展 handlers。
宿主的自检会调用 ping，保证这个函数始终存在。
"""

import sdk


def handle_ping(params):
    return {"pong": True, "plugin": sdk.PLUGIN_ID}


def handle_greeting(params):
    """演示读取自身配置 + 调用宿主 API。"""
    config = sdk.config_get()
    now = sdk.host("get_now")
    return {
        "message": "%s，现在是 %s" % (config.get("greeting", "你好"), now),
    }


if __name__ == "__main__":
    sdk.serve({
        "ping": handle_ping,
        "hello.greeting": handle_greeting,
    })
