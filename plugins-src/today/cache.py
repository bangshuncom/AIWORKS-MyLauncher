"""进程内 TTL 缓存 + 单飞。

插件窗口关掉进程就没了，所以只做几秒到几小时的短缓存，用来扛住「反复打开
窗口」「一次开窗并发拉 9 个板块」这两件事，不做持久化。

remember() 对同一个 key 只允许一个线程真正去抓，其余线程等它的结果——
避免开窗瞬间同一个接口被并发打 3 次。
"""

import threading
import time

_store = {}
_locks = {}
_guard = threading.Lock()


def _lock_for(key):
    with _guard:
        return _locks.setdefault(key, threading.Lock())


def get(key):
    item = _store.get(key)
    if not item:
        return None
    value, expire_at = item
    if time.time() > expire_at:
        _store.pop(key, None)
        return None
    return value


def put(key, value, ttl):
    _store[key] = (value, time.time() + max(1, ttl))
    return value


def remember(key, ttl, producer):
    """命中直接返回；未命中时用 producer() 生成并写入，单飞。"""
    cached = get(key)
    if cached is not None:
        return cached
    with _lock_for(key):
        cached = get(key)
        if cached is not None:
            return cached
        return put(key, producer(), ttl)


def invalidate(prefix=""):
    for key in list(_store):
        if key.startswith(prefix):
            _store.pop(key, None)
