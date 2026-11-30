"""定位与逐小时天气。

定位顺序：
  1. 插件设置里手动填的城市（只影响显示名，坐标仍来自下面两级）
  2. Windows 定位服务（Windows.Devices.Geolocation，经 PowerShell 调 WinRT）
  3. IP 定位兜底（ip-api，返回中文省市名）

为什么要检查注册表：系统的「位置服务」被关掉时，WinRT 调用会一直挂着不返回，
白等 8 秒。先读 ConsentStore，是 Deny 就直接跳过去用 IP。

天气源两家，按可用性降级：
  MET Norway  —— 真·逐小时，免 key（证书链由 net.ssl_context 补齐）
  wttr.in     —— 3 小时粒度，做兜底
返回值里带 granularity，前端据此标注「逐小时」还是「每 3 小时」，
不把 3 小时的数据说成逐小时。
"""

import datetime as dt
import re
import subprocess
import urllib.parse

import cache
import net

MET_URL = ("https://api.met.no/weatherapi/locationforecast/2.0/compact"
           "?lat=%.4f&lon=%.4f")
WTTR_URL = "https://wttr.in/%s,%s?format=j1"
GEOCODE_URL = ("https://geocoding-api.open-meteo.com/v1/search"
               "?name=%s&count=1&language=zh&format=json")
IP_API = "http://ip-api.com/json/?lang=zh-CN&fields=status,country,regionName,city,lat,lon"
IP_WHOIS = "https://ipwho.is/?lang=zh-CN"
IP_INFO = "https://ipinfo.io/json"

GEO_TTL = 1800

_CONSENT = r"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\location"

