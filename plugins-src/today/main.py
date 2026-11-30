"""「今日」插件入口。

一屏九块内容，每块一个方法，由前端并发调用：
  today.markets  今日贵金属
  today.oil      今日油价（默认按 IP 所在省）
  today.news     国内 / 国际 / 微博 / 抖音 前 10
  today.weather  定位 + 未来 24 小时逐小时天气
  today.almanac  农历、干支、宜忌
  today.history  历史上的今天

分块而不是一个 snapshot：慢的板块（天气要定位、历史要读缓存）不会拖住
其它板块，前端哪块失败就在哪块上重试。

所有外部请求都带 TTL 缓存，见各 TTL 常量。
"""

import os
import urllib.parse
import webbrowser

import almanac
import cache
import history
import lunar
import markets
import net
import news
import sdk
import weather

TTL = {
    "markets": 120,
    "oil": 3600,
    "news": 300,
    "hot": 180,
    "weather": 600,
    "almanac": 6 * 3600,
    "history": 12 * 3600,
}


def handle_ping(_params):
    return {"pong": True, "plugin": sdk.PLUGIN_ID, "date": lunar.info()["solar"]}


def handle_config(_params):
    """把插件设置（城市/省份）交给前端，前端据此覆盖自动定位。"""
    try:
        return sdk.config_get() or {}
    except sdk.HostError:
        return {}


def handle_markets(_params):
    return cache.remember("markets", TTL["markets"], markets.metals)


def handle_oil(params):
    province = (params.get("province") or "").strip()
    if not province:
        try:
            province = weather.locate().get("region", "")
        except net.NetError:
            province = ""
    short, _ = markets.resolve_province(province)
    return cache.remember("oil:%s" % short, TTL["oil"], lambda: markets.oil(short))


def handle_news(params):
    kind = params.get("kind") or "domestic"
    ttl = TTL["hot"] if kind in ("weibo", "douyin") else TTL["news"]
    limit = int(params.get("limit") or 10)
    return cache.remember("news:%s:%d" % (kind, limit), ttl, lambda: news.hot(kind, limit))


def handle_weather(params):
    city = (params.get("city") or "").strip()
    return cache.remember("weather:%s" % city, TTL["weather"],
                          lambda: weather.forecast(city))


def handle_almanac(_params):
    info = lunar.info()
    info.update({"yi": [], "ji": [], "source": ""})
    try:
        extra = cache.remember("almanac:%s" % info["solar"], TTL["almanac"], almanac.fetch)
    except (net.NetError, OSError):
        return info
    info["yi"] = extra.get("yi") or []
    info["ji"] = extra.get("ji") or []
    info["festival"] = info["festival"] or extra.get("festival") or ""
    info["source"] = extra.get("source") or ""
    return info


def handle_open(params):
    """用系统默认浏览器打开链接。

    插件本身是本机进程，os.startfile 就是 ShellExecute，跟宿主自己的
    open_external_url 走的是同一条系统路径；不必绕宿主 IPC（插件窗口
    的 label 是 plugin-<id>，拿不到主窗口那套 Tauri 能力）。
    链接来自外部资讯源，所以只放行 http/https。
    """
    url = (params.get("url") or "").strip()
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError as exc:
        raise ValueError("链接格式不对：%s" % exc) from exc
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError("只支持 http/https 链接")
    if len(url) > 2048:
        raise ValueError("链接过长")
    try:
        if hasattr(os, "startfile"):          # Windows
            os.startfile(url)
        else:
            webbrowser.open(url)
    except OSError as exc:
        raise RuntimeError("无法打开浏览器：%s" % exc) from exc
    return {"opened": True}


def handle_history(_params):
    return cache.remember("history", TTL["history"], history.events)


if __name__ == "__main__":
    sdk.serve({
        "ping": handle_ping,
        "today.config": handle_config,
        "today.markets": handle_markets,
        "today.oil": handle_oil,
        "today.news": handle_news,
        "today.weather": handle_weather,
        "today.almanac": handle_almanac,
        "today.history": handle_history,
        "today.open": handle_open,
    })
