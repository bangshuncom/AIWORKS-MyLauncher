"""农历 / 干支 / 节气 / 传统节日：纯标准库，离线可用。

三部分：
  1. 农历换算——1900–2100 的「农历信息表」累加天数（通行算法，误差为 0）
  2. 干支——年/月/日；月干支按节气换月，日干支用儒略日推算（偏移量以
     2026-11-01 = 己卯日校准，与万年历站一致）
  3. 节气——用太阳视黄经求解（Meeus 低精度公式，误差分钟级），只取日期

黄历的宜/忌不在本模块：那是某一流派的具体值，没有权威算法，
由 almanac.py 从万年历站点取，取不到就留空，不臆造。
"""

import datetime as dt
import math

# 每年一个 20 位整数：高 4 位闰月月份，bit16 闰月大小，bit15..4 各月大小，低 4 位闰月
LUNAR_INFO = [
    0x04bd8, 0x04ae0, 0x0a570, 0x054d5, 0x0d260, 0x0d950, 0x16554, 0x056a0, 0x09ad0, 0x055d2,  # 1900
    0x04ae0, 0x0a5b6, 0x0a4d0, 0x0d250, 0x1d255, 0x0b540, 0x0d6a0, 0x0ada2, 0x095b0, 0x14977,  # 1910
    0x04970, 0x0a4b0, 0x0b4b5, 0x06a50, 0x06d40, 0x1ab54, 0x02b60, 0x09570, 0x052f2, 0x04970,  # 1920
    0x06566, 0x0d4a0, 0x0ea50, 0x06e95, 0x05ad0, 0x02b60, 0x186e3, 0x092e0, 0x1c8d7, 0x0c950,  # 1930
    0x0d4a0, 0x1d8a6, 0x0b550, 0x056a0, 0x1a5b4, 0x025d0, 0x092d0, 0x0d2b2, 0x0a950, 0x0b557,  # 1940
    0x06ca0, 0x0b550, 0x15355, 0x04da0, 0x0a5b0, 0x14573, 0x052b0, 0x0a9a8, 0x0e950, 0x06aa0,  # 1950
    0x0aea6, 0x0ab50, 0x04b60, 0x0aae4, 0x0a570, 0x05260, 0x0f263, 0x0d950, 0x05b57, 0x056a0,  # 1960
    0x096d0, 0x04dd5, 0x04ad0, 0x0a4d0, 0x0d4d4, 0x0d250, 0x0d558, 0x0b540, 0x0b6a0, 0x195a6,  # 1970
    0x095b0, 0x049b0, 0x0a974, 0x0a4b0, 0x0b27a, 0x06a50, 0x06d40, 0x0af46, 0x0ab60, 0x09570,  # 1980
    0x04af5, 0x04970, 0x064b0, 0x074a3, 0x0ea50, 0x06b58, 0x05ac0, 0x0ab60, 0x096d5, 0x092e0,  # 1990
    0x0c960, 0x0d954, 0x0d4a0, 0x0da50, 0x07552, 0x056a0, 0x0abb7, 0x025d0, 0x092d0, 0x0cab5,  # 2000
    0x0a950, 0x0b4a0, 0x0baa4, 0x0ad50, 0x055d9, 0x04ba0, 0x0a5b0, 0x15176, 0x052b0, 0x0a930,  # 2010
    0x07954, 0x06aa0, 0x0ad50, 0x05b52, 0x04b60, 0x0a6e6, 0x0a4e0, 0x0d260, 0x0ea65, 0x0d530,  # 2020
    0x05aa0, 0x076a3, 0x096d0, 0x04afb, 0x04ad0, 0x0a4d0, 0x1d0b6, 0x0d250, 0x0d520, 0x0dd45,  # 2030
    0x0b5a0, 0x056d0, 0x055b2, 0x049b0, 0x0a577, 0x0a4b0, 0x0aa50, 0x1b255, 0x06d20, 0x0ada0,  # 2040
    0x14b63, 0x09370, 0x049f8, 0x04970, 0x064b0, 0x168a6, 0x0ea50, 0x06b20, 0x1a6c4, 0x0aae0,  # 2050
    0x092e0, 0x0d2e3, 0x0c960, 0x0d557, 0x0d4a0, 0x0da50, 0x05d55, 0x056a0, 0x0a6d0, 0x055d4,  # 2060
    0x052d0, 0x0a9b8, 0x0a950, 0x0b4a0, 0x0b6a6, 0x0ad50, 0x055a0, 0x0aba4, 0x0a5b0, 0x052b0,  # 2070
    0x0b273, 0x06930, 0x07337, 0x06aa0, 0x0ad50, 0x14b55, 0x04b60, 0x0a570, 0x054e4, 0x0d160,  # 2080
    0x0e968, 0x0d520, 0x0daa0, 0x16aa6, 0x056d0, 0x04ae0, 0x0a9d4, 0x0a4d0, 0x0d150, 0x0f252,  # 2090
    0x0d520,  # 2100
]

