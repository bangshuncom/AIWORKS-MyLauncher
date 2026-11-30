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

import cache
import lunar
import markets
import net
import news
import sdk
import almanac
import history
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
    })
