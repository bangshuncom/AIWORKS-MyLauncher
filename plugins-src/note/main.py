"""便签插件入口。

插件只做数据：便签存在自己的私有配置 data/plugins/note.json，
不写宿主的条目库，所以不需要 api:entries 这类敏感权限。

宿主能力：
  note.state  {query?}                     -> {notes, stats}
  note.create {title?, body?, color?}      -> {note, notes, stats}
  note.update {id, patch}                  -> {note, notes, stats}
  note.delete {id}                         -> {notes, stats}
  note.quick                               -> 新建一条并弹出便签窗口（预留给后续入口）
  ping                                     -> 自检

写操作全程持锁：网关是并发处理请求的，读-改-写之间必须串行，
否则自动保存与切换颜色撞在一起会丢一条便签。
"""

import threading

import notelib
import sdk

_lock = threading.Lock()


def _load():
    """读私有配置；宿主没写过或读失败都当成空状态。"""
    try:
        raw = sdk.config_get()
    except sdk.HostError:
        raw = {}
    return notelib.normalize(raw)


def _save(state):
    sdk.config_set(state)


def _snapshot(state, query=""):
    return {"notes": notelib.visible_notes(state, query), "stats": notelib.stats(state)}


def handle_ping(_params):
    state = _load()
    return {"pong": True, "plugin": sdk.PLUGIN_ID, "notes": len(state["notes"])}


def handle_state(params):
    return _snapshot(_load(), params.get("query") or "")


def handle_create(params):
    with _lock:
        state = _load()
        state, note = notelib.new_note(
            state,
            title=params.get("title") or "",
            body=params.get("body") or "",
            color=params.get("color") or notelib.DEFAULT_COLOR,
        )
        _save(state)
    return {"note": note, **_snapshot(state)}


def handle_update(params):
    note_id = str(params.get("id") or "")
    patch = params.get("patch")
    if not note_id:
        raise ValueError("缺少便签 id")
    if not isinstance(patch, dict):
        raise ValueError("patch 必须是对象")
    with _lock:
        state = _load()
        note = notelib.patch_note(state, note_id, patch)
        if note is None:
            raise ValueError("便签不存在（可能已在别处删除）")
        _save(state)
    return {"note": note, **_snapshot(state)}


def handle_delete(params):
    note_id = str(params.get("id") or "")
    if not note_id:
        raise ValueError("缺少便签 id")
    with _lock:
        state = _load()
        if not notelib.delete_note(state, note_id):
            raise ValueError("便签不存在（可能已删除）")
        _save(state)
    return _snapshot(state)


def handle_quick(_params):
    """新建一张空白便签，然后请宿主把便签窗口弹出来。

    底栏的「速记」按钮已按需求撤掉，这个方法保留下来给后续入口
    （全局热键、托盘菜单之类）复用，自检里也还在覆盖它。
    窗口由宿主创建，本进程在调用返回后可能被回收——宿主侧对
    「已经开了窗口」的插件不会立刻停止，否则窗口会拿着失效 token。
    """
    with _lock:
        state = _load()
        state, note = notelib.new_note(state)
        _save(state)
    try:
        sdk.host("plugin_open_window")
        opened = True
    except sdk.HostError as exc:
        print("[note] 打开窗口失败: %s" % exc, flush=True)
        opened = False
    return {"note": note, "opened": opened}


if __name__ == "__main__":
    sdk.serve({
        "ping": handle_ping,
        "note.state": handle_state,
        "note.create": handle_create,
        "note.update": handle_update,
        "note.delete": handle_delete,
        "note.quick": handle_quick,
    })