BASE = dt.date(1900, 1, 31)          # 1900 年正月初一
GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
ZODIAC = "鼠牛虎兔龙蛇马羊猴鸡狗猪"
MONTH_NAMES = ["正", "二", "三", "四", "五", "六", "七", "八", "九", "十", "冬", "腊"]
DAY_UNITS = "一二三四五六七八九十"

WEEKDAYS = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]

# 日干支偏移：2026-11-01 为己卯日（万年历站核对值），由此反推
DAY_GANZHI_OFFSET = 49

SOLAR_FESTIVALS = {
    (1, 1): "元旦", (2, 14): "情人节", (3, 8): "妇女节", (3, 12): "植树节",
    (4, 1): "愚人节", (5, 1): "劳动节", (5, 4): "青年节", (6, 1): "儿童节",
    (7, 1): "建党节", (8, 1): "建军节", (9, 10): "教师节", (10, 1): "国庆节",
    (12, 25): "圣诞节",
}

LUNAR_FESTIVALS = {
    (1, 1): "春节", (1, 15): "元宵节", (2, 2): "龙抬头", (5, 5): "端午节",
    (7, 7): "七夕", (7, 15): "中元节", (8, 15): "中秋节", (9, 9): "重阳节",
    (12, 8): "腊八节", (12, 23): "小年",
}

# 24 节气：索引 0 为小寒（黄经 285°），每个节气对应太阳黄经
TERM_NAMES = [
    "小寒", "大寒", "立春", "雨水", "惊蛰", "春分", "清明", "谷雨",
    "立夏", "小满", "芒种", "夏至", "小暑", "大暑", "立秋", "处暑",
    "白露", "秋分", "寒露", "霜降", "立冬", "小雪", "大雪", "冬至",
]
TERM_LONGITUDE = [(285 + 15 * i) % 360 for i in range(24)]


# ════════════════════════════════════════════
# 农历换算
# ════════════════════════════════════════════

def leap_month(year):
    """闰几月，0 表示无闰月。"""
    return LUNAR_INFO[year - 1900] & 0xF


def leap_days(year):
    if not leap_month(year):
        return 0
    return 30 if LUNAR_INFO[year - 1900] & 0x10000 else 29


def month_days(year, month):
    return 30 if LUNAR_INFO[year - 1900] & (0x10000 >> month) else 29


def year_days(year):
    total = sum(month_days(year, m) for m in range(1, 13))
    return total + leap_days(year)


