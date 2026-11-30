"""最小 HTTP 工具：统一 UA、超时、编码与 JSON 解包。

只做三件事：取字节、猜编码、解析 JSON。业务重试与降级交给各模块，
这样每个数据源都能自己决定「失败了怎么办」。
"""

import gzip
import json
import ssl
import urllib.error
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

_CTX = None


class NetError(Exception):
    """请求失败：超时、非 200、编码或 JSON 解析失败。"""


def ssl_context():
    """把 Windows 证书存储里的根证书与中间证书补进信任库。

    精简过的 Python 发行版常常只带几十张根证书，访问 Let's Encrypt 之类
    （比如 api.met.no）会报 CERTIFICATE_VERIFY_FAILED。Windows 自带的证书
    存储通常比 Python 自带的全，读进来即可，不必再带一份 CA 包。
    """
    global _CTX
    if _CTX is not None:
        return _CTX
    ctx = ssl.create_default_context()
    if hasattr(ssl, "enum_certificates"):          # 只有 Windows 有
        for store in ("ROOT", "CA"):
            try:
                certs = ssl.enum_certificates(store)
            except OSError:
                continue
            for der, encoding, _trust in certs:
                if encoding != "x509_asn":
                    continue
                try:
                    ctx.load_verify_locations(cadata=der)
                except (ssl.SSLError, ValueError):
                    continue
    _CTX = ctx
    return ctx


def fetch(url, headers=None, timeout=12, referer=""):
    """取原始字节。异常统一转成 NetError，避免上层到处写 except。"""
    hdrs = {"User-Agent": UA, "Accept": "*/*", "Accept-Encoding": "gzip"}
    if referer:
        hdrs["Referer"] = referer
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl_context()) as resp:
            raw = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            return raw
    except urllib.error.HTTPError as exc:
        raise NetError("%s 返回 %s" % (url.split("/")[2], exc.code)) from exc
    except (urllib.error.URLError, OSError) as exc:
        raise NetError("%s 无法访问：%s" % (url.split("/")[2], exc)) from exc


def text(url, encoding=None, **kw):
    """取文本。encoding 给定时优先，其余按 utf-8 → gbk 依次尝试。"""
    raw = fetch(url, **kw)
    for enc in [encoding, "utf-8", "gbk", "gb18030"]:
        if not enc:
            continue
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def json_data(url, **kw):
    raw = fetch(url, **kw)
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError as exc:
        raise NetError("返回不是合法 JSON：%s" % url.split("/")[2]) from exc


def js_variable(body, name, encoding="utf-8"):
    """解包 `var xxx={...};` / `xxx({...})` 这类 JSONP 响应。"""
    start = body.find("{", body.find(name)) if name else body.find("{")
    if start < 0:
        raise NetError("响应里找不到 JSON：%s" % name)
    end = body.rfind("}")
    if end <= start:
        raise NetError("响应 JSON 不完整：%s" % name)
    try:
        return json.loads(body[start:end + 1])
    except ValueError as exc:
        raise NetError("JSON 解析失败：%s" % name) from exc
