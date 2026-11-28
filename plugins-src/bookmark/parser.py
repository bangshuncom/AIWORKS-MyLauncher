"""浏览器书签（Netscape Bookmark HTML）解析器。

不依赖第三方库：html.parser 逐个标签跟踪 <H3>/<DL>/<A> 的嵌套关系，
产物结构与宿主前端约定一致：
    {"folders": [{title, links, children}], "root_links": [...],
     "total_links": n, "total_folders": m}
"""

from html.parser import HTMLParser


class _NetscapeParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = {"folders": [], "root_links": []}
        # 栈元素为文件夹 dict，None 表示"透明容器"（顶层 <DL>，其内容直接属于根）
        self.stack = []
        self.total_links = 0
        self.total_folders = 0
        self._pending_folder = None
        self._in_h3 = False
        self._h3_buf = []
        self._in_a = False
        self._a_href = ""
        self._a_buf = []

    # ─── 结构 ───
    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        attr = {k.lower(): (v or "") for k, v in attrs}

        if tag == "h3":
            self._in_h3 = True
            self._h3_buf = []
        elif tag == "dl":
            folder = self._pending_folder
            self._pending_folder = None
            if folder is None:
                # 顶层 <DL>：透明，子项直接挂到根
                self.stack.append(None)
                return
            self._attach(folder)
            self.total_folders += 1
            self.stack.append(folder)
        elif tag == "a":
            self._in_a = True
            self._a_href = attr.get("href", "").strip()
            self._a_buf = []

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == "h3":
            self._in_h3 = False
            title = "".join(self._h3_buf).strip()
            self._pending_folder = {"title": title, "links": [], "children": []}
        elif tag == "dl":
            if self.stack:
                self.stack.pop()
        elif tag == "a":
            if self._in_a and self._a_href:
                title = "".join(self._a_buf).strip() or self._a_href
                link = {"title": title, "url": self._a_href, "icon_path": ""}
                container = self._current()
                if container is None:
                    self.root["root_links"].append(link)
                else:
                    container["links"].append(link)
                self.total_links += 1
            self._in_a = False
            self._a_href = ""
            self._a_buf = []

    def handle_data(self, data):
        if self._in_h3:
            self._h3_buf.append(data)
        elif self._in_a:
            self._a_buf.append(data)

    # ─── 内部 ───
    def _current(self):
        return self.stack[-1] if self.stack else None

    def _attach(self, folder):
        container = self._current()
        if container is None:
            self.root["folders"].append(folder)
        else:
            container["children"].append(folder)


def parse_bookmarks(html):
    parser = _NetscapeParser()
    parser.feed(html)
    parser.close()
    result = parser.root
    result["total_links"] = parser.total_links
    result["total_folders"] = parser.total_folders
    _assign_ids(result)
    return result


def _assign_ids(tree):
    """给每个节点补稳定 id，窗口勾选与导入规划都靠它对齐（同一次解析内唯一）。"""
    seq = 0
    for link in tree["root_links"]:
        link["id"] = "rootl%d" % seq
        seq += 1

    counter = [0]

    def walk(folder):
        counter[0] += 1
        folder["id"] = "f%d" % counter[0]
        for i, link in enumerate(folder["links"]):
            link["id"] = "%sl%d" % (folder["id"], i)
        for child in folder["children"]:
            walk(child)

    for folder in tree["folders"]:
        walk(folder)