_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Devices.Geolocation.Geolocator, Windows.Devices.Geolocation, ContentType = WindowsRuntime] | Out-Null
$locator = New-Object Windows.Devices.Geolocation.Geolocator
$op = $locator.GetGeopositionAsync()
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
$task = $asTask.MakeGenericMethod([Windows.Devices.Geolocation.Geoposition]).Invoke($null, @($op))
if ($task.Wait(8000)) {
  $p = $task.Result.Coordinate.Point.Position
  Write-Output ('{0},{1}' -f $p.Latitude, $p.Longitude)
} else { Write-Output 'TIMEOUT' }
"""

# MET Norway symbol_code → (中文, 图标名)；按关键字匹配，覆盖 day/night 后缀
_SYMBOLS = [
    ("thunder", "雷阵雨", "CloudLightning"),
    ("heavyrain", "大雨", "CloudRain"),
    ("lightrain", "小雨", "CloudDrizzle"),
    ("drizzle", "毛毛雨", "CloudDrizzle"),
    ("rain", "雨", "CloudRain"),
    ("heavysnow", "大雪", "CloudSnow"),
    ("lightsnow", "小雪", "CloudSnow"),
    ("sleet", "雨夹雪", "CloudSnow"),
    ("snow", "雪", "CloudSnow"),
    ("fog", "雾", "Cloud"),
    ("partlycloudy", "多云", "CloudSun"),
    ("cloudy", "阴", "Cloud"),
    ("fair", "晴间多云", "CloudSun"),
    ("clearsky", "晴", "Sun"),
]

# wttr 只有英文描述，先按 WWO 代码查表，再退回关键词
_WTTR_CODES = {
    113: ("晴", "Sun"), 116: ("多云", "CloudSun"), 119: ("阴", "Cloud"),
    122: ("阴", "Cloud"), 143: ("薄雾", "Cloud"), 176: ("零星小雨", "CloudRain"),
    179: ("零星小雪", "CloudSnow"), 182: ("零星雨夹雪", "CloudSnow"),
    185: ("零星冻雨", "CloudSnow"), 200: ("雷阵雨", "CloudLightning"),
    227: ("吹雪", "CloudSnow"), 230: ("暴风雪", "CloudSnow"),
    248: ("雾", "Cloud"), 260: ("冻雾", "Cloud"), 263: ("零星毛毛雨", "CloudDrizzle"),
    266: ("毛毛雨", "CloudDrizzle"), 281: ("冻毛毛雨", "CloudDrizzle"),
    284: ("强冻毛毛雨", "CloudDrizzle"), 293: ("零星小雨", "CloudRain"),
    296: ("小雨", "CloudRain"), 299: ("间歇中雨", "CloudRain"),
    302: ("中雨", "CloudRain"), 305: ("间歇大雨", "CloudRain"),
    308: ("大雨", "CloudRain"), 311: ("小冻雨", "CloudSnow"),
    314: ("中到大冻雨", "CloudSnow"), 317: ("小雨夹雪", "CloudSnow"),
    320: ("中到大雨夹雪", "CloudSnow"), 323: ("零星小雪", "CloudSnow"),
    326: ("小雪", "CloudSnow"), 329: ("零星中雪", "CloudSnow"),
    332: ("中雪", "CloudSnow"), 335: ("零星大雪", "CloudSnow"),
    338: ("大雪", "CloudSnow"), 350: ("冰粒", "CloudSnow"),
    353: ("小阵雨", "CloudRain"), 356: ("中到大阵雨", "CloudRain"),
    359: ("暴雨", "CloudRain"), 362: ("小阵雨夹雪", "CloudSnow"),
    365: ("中到大阵雨夹雪", "CloudSnow"), 368: ("小阵雪", "CloudSnow"),
    371: ("中到大阵雪", "CloudSnow"), 374: ("小冰粒", "CloudSnow"),
    377: ("中到大冰粒", "CloudSnow"), 386: ("零星雷雨", "CloudLightning"),
    389: ("中到大雷雨", "CloudLightning"), 392: ("零星雷雪", "CloudLightning"),
    395: ("中到大雷雪", "CloudLightning"),
}

_WTTR = [
    ("thunder", "雷阵雨", "CloudLightning"),
    ("blizzard", "暴雪", "CloudSnow"),
    ("snow", "雪", "CloudSnow"),
    ("sleet", "雨夹雪", "CloudSnow"),
    ("ice", "冻雨", "CloudSnow"),
    ("heavy rain", "大雨", "CloudRain"),
    ("torrential", "暴雨", "CloudRain"),
    ("drizzle", "毛毛雨", "CloudDrizzle"),
    ("rain", "雨", "CloudRain"),
    ("haze", "霾", "Cloud"),
    ("fog", "雾", "Cloud"),
    ("mist", "薄雾", "Cloud"),
    ("overcast", "阴", "Cloud"),
    ("cloudy", "多云", "CloudSun"),
    ("clear", "晴", "Sun"),
    ("sunny", "晴", "Sun"),
]

_WIND_DIRS = ["北", "东北", "东", "东南", "南", "西南", "西", "西北"]


# ════════════════════════════════════════════
# 定位
# ════════════════════════════════════════════

def location_enabled():
    """系统「位置服务」总开关。读不到就当可用，让 WinRT 自己失败。"""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _CONSENT) as key:
            return str(winreg.QueryValueEx(key, "Value")[0]).lower() != "deny"
    except OSError:
        return True


def windows_coords():
    """Windows 定位服务坐标；关闭、拒绝授权或超时都返回 None。"""
    if not location_enabled():
        return None
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_SCRIPT],
            capture_output=True, timeout=20, creationflags=flags,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    out = (proc.stdout or b"").decode("utf-8", "replace").strip()
    match = re.search(r"(-?\d+\.\d+),\s*(-?\d+\.\d+)", out)
    if not match:
        return None
    return float(match.group(1)), float(match.group(2))


def _geo(lat, lon, city, region):
    return {
        "lat": float(lat),
        "lon": float(lon),
        "city": (city or "").rstrip("市"),
        "region": (region or "").rstrip("省市"),
    }


def _ip_api():
    data = net.json_data(IP_API, timeout=8)
    if data.get("status") != "success":
        raise net.NetError("ip-api 未返回定位")
    return _geo(data["lat"], data["lon"], data.get("city"), data.get("regionName"))


def _ip_whois():
    data = net.json_data(IP_WHOIS, timeout=8)
    if not data.get("success"):
        raise net.NetError("ipwho.is 未返回定位")
    return _geo(data["latitude"], data["longitude"], data.get("city"), data.get("region"))


def _ip_info():
    data = net.json_data(IP_INFO, timeout=8)
    lat, lon = str(data.get("loc") or "").split(",")[:2]
    return _geo(lat, lon, data.get("city"), data.get("region"))


_IP_SOURCES = [("ip-api", _ip_api), ("ipwho.is", _ip_whois), ("ipinfo", _ip_info)]


def ip_coords():
    """按顺序试几家免费定位服务，谁先成算谁的（都会限流，所以结果要缓存）。"""
    errors = []
    for name, probe in _IP_SOURCES:
        try:
            return probe()
        except (net.NetError, ValueError, TypeError, KeyError) as exc:
            errors.append("%s（%s）" % (name, exc))
    raise net.NetError("IP 定位都失败了：%s" % "、".join(errors)[:160])


def locate():
    """返回 {lat, lon, city, region, source, note}；结果缓存半小时。"""
    return cache.remember("geo", GEO_TTL, _locate)


def geocode(name):
    """城市名 → 坐标。只用在用户手填城市的场合，避免「名字变了数据没变」。"""
    data = net.json_data(GEOCODE_URL % urllib.parse.quote(name), timeout=10)
    rows = data.get("results") or []
    if not rows:
        raise net.NetError("查不到城市「%s」" % name)
    row = rows[0]
    return {
        "lat": float(row["latitude"]),
        "lon": float(row["longitude"]),
        "city": (row.get("name") or name).rstrip("市"),
        "region": (row.get("admin1") or "").rstrip("省市"),
        "source": "设置的城市",
        "note": "",
    }


def _locate():
    ip = None
    try:
        ip = ip_coords()
    except net.NetError:
        pass
    coords = windows_coords()
    if coords:
        return {
            "lat": coords[0], "lon": coords[1],
            "city": (ip or {}).get("city") or "当前位置",
            "region": (ip or {}).get("region") or "",
            "source": "Windows 定位", "note": "",
        }
    if ip:
        return {
            "lat": ip["lat"], "lon": ip["lon"], "city": ip["city"] or "当前位置",
            "region": ip["region"], "source": "IP 定位",
            "note": "" if location_enabled() else "系统位置服务已关闭",
        }
    raise net.NetError("拿不到定位：系统定位不可用，IP 定位也没连上")


# ════════════════════════════════════════════
# 天气描述
# ════════════════════════════════════════════

def describe_met(symbol):
    code = (symbol or "").lower()
    night = "night" in code or "polar" in code
    for key, text, icon in _SYMBOLS:
        if key in code:
            if night:
                icon = {"Sun": "Moon", "CloudSun": "Moon"}.get(icon, icon)
            return text, icon
    return "未知", "Cloud"


def describe_wttr(desc, code=None):
    try:
        numeric = int(code)
    except (TypeError, ValueError):
        numeric = 0
    if numeric in _WTTR_CODES:
        return _WTTR_CODES[numeric]
    text = (desc or "").lower()
    for key, name, icon in _WTTR:
        if key in text:
            return name, icon
    return (desc or "未知"), "Cloud"


def wind_dir(degrees):
    try:
        idx = int((float(degrees) % 360) / 45.0 + 0.5) % 8
    except (TypeError, ValueError):
        return ""
    return _WIND_DIRS[idx]


def wind_text(degrees, speed):
    return "%s风 %s m/s" % (wind_dir(degrees) or "北", speed)


def _local_now():
    return dt.datetime.now().astimezone()


# ════════════════════════════════════════════
# 数据源
# ════════════════════════════════════════════

def _met_hours(series):
    now = dt.datetime.now(dt.timezone.utc)
    rows = []
    for point in series:
        try:
            when = dt.datetime.fromisoformat(point["time"].replace("Z", "+00:00"))
        except ValueError:
            continue
        if when < now - dt.timedelta(hours=1):
            continue
        details = point["data"]["instant"]["details"]
        symbol = ((point["data"].get("next_1_hours") or {}).get("summary") or {}).get("symbol_code", "")
        text, icon = describe_met(symbol)
        local = when.astimezone()
        rows.append({
            "time": local.strftime("%H:%M"),
            "hour": local.hour,
            "temp": round(float(details.get("air_temperature", 0))),
            "text": text, "icon": icon,
            "precip": round(float(((point["data"].get("next_1_hours") or {})
                                   .get("details") or {}).get("precipitation_amount", 0) or 0), 1),
        })
        if len(rows) >= 24:
            break
    return rows


def _from_met(spot):
    data = net.json_data(MET_URL % (spot["lat"], spot["lon"]),
                         headers={"User-Agent": "MyLauncherToday/1.0 (local desktop app)"},
                         timeout=15)
    series = ((data.get("properties") or {}).get("timeseries")) or []
    if not series:
        raise net.NetError("天气接口没有返回预报")
    details = series[0]["data"]["instant"]["details"]
    symbol = ((series[0]["data"].get("next_1_hours") or {}).get("summary") or {}).get("symbol_code", "")
    text, icon = describe_met(symbol)
    return {
        "granularity": "hour",
        "provider": "MET Norway",
        "now": {
            "temp": round(float(details.get("air_temperature", 0))),
            "text": text, "icon": icon,
            "humidity": round(float(details.get("relative_humidity", 0) or 0)),
            "wind": wind_text(details.get("wind_from_direction"),
                              round(float(details.get("wind_speed", 0) or 0), 1)),
            "pressure": round(float(details.get("air_pressure_at_sea_level", 0) or 0)),
        },
        "hours": _met_hours(series),
    }


def _wttr_hours(days):
    """wttr 的 hourly 是 3 小时一档，取未来 24 小时共 8 档。"""
    now = _local_now()
    rows = []
    for offset, day in enumerate(days[:2]):
        base = now.date() + dt.timedelta(days=offset)
        for slot in day.get("hourly") or []:
            try:
                hour = int(str(slot.get("time", "0")).zfill(4)) // 100
            except ValueError:
                continue
            when = dt.datetime.combine(base, dt.time(hour=hour)).replace(tzinfo=now.tzinfo)
            if when < now.replace(minute=0, second=0, microsecond=0):
                continue
            desc = ((slot.get("weatherDesc") or [{}])[0]).get("value", "")
            text, icon = describe_wttr(desc, slot.get("weatherCode"))
            rows.append({
                "time": when.strftime("%H:%M"),
                "hour": hour,
                "temp": int(slot.get("tempC") or 0),
                "text": text, "icon": icon,
                "precip": int(slot.get("chanceofrain") or 0),
            })
    return rows[:8]


def _from_wttr(spot):
    data = net.json_data(WTTR_URL % (spot["lat"], spot["lon"]), timeout=25)
    current = (data.get("current_condition") or [{}])[0]
    desc = ((current.get("weatherDesc") or [{}])[0]).get("value", "")
    text, icon = describe_wttr(desc, current.get("weatherCode"))
    hours = _wttr_hours(data.get("weather") or [])
    if not hours:
        raise net.NetError("天气接口没有返回预报")
    return {
        "granularity": "3h",
        "provider": "wttr.in",
        "now": {
            "temp": int(current.get("temp_C") or 0),
            "text": text, "icon": icon,
            "humidity": int(current.get("humidity") or 0),
            "wind": "%s %s km/h" % (wind_dir(current.get("winddirDegree")),
                                              current.get("windspeedKmph", "")),
            "pressure": int(current.get("pressure") or 0),
        },
        "hours": hours,
    }


def _resolve_spot(city_hint, warnings):
    """手填了城市就按城市取坐标；查不到再退回自动定位，并在 warning 里说明。"""
    hint = (city_hint or "").strip()
    if hint:
        try:
            return cache.remember("geocode:%s" % hint, 86400, lambda: geocode(hint))
        except net.NetError as exc:
            warnings.append("设置的城市「%s」查不到（%s），已改用自动定位" % (hint, exc))
    return locate()


def forecast(city_hint=""):
    warnings = []
    spot = _resolve_spot(city_hint, warnings)
    payload = None
    try:
        payload = _from_met(spot)
    except net.NetError as exc:
        warnings.append("逐小时源不可用（%s），已降级为 3 小时粒度" % exc)
    if payload is None:
        payload = _from_wttr(spot)
    temps = [h["temp"] for h in payload["hours"]] or [payload["now"]["temp"]]
    payload.update({
        "city": spot.get("city") or "当前位置",
        "region": spot.get("region") or "",
        "source": spot.get("source") or "",
        "note": spot.get("note") or "",
        "warning": "；".join(warnings),
        "high": max(temps),
        "low": min(temps),
    })
    return payload