def solar_to_lunar(day):
    """公历 → (农历年, 月, 日, 是否闰月)。超出 1900–2100 抛 ValueError。"""
    if not isinstance(day, dt.date):
        raise ValueError("需要 datetime.date")
    offset = (day - BASE).days
    if offset < 0 or offset > 73000:
        raise ValueError("日期超出农历表范围（1900-2100）")
    year = 1900
    while year <= 2100:
        days = year_days(year)
        if offset < days:
            break
        offset -= days
        year += 1
    leap = leap_month(year)
    is_leap = False
    month = 1
    # 闰月排在同名正常月之后：六月初一…六月三十，才是闰六月初一
    for month in range(1, 13):
        days = month_days(year, month)
        if offset < days:
            break
        offset -= days
        if leap == month:
            days = leap_days(year)
            if offset < days:
                is_leap = True
                break
            offset -= days
    return year, month, offset + 1, is_leap


def day_text(day):
    """农历日 → 初一 / 十五 / 廿二 / 三十。"""
    if day == 10:
        return "初十"
    if day == 20:
        return "二十"
    if day == 30:
        return "三十"
    tens, unit = divmod(day, 10)
    if tens == 0:
        return "初" + DAY_UNITS[unit - 1]
    if tens == 1:
        return "十" + DAY_UNITS[unit - 1]
    if tens == 2:
        return "廿" + DAY_UNITS[unit - 1]
    return "三十"


def month_text(month, is_leap=False):
    return ("闰" if is_leap else "") + MONTH_NAMES[month - 1] + "月"


def lunar_text(year, month, day, is_leap=False):
    return month_text(month, is_leap) + day_text(day)


# ════════════════════════════════════════════
# 干支
# ════════════════════════════════════════════

def _jdn(day):
    """儒略日数（正午基准），只用于日干支定位。"""
    a = (14 - day.month) // 12
    y = day.year + 4800 - a
    m = day.month + 12 * a - 3
    return day.day + (153 * m + 2) // 5 + 365 * y + y // 4 - y // 100 + y // 400 - 32045


def ganzhi_year(year):
    """农历年干支，2026 → 丙午。"""
    idx = (year - 4) % 60
    return GAN[idx % 10] + ZHI[idx % 12]


def ganzhi_day(day):
    idx = (_jdn(day) + DAY_GANZHI_OFFSET) % 60
    return GAN[idx % 10] + ZHI[idx % 12]


def ganzhi_month(day):
    """月干支：以节气换月，立春起为寅月。

    月干推法：甲己之年丙作首（正月丙寅），乙庚之岁戊为头，丙辛庚起，
    丁壬壬位，戊癸甲寅。
    """
    index = month_index(day)                 # 1=寅月 … 12=丑月
    year_gan = GAN.index(ganzhi_year(_term_year(day))[0])
    first_gan = (year_gan * 2 + 2) % 10
    gan = (first_gan + index - 1) % 10
    zhi = (2 + index - 1) % 12               # 寅 = 2
    return GAN[gan] + ZHI[zhi]


def _term_year(day):
    """节气年：立春之前算上一年（月干支用）。"""
    return day.year if day >= solar_terms(day.year)[2][1] else day.year - 1


def month_index(day):
    """节气月序：1=寅月（立春起），12=丑月。"""
    terms = solar_terms(day.year)
    # 偶数索引是「节」（立春、惊蛰…），从立春（索引 2）开始数
    jie = [terms[i] for i in (2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22)]
    jie += [solar_terms(day.year - 1)[22], solar_terms(day.year + 1)[0]]
    # 上一年的大雪、本年的小寒之前都属于子月/丑月，这里用最近一个节判断
    passed = [t for t in jie if t[1] <= day]
    if not passed:
        return 11
    last = max(passed, key=lambda t: t[1])[1]
    # 立春→寅(1)、惊蛰→卯(2)…大雪→子(11)、小寒→丑(12)
    order = {"立春": 1, "惊蛰": 2, "清明": 3, "立夏": 4, "芒种": 5, "小暑": 6,
             "立秋": 7, "白露": 8, "寒露": 9, "立冬": 10, "大雪": 11, "小寒": 12}
    name = next(t[0] for t in jie if t[1] == last)
    return order[name]


