"""把书签树 + 勾选结果规划成「要建的分类」与「要写的条目」。

纯函数，不碰网络与文件，方便直接跑自测：
    plan_import(tree, selected_ids, preserve=True) -> {
        "categories": [{"key", "name", "parent_key"}],   # 先父后子
        "entries":    [{"name", "url", "cat_key"}],      # cat_key 为空 = 挂在目标分类下
        "folder_count": n,
    }

分类键是规划期临时标识（c1/c2…），落库时由窗口换成宿主返回的真实 id。
"""

UNCATEGORIZED = "未分类"


def plan_import(tree, selected_ids, preserve=True):
    chosen = set(selected_ids or [])
    categories = []
    entries = []
    counter = [0]

    def new_category(name, parent_key):
        counter[0] += 1
        key = "c%d" % counter[0]
        categories.append({"key": key, "name": (name or "").strip() or "未命名", "parent_key": parent_key})
        return key

    def selected_count(folder):
        n = sum(1 for link in folder["links"] if link["id"] in chosen)
        return n + sum(selected_count(child) for child in folder["children"])

    def add_link(link, cat_key):
        entries.append({
            "name": link.get("title") or link.get("url") or "",
            "url": link.get("url") or "",
            "cat_key": cat_key,
        })

    def add_flat(folder):
        for link in folder["links"]:
            if link["id"] in chosen:
                add_link(link, "")
        for child in folder["children"]:
            add_flat(child)

    def add_tree(folder, parent_key):
        if selected_count(folder) == 0:
            return
        key = new_category(folder.get("title"), parent_key)
        for link in folder["links"]:
            if link["id"] in chosen:
                add_link(link, key)
        for child in folder["children"]:
            add_tree(child, key)

    root_links = [link for link in tree.get("root_links", []) if link["id"] in chosen]
    folders = [f for f in tree.get("folders", []) if selected_count(f) > 0]

    if not preserve:
        # 全部塞进目标分类，保持旧行为
        for link in root_links:
            add_link(link, "")
        for folder in tree.get("folders", []):
            add_flat(folder)
        return {"categories": categories, "entries": entries, "folder_count": 0}

    # 浏览器导出的「收藏栏」这类唯一顶层壳：不重复建同名分类，内容上提到根
    shell = None
    if len(folders) == 1 and folders[0].get("children"):
        shell = folders[0]
        for link in shell["links"]:
            if link["id"] in chosen:
                root_links.append(link)
        for child in shell["children"]:
            add_tree(child, "")
    else:
        for folder in folders:
            add_tree(folder, "")

    # 根目录散落的书签：已经有分类时收进「未分类」，否则直接挂目标分类
    if root_links:
        if categories:
            key = new_category(UNCATEGORIZED, "")
            for link in root_links:
                add_link(link, key)
        else:
            for link in root_links:
                add_link(link, "")

    return {"categories": categories, "entries": entries, "folder_count": len(categories)}
