"""今日插件自测：python selftest.py [--live]

默认离线：断言农历换算、行情/新闻/黄历的解析函数、历史条目整理，
再用假宿主 + 真进程验证 sdk 握手与配置读取。

加 --live 才真的联网跑六个板块（外部站点抽风时它自然会失败，
所以默认不跑，避免把网络问题当成代码问题）。
"""

import datetime as dt
import json
import os
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import almanac
import history
import lunar
import main
import markets
import net
import news
import weather

HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN = "selftest-token"
failures = []


def check(name, cond, detail=""):
    if cond:
        print("  ok   %s" % name)
    else:
        failures.append(name)
        print("  FAIL %s %s" % (name, detail))


def day(text):
    return dt.date.fromisoformat(text)


# ════════════════════════════════════════════
# 1) 农历 / 干支 / 节气
# ════════════════════════════════════════════

print("1) 农历换算（对万年历站核对过的日期）")
cases = [
    ("2026-11-01", "九月廿三", "丙午", "戊戌", "己卯"),
    ("2026-11-30", "十月廿二", "丙午", "己亥", "戊申"),
    ("2026-02-17", "正月初一", "丙午", "庚寅", "壬戌"),
    ("2026-06-19", "五月初五", "丙午", "甲午", "甲子"),
    ("2026-09-25", "八月十五", "丙午", "丁酉", "壬寅"),
]
for text, lunar_text, year_gz, month_gz, day_gz in cases:
    info = lunar.info(day(text))
    check("%s → %s" % (text, lunar_text), info["lunar_text"] == lunar_text, info["lunar_text"])
    check("  %s 干支年月" % text, (info["year_gz"], info["month_gz"]) == (year_gz, month_gz),
          (info["year_gz"], info["month_gz"]))
    check("  %s 日干支" % text, info["day_gz"] == day_gz, info["day_gz"])

check("春节标出节日", lunar.info(day("2026-02-17"))["festival"] == "春节")
check("除夕标出节日", lunar.info(day("2026-02-16"))["festival"] == "除夕")
check("中秋标出节日", lunar.info(day("2026-09-25"))["festival"] == "中秋节")
check("节气当天命中", lunar.info(day("2026-12-07"))["term"] == "大雪")
check("闰月标记（2025 闰六月）", lunar.solar_to_lunar(day("2025-07-25")) == (2025, 6, 1, True),
      lunar.solar_to_lunar(day("2025-07-25")))
check("闰月不挤占正常六月", lunar.solar_to_lunar(day("2025-06-25")) == (2025, 6, 1, False),
      lunar.solar_to_lunar(day("2025-06-25")))
check("闰六月末次日归七月", lunar.info(day("2025-08-23"))["lunar_text"] == "七月初一",
      lunar.info(day("2025-08-23"))["lunar_text"])
check("闰月不标节日（2023 闰二月初二 ≠ 龙抬头）", lunar.info(day("2023-03-23"))["festival"] == "",
      lunar.info(day("2023-03-23"))["festival"])
check("下个节气给出天数", lunar.info(day("2026-11-30"))["next_term"]["name"] == "大雪")

# ════════════════════════════════════════════
# 2) 行情解析
# ════════════════════════════════════════════

print("2) 贵金属与油价解析")
SINA = ('var hq_str_hf_GC="3689.920,,3691.400,3691.700,3731.300,3675.700,11:53:53,'
        '3668.500,3684.100,0,2,1,2026-11-30,纽约黄金,0"; '
        'var hq_str_gds_AUTD="784.70,0,784.26,784.86,792.61,773.87,11:53:29,783.35,'
        '786.60,23542,3.00,3.00,2026-11-30,黄金延期"; '
        'var hq_str_gds_AGTD="10390.00,0,10371.00,10398.00,10440.00,10362.00,11:53:29,'
        '10440.00,10440.00,3106";')
table = markets._parse_sina(SINA)
check("拆出三个代码", set(table) == {"hf_GC", "gds_AUTD", "gds_AGTD"}, list(table))
row = markets._metal_row("hf_GC", "纽约黄金", "美元/盎司", table["hf_GC"])
check("最新价与涨跌幅", (row["price"], row["pct"]) == (3689.92, 0.58), row)
silver = markets._metal_row("gds_AGTD", "国内白银", "元/克", table["gds_AGTD"], 0.001)
check("白银从元/千克换成元/克",
      (silver["price"], silver["unit"], silver["change"]) == (10.39, "元/克", -0.05), silver)
