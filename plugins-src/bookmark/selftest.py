"""书签导入规划自测：python selftest.py"""

import sys

from parser import parse_bookmarks
from planner import plan_import

HTML = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
<DL><p>
    <DT><H3>收藏栏</H3>
    <DL><p>
        <DT><A HREF="https://a.example/">A</A>
        <DT><H3>开发</H3>
        <DL><p>
            <DT><A HREF="https://b.example/">B</A>
            <DT><H3>前端</H3>
            <DL><p>
                <DT><A HREF="https://c.example/">C</A>
            </DL><p>
        </DL><p>
        <DT><H3>空文件夹</H3>
        <DL><p>
        </DL><p>
    </DL><p>
</DL><p>
"""

MULTI = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
<DL><p>
    <DT><H3>工具</H3>
    <DL><p><DT><A HREF="https://t.example/">T</A></DL><p>
    <DT><H3>游戏</H3>
    <DL><p><DT><A HREF="https://g.example/">G</A></DL><p>
    <DT><A HREF="https://root.example/">R</A>
</DL><p>
"""

failures = []


def check(name, cond, detail=""):
    if cond:
        print("  ok   %s" % name)
    else:
        failures.append(name)
        print("  FAIL %s %s" % (name, detail))


def all_ids(tree):
    ids = [link["id"] for link in tree["root_links"]]
    def walk(folder):
        ids.extend(link["id"] for link in folder["links"])
        for child in folder["children"]:
            walk(child)
    for folder in tree["folders"]:
        walk(folder)
    return ids


print("1) 单一「收藏栏」壳：子文件夹升为顶层分类，直属书签归入未分类")
tree = parse_bookmarks(HTML)
plan = plan_import(tree, all_ids(tree), preserve=True)
names = [c["name"] for c in plan["categories"]]
check("解析出 4 个文件夹", tree["total_folders"] == 4, tree["total_folders"])
check("不建同名「收藏栏」", "收藏栏" not in names, names)
check("分类顺序 开发/前端/未分类", names == ["开发", "前端", "未分类"], names)
check("空文件夹不建分类", "空文件夹" not in names, names)
check("前端挂在开发下", plan["categories"][1]["parent_key"] == plan["categories"][0]["key"])
check("A 进未分类", any(e["name"] == "A" and e["cat_key"] == plan["categories"][2]["key"] for e in plan["entries"]))
check("C 进前端", any(e["name"] == "C" and e["cat_key"] == plan["categories"][1]["key"] for e in plan["entries"]))
check("条目 3 条", len(plan["entries"]) == 3, len(plan["entries"]))

print("2) 多个顶层文件夹：各自成分类，根书签进未分类")
tree = parse_bookmarks(MULTI)
plan = plan_import(tree, all_ids(tree), preserve=True)
names = [c["name"] for c in plan["categories"]]
check("分类 工具/游戏/未分类", names == ["工具", "游戏", "未分类"], names)
check("都是顶层", all(c["parent_key"] == "" for c in plan["categories"]))
check("条目 3 条", len(plan["entries"]) == 3, len(plan["entries"]))

print("3) 只勾选部分：未勾选的链接与其独占文件夹都不建")
tree = parse_bookmarks(MULTI)
picked = [link["id"] for link in tree["folders"][0]["links"]]  # 只勾 工具 里的 T
plan = plan_import(tree, picked, preserve=True)
check("只建 工具 一个分类", [c["name"] for c in plan["categories"]] == ["工具"], plan["categories"])
check("只有 1 条", len(plan["entries"]) == 1, plan["entries"])

print("4) 关闭保留层级：不建分类，全部挂目标分类")
tree = parse_bookmarks(HTML)
plan = plan_import(tree, all_ids(tree), preserve=False)
check("无分类", plan["categories"] == [])
check("条目 3 条且 cat_key 为空", len(plan["entries"]) == 3 and all(e["cat_key"] == "" for e in plan["entries"]))

print("5) 全是根目录书签：不建分类")
tree = parse_bookmarks(MULTI)
root_ids = [link["id"] for link in tree["root_links"]]
plan = plan_import(tree, root_ids, preserve=True)
check("无分类", plan["categories"] == [], plan["categories"])
check("1 条挂目标分类", len(plan["entries"]) == 1 and plan["entries"][0]["cat_key"] == "")

if failures:
    print("\nselftest: FAIL (%d) -> %s" % (len(failures), ", ".join(failures)))
    sys.exit(1)
print("\nselftest: PASS")
