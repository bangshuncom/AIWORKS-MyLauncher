"""待办插件入口。

清单存在插件自己的私有配置 data/plugins/plan.json，不写宿主的条目库，
所以只需要 api:basic / config:self，不申请任何敏感权限。

对外方法：
  plan.state                        -> 快照（分组 + 统计）
  plan.create {title, note?, priority?, due?}   -> 快照
  plan.update {id, patch}           -> 快照
  plan.toggle {id, done?}           -> 快照（不传 done 就取反）
  plan.delete {id}                  -> 快照
  plan.clear_done                   -> 快照
  ping                              -> 自检

写操作全程持锁：网关并发处理请求，读-改-写必须串行，
否则快速连点（勾选 + 删除）会互相覆盖丢数据。
"""

import threading

import planlib
import sdk

_lock = threading.Lock()


def _load():
    """读私有配置；宿主没写过或读失败都当成空清单。"""
    try:
        raw = sdk.config_get()
    except sdk.HostError:
        raw = {}
    return planlib.normalize(raw)


def _save(state):
    sdk.config_set(state)


def _snapshot(state):
    return planlib.decorate(state)


def _require_id(params):
    task_id = str(params.get("id") or "")
    if not task_id:
        raise ValueError("缺少事项 id")
    return task_id


def handle_ping(_params):
    state = _load()
    return {"pong": True, "plugin": sdk.PLUGIN_ID, "tasks": len(state["tasks"])}


def handle_state(_params):
    return _snapshot(_load())


def handle_create(params):
    title = planlib._clean_text(params.get("title"), planlib.MAX_TITLE)
    if not title:
        raise ValueError("事项标题不能为空")
    with _lock:
        state = _load()
        state, task = planlib.new_task(
            state,
            title=title,
            note=params.get("note") or "",
            priority=params.get("priority") or planlib.DEFAULT_PRIORITY,
            due=params.get("due") or "",
        )
        _save(state)
    return {"task": task, **_snapshot(state)}


def handle_update(params):
    task_id = _require_id(params)
    patch = params.get("patch")
    if not isinstance(patch, dict):
        raise ValueError("patch 必须是对象")
    with _lock:
        state = _load()
        task = planlib.patch_task(state, task_id, patch)
        if task is None:
            raise ValueError("事项不存在（可能已删除）")
        _save(state)
    return {"task": task, **_snapshot(state)}


def handle_toggle(params):
    task_id = _require_id(params)
    with _lock:
        state = _load()
        current = planlib.find(state, task_id)
        if current is None:
            raise ValueError("事项不存在（可能已删除）")
        done = params.get("done")
        target = (not current["done"]) if done is None else bool(done)
        task = planlib.set_done(state, task_id, target)
        _save(state)
    return {"task": task, **_snapshot(state)}


def handle_delete(params):
    task_id = _require_id(params)
    with _lock:
        state = _load()
        if not planlib.delete_task(state, task_id):
            raise ValueError("事项不存在（可能已删除）")
        _save(state)
    return _snapshot(state)


def handle_clear_done(_params):
    with _lock:
        state = _load()
        removed = planlib.clear_done(state)
        if removed:
            _save(state)
    return {"removed": removed, **_snapshot(state)}


if __name__ == "__main__":
    sdk.serve({
        "ping": handle_ping,
        "plan.state": handle_state,
        "plan.create": handle_create,
        "plan.update": handle_update,
        "plan.toggle": handle_toggle,
        "plan.delete": handle_delete,
        "plan.clear_done": handle_clear_done,
    })