check("空数据返回 None", markets._metal_row("hf_GC", "x", "y", []) is None)
check("价格异常返回 None", markets._metal_row("hf_GC", "x", "y", ["bad"] + [""] * 20) is None)

check("92# 标签", markets._oil_label("北京92#汽油") == "92#", markets._oil_label("北京92#汽油"))
check("柴油标签", markets._oil_label("北京0#柴油") == "0#柴油", markets._oil_label("北京0#柴油"))
check("省份全称收敛", markets.resolve_province("广东省") == ("广东", "guangdong"))
check("自治区收敛", markets.resolve_province("内蒙古自治区") == ("内蒙古", "neimenggu"))
check("陕西用 shanxi-3", markets.resolve_province("陕西") == ("陕西", "shanxi-3"))
check("认不出回落广东", markets.resolve_province("火星") == ("广东", "guangdong"))

# ════════════════════════════════════════════
# 3) 资讯解析（用固定样本，走假网络）
# ════════════════════════════════════════════

print("3) 资讯解析")
RSS_XML = ('<rss><channel><item><title><![CDATA[标题一]]></title><link>http://a</link>'
           '<pubDate>2026-11-30</pubDate></item><item><title>标题二</title>'
           '<link>http://b</link></item></channel></rss>')
CCTV_JS = 'news({"data":{"list":[{"title":"央视一条","url":"http://c","focus_date":"2026-11-30 10:00:00","brief":"摘要"}]}})'
WEIBO_JSON = {"data": {"realtime": [
    {"word": "热搜一", "num": 1234567, "label_name": "热"},
    {"word": "热搜二", "num": 999, "label_name": "新"},
    {"word": "", "num": 1},
    {"word": "广告", "num": 2, "is_ad": 1},
]}}
DOUYIN_JSON = {"data": {"word_list": [
    {"word": "抖音二", "hot_value": 200, "position": 2},
    {"word": "抖音一", "hot_value": 100, "position": 1},
]}}

_orig_text, _orig_json = news.net.text, news.net.json_data
try:
    news.net.text = lambda *a, **k: RSS_XML
    rows = news._people_rss("domestic", 5)
    check("RSS 去 CDATA", rows["items"][0]["title"] == "标题一", rows["items"][0])
    check("RSS 条数上限", len(news._people_rss("domestic", 1)["items"]) == 1)

    news.net.text = lambda *a, **k: CCTV_JS
    cctv = news._cctv("domestic", 5)
    check("央视 JSONP 解包", cctv["items"][0]["title"] == "央视一条", cctv["items"][0])
    check("央视时间截到分钟", cctv["items"][0]["time"] == "2026-11-30 10:00")

    news.net.text = lambda *a, **k: "not a jsonp"
    try:
        news._cctv("domestic", 5)
        check("坏 JSONP 应报错", False)
    except news.net.NetError:
        check("坏 JSONP 报 NetError", True)

    news.net.json_data = lambda *a, **k: WEIBO_JSON
    weibo = news.weibo(10)
    check("微博过滤空词与广告", [i["title"] for i in weibo["items"]] == ["热搜一", "热搜二"], weibo["items"])
    check("微博带热度", weibo["items"][0]["heat"] == 1234567)
    check("微博不显示任何标记", all(not i.get("tag") for i in weibo["items"]), weibo["items"])

    news.net.json_data = lambda *a, **k: DOUYIN_JSON
    douyin = news.douyin(10)
    check("抖音按 position 排序", [i["title"] for i in douyin["items"]] == ["抖音一", "抖音二"], douyin["items"])
finally:
    news.net.text, news.net.json_data = _orig_text, _orig_json

# ════════════════════════════════════════════
# 4) 天气映射
# ════════════════════════════════════════════

print("4) 天气描述映射")
check("clearsky_day → 晴", weather.describe_met("clearsky_day") == ("晴", "Sun"))
check("partlycloudy_night → 多云 + 月亮",
      weather.describe_met("partlycloudy_night") == ("多云", "Moon"), weather.describe_met("partlycloudy_night"))
