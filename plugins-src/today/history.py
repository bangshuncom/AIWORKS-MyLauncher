"""历史上的今天。

数据源是按天切好的 JSON（百度百科词条整理，366 天各一份），
放在 jsDelivr 上，国内访问稳定；失败时换 raw.githubusercontent。

当天数据落一份本地缓存：这类内容一天不会变，没必要每次开窗都拉。
主源拿不到时退到 byabbe（英文维基数据），至少有内容可看，并在来源上标明。
"""

import datetime as dt
import json
import os
import time

import net
import sdk

MIRRORS = [
    "https://cdn.jsdelivr.net/gh/ChiRenhua/EventsOnHistory@master/%s/%s.json",
    "https://raw.githubusercontent.com/ChiRenhua/EventsOnHistory/master/%s/%s.json",
]
FALLBACK = "https://byabbe.se/on-this-day/%d/%d/events.json"

CACHE_TTL = 3 * 86400


def _cache_dir():
    root = sdk.DATA_DIR or os.path.join(os.path.expanduser("~"), ".mylauncher-today")
    path = os.path.join(root, "today-cache")
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        return ""
    return path


def _cache_path(day):
    folder = _cache_dir()
    return os.path.join(folder, "history-%s.json" % day.strftime("%m%d")) if folder else ""


def _read_cache(path):
    if not path or not os.path.exists(path):
        return None
    if time.time() - os.path.getmtime(path) > CACHE_TTL:
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _write_cache(path, payload):
    if not path:
        return
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
    except OSError:
        pass


def _year_key(item):
    try:
        return (0, int(item["year"]))
    except (TypeError, ValueError):
        return (1, 0)


def _normalize(rows):
    """只留事件；事件不足 4 条时用「出生」补到 6 条，整体按年份排好。"""
    events, births = [], []
    for row in rows:
        title = (row.get("title") or "").strip()
        if not title:
            continue
        year = str(row.get("year") or "").strip()
        kind = row.get("type") or "event"
        if kind == "event":
            events.append({"year": year, "title": title, "kind": "事件"})
        elif kind == "birth":
            births.append({"year": year, "title": title, "kind": "出生"})
    events.sort(key=_year_key)
    if len(events) < 4:
        events.extend(births[: 6 - len(events)])
        events.sort(key=_year_key)
    return events[:8]


def _from_mirror(day):
    month = day.strftime("%m")
    name = day.strftime("%m%d")
    for template in MIRRORS:
        try:
            rows = net.json_data(template % (month, name), timeout=15)
        except net.NetError:
            continue
        items = _normalize(rows if isinstance(rows, list) else [])
        if items:
            return {"date": day.isoformat(), "items": items, "source": "百度百科"}
    return None


def _from_wikipedia(day):
    url = FALLBACK % (day.month, day.day)
    data = net.json_data(url, timeout=15)
    items = [{"year": str(x.get("year") or ""), "title": (x.get("description") or "").strip(), "kind": "事件"}
             for x in (data.get("events") or []) if (x.get("description") or "").strip()]
    items.sort(key=lambda x: x["year"])
    return {"date": day.isoformat(), "items": items[:8], "source": "Wikipedia（英文）"}


def events(day=None):
    day = day or dt.date.today()
    path = _cache_path(day)
    cached = _read_cache(path)
    if cached:
        return cached
    payload = _from_mirror(day) or _from_wikipedia(day)
    _write_cache(path, payload)
    return payload
