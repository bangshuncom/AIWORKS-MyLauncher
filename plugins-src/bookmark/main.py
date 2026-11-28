"""书签导入插件入口。

宿主能力：
  bookmark.parse {html}                                   -> 书签树
  bookmark.plan  {tree, selected, preserve}               -> 分类/条目导入计划
  ping                                                    -> 自检用

窗口（index.html）负责选文件、勾选、提交；插件只做解析与规划。
"""

import sdk
from parser import parse_bookmarks
from planner import plan_import

MAX_HTML_BYTES = 32 * 1024 * 1024


def handle_ping(params):
    return {"pong": True, "plugin": sdk.PLUGIN_ID}


def handle_parse(params):
    html = params.get("html") or ""
    if not html.strip():
        raise ValueError("书签内容为空：请确认导出的是 Netscape 格式的 HTML")
    if len(html.encode("utf-8")) > MAX_HTML_BYTES:
        raise ValueError("书签文件超过 32MB，请拆分后再导入")
    result = parse_bookmarks(html)
    if result["total_links"] == 0:
        raise ValueError("没有解析到书签：请确认文件是浏览器“导出书签”生成的 HTML")
    return result


def handle_plan(params):
    tree = params.get("tree") or {}
    selected = params.get("selected") or []
    preserve = params.get("preserve", True)
    if not isinstance(selected, list):
        raise ValueError("selected 必须是书签 id 数组")
    plan = plan_import(tree, selected, preserve=bool(preserve))
    if not plan["entries"]:
        raise ValueError("没有勾选任何书签")
    return plan


if __name__ == "__main__":
    sdk.serve({
        "ping": handle_ping,
        "bookmark.parse": handle_parse,
        "bookmark.plan": handle_plan,
    })