check("heavyrain → 大雨", weather.describe_met("heavyrain")[0] == "大雨")
check("wttr 296 → 小雨", weather.describe_wttr("Light rain", 296) == ("小雨", "CloudRain"))
check("wttr 未知码走关键词", weather.describe_wttr("Smoky haze", 999)[0] == "霾")
check("风向北", weather.wind_dir(0) == "北")
check("风向东南", weather.wind_dir(135) == "东南")
check("风速文本", weather.wind_text(90, 3.2) == "东风 3.2 m/s", weather.wind_text(90, 3.2))

FUTURE = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=2)).strftime("%Y-%m-%dT%H:00:00Z")
PAST = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).strftime("%Y-%m-%dT%H:00:00Z")
SERIES = [
    {"time": PAST, "data": {"instant": {"details": {"air_temperature": 30}},
                            "next_1_hours": {"summary": {"symbol_code": "clearsky_day"},
                                             "details": {"precipitation_amount": 0}}}},
    {"time": FUTURE, "data": {"instant": {"details": {"air_temperature": 21.4}},
                              "next_1_hours": {"summary": {"symbol_code": "clearsky_night"},
                                               "details": {"precipitation_amount": 1.25}}}},
]
met_hours = weather._met_hours(SERIES)
check("met 丢掉过去的小时", len(met_hours) == 1, met_hours)
check("met 温度取整/降水保留一位", (met_hours[0]["temp"], met_hours[0]["precip"]) == (21, 1.2), met_hours[0])
check("met 夜间晴天用月亮图标", met_hours[0]["icon"] == "Moon", met_hours[0])
check("met 夜间雨天仍是雨图标", weather.describe_met("heavyrain_night") == ("大雨", "CloudRain"),
      weather.describe_met("heavyrain_night"))
ctx = net.ssl_context()
check("证书上下文可复用", isinstance(ctx, ssl.SSLContext) and net.ssl_context() is ctx)

_orig_json = weather.net.json_data
try:
    def fake_ip(url, **kw):
        if "ip-api" in url:
            raise net.NetError("ip-api 返回 429")
        if "ipwho" in url:
            return {"success": True, "latitude": 23.02, "longitude": 113.12,
                    "city": "佛山市", "region": "广东省"}
        return {"loc": "23.02,113.12", "city": "Foshan", "region": "Guangdong"}

    weather.net.json_data = fake_ip
    geo = weather.ip_coords()
    check("主定位源被限流则退备源", (geo["city"], geo["region"]) == ("佛山", "广东"), geo)

    def ipinfo_only(url, **kw):
        if "ipwho" in url:
            raise net.NetError("ipwho.is 返回 502")
        return fake_ip(url)

    weather.net.json_data = ipinfo_only
    check("第三家解析 loc 字段", weather.ip_coords()["lon"] == 113.12)

    weather.net.json_data = lambda *a, **k: (_ for _ in ()).throw(net.NetError("全挂"))
    try:
        weather.ip_coords()
        check("全部定位源失败应报错", False)
    except net.NetError:
        check("全部失败报 NetError", True)

    weather.net.json_data = lambda *a, **k: {"results": [{
        "latitude": 39.9075, "longitude": 116.397, "name": "北京市", "admin1": "北京市"}]}
    geo = weather.geocode("北京")
    check("城市名换坐标", (geo["lat"], geo["city"], geo["region"]) == (39.9075, "北京", "北京"), geo)

    warnings = []
    spot = weather._resolve_spot("测试城A", warnings)
    check("填了城市就不走自动定位", spot["source"] == "设置的城市" and not warnings, (spot, warnings))

    weather.net.json_data = lambda *a, **k: (_ for _ in ()).throw(net.NetError("查不到"))
    _orig_locate = weather.locate
    weather.locate = lambda: {"lat": 1.0, "lon": 2.0, "city": "佛山", "region": "广东",
                             "source": "IP 定位", "note": ""}
    try:
        warnings = []
        spot = weather._resolve_spot("测试城B", warnings)
        check("城市查不到退回自动定位", spot["city"] == "佛山" and bool(warnings), (spot, warnings))
    finally:
        weather.locate = _orig_locate
