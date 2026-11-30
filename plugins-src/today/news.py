"""资讯：国内/国际要闻 + 微博热搜 + 抖音热搜。

要闻主源用央视新闻的 JSONP 列表（更新及时、字段规整），人民网 RSS 做兜底——
人民网那几个 RSS 已经长期不更新，只能当备用。

微博、抖音各走自己的公开接口，字段名不同，各自一个解析函数。
"""

import html as htmllib
import re
import urllib.parse

import net

CCTV = {
    "domestic": ("news", "https://news.cctv.com/2019/07/gaiban/cmsdatainterface/page/news_1.jsonp?cb=news"),
    "world": ("world", "https://news.cctv.com/2019/07/gaiban/cmsdatainterface/page/world_1.jsonp?cb=world"),
}
RSS = {
    "domestic": ("http://www.people.com.cn/rss/politics.xml", "人民网·时政"),
    "world": ("http://www.people.com.cn/rss/world.xml", "人民网·国际"),
}

WEIBO_URL = "https://weibo.com/ajax/side/hotSearch"
DOUYIN_URL = ("https://www.douyin.com/aweme/v1/web/hot/search/list/"
              "?device_platform=webapp&aid=6383&channel=channel_pc_web&detail_list=1")

_ITEM_RE = re.compile(r"<item>(.*?)</item>", re.S)


# ════════════════════════════════════════════
# 要闻
# ════════════════════════════════════════════

def _cctv(kind, limit):
    callback, url = CCTV[kind]
    body = net.text(url, timeout=15)
    data = net.js_variable(body, callback)
    rows = ((data.get("data") or {}).get("list")) or []
    items = []
    for row in rows:
        title = (row.get("title") or row.get("brief") or "").strip()
        if not title:
            continue
        items.append({
            "title": title,
            "link": row.get("url") or "",
            "time": (row.get("focus_date") or "")[:16],
            "brief": (row.get("brief") or "").strip(),
        })
        if len(items) >= limit:
            break
    if not items:
        raise net.NetError("央视新闻没有解析到条目")
    return {"kind": kind, "source": "央视新闻", "items": items}


def _tag_text(block, tag):
    match = re.search(r"<%s[^>]*>(.*?)</%s>" % (tag, tag), block, re.S)
    if not match:
        return ""
    raw = match.group(1).strip()
    cdata = re.match(r"^<!\[CDATA\[(.*?)\]\]>$", raw, re.S)
    if cdata:
        raw = cdata.group(1)
    return htmllib.unescape(raw.strip())


def _people_rss(kind, limit):
    url, source = RSS.get(kind, RSS["domestic"])
    body = net.text(url, timeout=15)
    items = []
    for block in _ITEM_RE.findall(body):
        title = _tag_text(block, "title")
        if not title:
            continue
        items.append({"title": title, "link": _tag_text(block, "link"),
                      "time": _tag_text(block, "pubDate"), "brief": ""})
        if len(items) >= limit:
            break
    if not items:
        raise net.NetError("%s 没有解析到条目" % source)
    return {"kind": kind, "source": source, "items": items}


def headlines(kind, limit=10):
    try:
        return _cctv(kind, limit)
    except net.NetError:
        return _people_rss(kind, limit)


# ════════════════════════════════════════════
# 热搜
# ════════════════════════════════════════════

def weibo(limit=10):
    data = net.json_data(WEIBO_URL, referer="https://weibo.com/", timeout=15)
    rows = ((data.get("data") or {}).get("realtime")) or []
    items = []
    for row in rows:
        word = (row.get("word") or "").strip()
        if not word or row.get("is_ad"):
            continue
        tag = (row.get("label_name") or "").strip()
        if tag == "新":  # 微博给每条新热搜都挂「新」，满屏重复，没信息量
            tag = ""
        items.append({
            "rank": len(items) + 1,
            "title": word,
            "heat": int(row.get("num") or 0),
            "tag": tag,
            "link": "https://s.weibo.com/weibo?q=%s" % urllib.parse.quote("#%s#" % word),
        })
        if len(items) >= limit:
            break
    if not items:
        raise net.NetError("微博热搜暂时没有数据")
    return {"kind": "weibo", "source": "微博热搜", "items": items}


def douyin(limit=10):
    data = net.json_data(DOUYIN_URL, referer="https://www.douyin.com/", timeout=15)
    rows = [r for r in (((data.get("data") or {}).get("word_list")) or [])
            if (r.get("word") or "").strip()]
    rows.sort(key=lambda r: r.get("position") or 999)
    items = []
    for row in rows:
        word = row["word"].strip()
        items.append({
            "rank": len(items) + 1,
            "title": word,
            "heat": int(row.get("hot_value") or 0),
            "tag": "",
            "link": "https://www.douyin.com/search/%s" % urllib.parse.quote(word),
        })
        if len(items) >= limit:
            break
    if not items:
        raise net.NetError("抖音热搜暂时没有数据")
    return {"kind": "douyin", "source": "抖音热搜", "items": items}


def hot(kind, limit=10):
    if kind == "weibo":
        return weibo(limit)
    if kind == "douyin":
        return douyin(limit)
    return headlines(kind, limit)