# ════════════════════════════════════════════
# 节气（太阳视黄经）
# ════════════════════════════════════════════

def _jd_of(moment):
    """UTC 时刻 → 儒略日。"""
    epoch = dt.datetime(2000, 1, 1, 12, tzinfo=dt.timezone.utc)
    return 2451545.0 + (moment - epoch).total_seconds() / 86400.0


def sun_longitude(moment):
    """太阳视黄经（度）。Meeus 低精度公式，误差 < 0.01°。"""
    t = (_jd_of(moment) - 2451545.0) / 36525.0
    l0 = 280.46646 + 36000.76983 * t + 0.0003032 * t * t
    m = math.radians((357.52911 + 35999.05029 * t - 0.0001537 * t * t) % 360)
    c = ((1.914602 - 0.004817 * t - 0.000014 * t * t) * math.sin(m)
         + (0.019993 - 0.000101 * t) * math.sin(2 * m)
         + 0.000289 * math.sin(3 * m))
    omega = math.radians(125.04 - 1934.136 * t)
    return (l0 + c - 0.00569 - 0.00478 * math.sin(omega)) % 360


def _term_moment(year, index):
    """求某年第 index 个节气（0=小寒）的北京时刻。"""
    target = TERM_LONGITUDE[index]
    guess = dt.datetime(year, 1, 6, tzinfo=dt.timezone.utc) + dt.timedelta(days=15.2184 * index)
    for _ in range(8):
        lon = sun_longitude(guess)
        diff = (target - lon + 180) % 360 - 180
        guess += dt.timedelta(days=diff / 0.98564736)
    return guess + dt.timedelta(hours=8)      # 转北京时间


_TERM_CACHE = {}


def solar_terms(year):
    """[(节气名, date), ...] 共 24 个，按时间排序。"""
    if year in _TERM_CACHE:
        return _TERM_CACHE[year]
    result = []
    for i, name in enumerate(TERM_NAMES):
        moment = _term_moment(year, i)
        result.append((name, moment.date()))
    result.sort(key=lambda x: x[1])
    _TERM_CACHE[year] = result
    return result


def term_of(day):
    for name, d in solar_terms(day.year):
        if d == day:
            return name
    return ""


def next_term(day):
    for name, d in solar_terms(day.year):
        if d > day:
            return {"name": name, "date": d.isoformat(), "days": (d - day).days}
    nxt = solar_terms(day.year + 1)[0]
    return {"name": nxt[0], "date": nxt[1].isoformat(), "days": (nxt[1] - day).days}


# ════════════════════════════════════════════
# 汇总
# ════════════════════════════════════════════

def info(day=None):
    """某天的农历信息（默认今天）。"""
    day = day or dt.date.today()
    ly, lm, ld, is_leap = solar_to_lunar(day)
    festival = ""
    if not is_leap:
        festival = LUNAR_FESTIVALS.get((lm, ld), "")
    festival = festival or SOLAR_FESTIVALS.get((day.month, day.day), "")
    # 除夕：明天是正月初一
    tomorrow = day + dt.timedelta(days=1)
    ty, tm, td, tleap = solar_to_lunar(tomorrow)
    if tm == 1 and td == 1 and not tleap:
        festival = "除夕"
    return {
        "solar": day.isoformat(),
        "weekday": WEEKDAYS[day.weekday()],
        "lunar_text": lunar_text(ly, lm, ld, is_leap),
        "lunar_year": ly,
        "lunar_month": lm,
        "lunar_day": ld,
        "leap": is_leap,
        "year_gz": ganzhi_year(ly),
        "month_gz": ganzhi_month(day),
        "day_gz": ganzhi_day(day),
        "zodiac": ZODIAC[(ly - 4) % 12],
        "term": term_of(day),
        "festival": festival,
        "next_term": next_term(day),
    }