finally:
    weather.net.json_data = _orig_json

# ════════════════════════════════════════════
# 5) 黄历与历史
# ════════════════════════════════════════════

print("5) 黄历 / 历史整理")
BLOCK = ('<div class="wnrl_k_you" id="wnrl_k_you_id_29" style="display: block;">'
         '<div class="wnrl_k_you_id_biaoti">2026年 11月 (小) 星期一</div>'
         '<div id="wnrl_k_you_id_wnrl_riqi">30</div>'
         '<div class="wnrl_k_you_id_wnrl_nongli">十月廿二</div>'
         '<div class="wnrl_k_you_id_wnrl_nongli_ganzhi">丙午年 【马年】 己亥月 戊申日</div>'
         '<div class="wnrl_k_you_id_wnrl_yi"><span class="wnrl_k_you_id_wnrl_yi_biaoti">宜</span>'
         '<span class="wnrl_k_you_id_wnrl_yi_neirong"><a href="#">祭祀</a> <a href="#">沐浴</a></span></div>'
         '<div class="wnrl_k_you_id_wnrl_ji"><span class="wnrl_k_you_id_wnrl_ji_biaoti">忌</span>'
         '<span class="wnrl_k_you_id_wnrl_ji_neirong"><a href="#">嫁娶</a></span></div></div>'
         '<div class="wnrl_k_you" id="wnrl_k_you_id_0"><div id="wnrl_k_you_id_wnrl_riqi">01</div></div>')
block = almanac._pick_block(BLOCK, 30)
check("按日期挑出格子", bool(block))
check("宜列表", almanac._list_in(block, 'id_wnrl_yi_neirong') == ["祭祀", "沐浴"])
check("忌列表", almanac._list_in(block, 'id_wnrl_ji_neirong') == ["嫁娶"])

rows = [
    {"year": "1966", "title": "事件乙", "type": "event"},
    {"year": "1939", "title": "事件甲", "type": "event"},
    {"year": "1500", "title": "某人出生", "type": "birth"},
    {"year": "1700", "title": "某人逝世", "type": "death"},
]
items = history._normalize(rows)
check("整体按年份排序", [i["year"] for i in items] == ["1500", "1939", "1966"], items)
check("事件不足用出生补位", any(i["kind"] == "出生" for i in items), items)
check("逝世不补位", all(i["kind"] != "逝世" for i in items))
sparse = [{"year": "1900", "title": "唯一事件", "type": "event"}] + [
    {"year": str(1800 + y), "title": "出生%d" % y, "type": "birth"} for y in range(5)]
check("出生补到 6 条", len(history._normalize(sparse)) == 6, len(history._normalize(sparse)))
check("年份乱填也能排", history._normalize([{"year": "不详", "title": "无年", "type": "event"},
                                            {"year": "1900", "title": "有年", "type": "event"}])[0]["year"] == "1900")
events_only = [{"year": str(1900 + y), "title": "事件%d" % y, "type": "event"} for y in range(5)]
check("事件够 4 条不掺出生", all(i["kind"] == "事件" for i in history._normalize(events_only)))
check("最多 8 条", len(history._normalize([{"year": str(y), "title": "t%d" % y, "type": "event"} for y in range(20)])) == 8)

# ════════════════════════════════════════════
# 5b) 外链交给默认浏览器
# ════════════════════════════════════════════

print("5b) 外链打开")
opened = []
_orig_startfile = getattr(main.os, "startfile", None)
try:
    main.os.startfile = lambda url: opened.append(url)
    check("点条目交给默认浏览器",
          main.handle_open({"url": "https://news.cctv.com/2026/a.shtml"})["opened"] is True
          and opened[-1] == "https://news.cctv.com/2026/a.shtml", opened)
    for bad in ["javascript:alert(1)", "file:///C:/Windows/win.ini", "//example.com", ""]:
        try:
            main.handle_open({"url": bad})
            check("拒绝危险链接：%s" % (bad or "空链接"), False)
        except ValueError:
            check("拒绝危险链接：%s" % (bad or "空链接"), True)
    check("危险链接没被打开", len(opened) == 1, opened)
