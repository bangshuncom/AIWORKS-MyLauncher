"""贵金属与油价。

贵金属走新浪行情（一次请求拿全，GBK 编码，需要 Referer）；
油价走汽油价格网的省级静态页（HTML 表格，一个省一页）。

两个源都不需要 key，但都可能抽风：拿不到就抛 NetError 让上层显示
「暂时取不到」，不返回假数据。
"""

import re

import net

# (代码, 展示名, 单位, 原始报价 × 倍数 = 展示单位)
# 新浪的 hf_PL / hf_PA 一直返回空串，铂金/钯金显示不出来，已从列表去掉。
# 上金所 Ag(T+D) 报的是元/千克，乘 0.001 换算成元/克，和黄金统一。
METALS = [
    ("hf_GC", "纽约黄金", "美元/盎司", 1.0),
    ("hf_SI", "纽约白银", "美元/盎司", 1.0),
    ("gds_AUTD", "国内黄金", "元/克", 1.0),
    ("gds_AGTD", "国内白银", "元/克", 0.001),
]

PROVINCES = [
    ("北京", "beijing"), ("天津", "tianjin"), ("河北", "hebei"), ("山西", "shanxi"),
    ("内蒙古", "neimenggu"), ("辽宁", "liaoning"), ("吉林", "jilin"),
    ("黑龙江", "heilongjiang"), ("上海", "shanghai"), ("江苏", "jiangsu"),
    ("浙江", "zhejiang"), ("安徽", "anhui"), ("福建", "fujian"), ("江西", "jiangxi"),
    ("山东", "shandong"), ("河南", "henan"), ("湖北", "hubei"), ("湖南", "hunan"),
    ("广东", "guangdong"), ("广西", "guangxi"), ("海南", "hainan"), ("重庆", "chongqing"),
    ("四川", "sichuan"), ("贵州", "guizhou"), ("云南", "yunnan"), ("西藏", "xizang"),
    ("陕西", "shanxi-3"), ("甘肃", "gansu"), ("青海", "qinghai"), ("宁夏", "ningxia"),
    ("新疆", "xinjiang"),
]
_SLUG = dict(PROVINCES)

# 定位接口常返回「广东省」「内蒙古自治区」「北京市」这类全称
_SUFFIXES = ("壮族自治区", "回族自治区", "维吾尔自治区", "自治区", "特别行政区", "省", "市")


def normalize_province(name):
    name = (name or "").strip()
    for suffix in _SUFFIXES:
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return name


# ════════════════════════════════════════════
# 贵金属
# ════════════════════════════════════════════

def _parse_sina(body):
    """把 `var hq_str_code="a,b,c";` 拆成 {code: [字段...]}。"""
    table = {}
    for chunk in body.split(";"):
        chunk = chunk.strip()
        if not chunk.startswith("var hq_str_"):
            continue
        code = chunk[len("var hq_str_"):].split("=")[0].strip()
        if '"' not in chunk:
            continue
        table[code] = chunk.split('"')[1].split(",")
    return table


def _metal_row(code, label, unit, fields, scale=1.0):
    if len(fields) < 8 or not fields[0]:
        return None
    try:
        price = float(fields[0]) * scale
        prev = float(fields[7]) * scale if fields[7] else 0.0
    except ValueError:
        return None
    change = price - prev if prev else 0.0
    pct = (change / prev * 100) if prev else 0.0
    return {
        "code": code,
        "label": label,
        "unit": unit,
        "price": round(price, 2),
        "change": round(change, 2),
        "pct": round(pct, 2),
        "time": fields[6] if len(fields) > 6 else "",
    }


def metals():
    url = "https://hq.sinajs.cn/list=" + ",".join(code for code, _, _, _ in METALS)
    body = net.text(url, encoding="gbk", referer="https://finance.sina.com.cn")
    table = _parse_sina(body)
    rows = []
    for code, label, unit, scale in METALS:
        row = _metal_row(code, label, unit, table.get(code) or [], scale)
        if row:
            rows.append(row)
    if not rows:
        raise net.NetError("行情接口没有返回数据")
    return {"items": rows, "source": "新浪财经"}


# ════════════════════════════════════════════
# 油价
# ════════════════════════════════════════════

def resolve_province(name):
    """省份全称/简称 → (省名, 油价网 slug)；认不出来时回落广东。"""
    short = normalize_province(name)
    if short in _SLUG:
        return short, _SLUG[short]
    return "广东", _SLUG["广东"]


def _oil_label(raw):
    """`北京92#汽油` → `92#`；`北京0#柴油` → `0#柴油`。"""
    match = re.search(r"(\d+#)\s*(柴油)?", raw)
    if not match:
        return raw
    return match.group(1) + ("柴油" if match.group(2) else "")


def oil(province=""):
    short, slug = resolve_province(province)
    url = "http://www.qiyoujiage.com/%s.shtml" % slug
    html = net.text(url, timeout=15)
    rows = re.findall(r"<dt>([^<]+)</dt>\s*<dd>([\d.]+)</dd>", html)
    items = []
    for raw_name, price in rows:
        try:
            items.append({"label": _oil_label(raw_name), "price": float(price)})
        except ValueError:
            continue
    if not items:
        raise net.NetError("油价页面结构变了")

    note = ""
    adjust = re.search(r"油价(\d{1,2}月\d{1,2}日)24时调整", html)
    if adjust:
        note = "%s 24 时调价" % adjust.group(1)
    forecast = re.search(r"预计([^,，(（<]{2,30})", html)
    if forecast:
        note = (note + "·" if note else "") + "预计" + forecast.group(1).strip()
    return {"province": short, "items": items, "note": note, "source": "汽油价格网"}
