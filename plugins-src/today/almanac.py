"""黄历宜忌：从万年历站点取当天那一格。

宜/忌没有权威算法，各站口径也不一样，所以不臆造——取不到就返回空列表，
页面上少一行，而不是编一个出来。

农历日期与干支仍以本地 lunar.py 为准，这里只补宜忌和站点标注的节日。
"""

import datetime as dt
import re

import net

PAGE = "https://wannianrili.bmcx.com/%s__wannianrili/"

_BLOCK_SPLIT = re.compile(r'<div class="wnrl_k_you" id="wnrl_k_you_id_\d+"[^>]*>')
_TAG = re.compile(r"<[^>]+>")


def _pick_block(html, day_num):
    """页面上排着整月的日格，按日期数字挑出今天那一格。"""
    for part in _BLOCK_SPLIT.split(html)[1:]:
        match = re.search(r'id_wnrl_riqi">(\d{2})<', part)
        if match and int(match.group(1)) == day_num:
            return part
    return ""


def _list_in(block, cls):
    """取 `id_wnrl_yi_neirong` 里的 <a> 文本列表。"""
    match = re.search(r'%s">(.*?)</span>' % cls, block, re.S)
    if not match:
        return []
    words = [_TAG.sub("", x).strip() for x in re.findall(r"<a[^>]*>(.*?)</a>", match.group(1), re.S)]
    return [w for w in words if w]


def _text_in(block, cls):
    match = re.search(r'%s">(.*?)</div>' % cls, block, re.S)
    if not match:
        return ""
    return _TAG.sub("", match.group(1)).strip()


def fetch(day=None):
    """返回 {yi, ji, festival, lunar_text, ganzhi, source}。"""
    day = day or dt.date.today()
    html = net.text(PAGE % day.isoformat(), timeout=15)
    block = _pick_block(html, day.day)
    if not block:
        raise net.NetError("万年历页面没找到今天的格子")
    return {
        "yi": _list_in(block, 'id_wnrl_yi_neirong'),
        "ji": _list_in(block, 'id_wnrl_ji_neirong'),
        "festival": _text_in(block, 'id_wnrl_jieri_neirong'),
        "lunar_text": _text_in(block, 'id_wnrl_nongli'),
        "ganzhi": _text_in(block, 'id_wnrl_nongli_ganzhi'),
        "source": "万年历",
    }