finally:
    if _orig_startfile is None:
        del main.os.startfile
    else:
        main.os.startfile = _orig_startfile

# ════════════════════════════════════════════
# 6) 端到端：假宿主 + 真进程（不联网）
# ════════════════════════════════════════════

print("6) 端到端：sdk 握手与配置读取")


class FakeHost:
    def __init__(self):
        self.config = {"city": "佛山", "province": "广东"}
        self.methods = []
        host = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt, *args):
                return

            def _reply(self, payload):
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                if self.headers.get("X-Plugin-Token") != TOKEN:
                    self._reply({"ok": False, "error": "token 无效"})
                    return
                length = int(self.headers.get("Content-Length", "0") or 0)
                req = json.loads(self.rfile.read(length).decode("utf-8"))
                method = req.get("method")
                host.methods.append(method)
                if method == "plugin_get_config":
                    self._reply({"ok": True, "data": host.config})
                elif method == "plugin_set_config":
                    host.config = (req.get("params") or {}).get("config") or {}
                    self._reply({"ok": True, "data": {"saved": True}})
                else:
                    self._reply({"ok": False, "error": "unknown: %s" % method})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def wait_health(port, timeout=10):
    url = "http://127.0.0.1:%d/health" % port
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=0.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.15)
    return False


host = FakeHost()
plugin_port = free_port()
env = dict(os.environ)
env.update({
    "MYLAUNCHER_GATEWAY_URL": "http://127.0.0.1:%d" % host.port,
    "MYLAUNCHER_PLUGIN_TOKEN": TOKEN,
    "MYLAUNCHER_PLUGIN_ID": "today",
    "MYLAUNCHER_PLUGIN_DIR": HERE,
    "MYLAUNCHER_DATA_DIR": HERE,
    "MYLAUNCHER_PLUGIN_PORT": str(plugin_port),
})
proc = subprocess.Popen([sys.executable, "main.py"], cwd=HERE, env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
try:
    check("插件 10s 内 /health 就绪", wait_health(plugin_port))
    base = "http://127.0.0.1:%d/invoke" % plugin_port

    def invoke(method, params=None):
        data = json.dumps({"id": 1, "method": method, "params": params or {}}).encode("utf-8")
        req = urllib.request.Request(base, data=data, method="POST",
                                     headers={"Content-Type": "application/json", "X-Plugin-Token": TOKEN})
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

    ping = invoke("ping")
    check("ping 返回自身 id", ping["data"]["plugin"] == "today", ping)
    config = invoke("today.config")
    check("today.config 返回设置", config["data"] == {"city": "佛山", "province": "广东"}, config)

    bad = invoke("today.nope")
    check("未知方法回传错误", bad["ok"] is False and "unknown method" in bad["error"], bad)
finally:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    host.server.shutdown()

# ════════════════════════════════════════════
# 7) 联网自查（可选）
# ════════════════════════════════════════════

if "--live" in sys.argv:
    print("7) 联网自查")


    def live(name, fn, probe):
        started = time.time()
        try:
            data = fn()
            check("%s 耗时 %.1fs" % (name, time.time() - started), probe(data), str(data)[:120])
        except Exception as exc:
            check("%s 联网" % name, False, "%s: %s" % (type(exc).__name__, exc))

    live("贵金属", markets.metals, lambda d: len(d["items"]) >= 3)
    live("油价", lambda: markets.oil("广东"), lambda d: len(d["items"]) >= 3)
    live("国内要闻", lambda: news.headlines("domestic", 10), lambda d: len(d["items"]) == 10)
    live("国际要闻", lambda: news.headlines("world", 10), lambda d: len(d["items"]) == 10)
    live("微博热搜", lambda: news.weibo(10), lambda d: len(d["items"]) == 10)
    live("抖音热搜", lambda: news.douyin(10), lambda d: len(d["items"]) == 10)
    live("天气", weather.forecast,
         lambda d: len(d["hours"]) >= 20 and d["granularity"] == "hour")
    live("黄历", almanac.fetch, lambda d: bool(d["yi"]))
    live("历史", history.events, lambda d: len(d["items"]) >= 3)

print()
if failures:
    print("失败 %d 项：%s" % (len(failures), ", ".join(failures)))
    sys.exit(1)
print("全部通过")
