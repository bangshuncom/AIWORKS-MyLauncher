"""便签数据层：纯函数，不碰 HTTP 也不碰宿主，方便单独测试。

存储形状（data/plugins/note.json）：

    {
      "version": 1,
      "notes": [
        {"id": "9f2c...", "title": "", "body": "", "color": "yellow",
         "pinned": false,
         "created_at": "2026-11-27T12:00:00+08:00",
         "updated_at": "2026-11-27T12:00:00+08:00"}
      ]
    }

字段全部容忍缺失：磁盘上的 JSON 可能被人手改过，`normalize()` 负责收敛，
坏条目直接丢弃，不让一条脏数据把整个插件搞崩。
"""

from datetime import datetime
from uuid import uuid4

MAX_NOTES = 500
MAX_BODY = 20000
MAX_TITLE = 120

COLORS = ("yellow", "blue", "green", "pink", "purple", "gray")
DEFAULT_COLOR = "yellow"
EMPTY_TITLE = "空白便签"


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _clean_text(value, limit):
    """统一换行、截断长度；非字符串一律当空。"""
    if not isinstance(value, str):
        return ""
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    return value[:limit]


def normalize(raw):
    """把任意 JSON 收敛成合法状态。"""
    notes = []
    seen = set()
    items = raw.get("notes") if isinstance(raw, dict) else None
    for item in items or []:
        if not isinstance(item, dict):
            continue
        note_id = str(item.get("id") or "").strip()
        if not note_id or note_id in seen:
            continue
        seen.add(note_id)
        color = item.get("color")
        notes.append({
            "id": note_id,
            "title": _clean_text(item.get("title"), MAX_TITLE),
            "body": _clean_text(item.get("body"), MAX_BODY),
            "color": color if color in COLORS else DEFAULT_COLOR,
            "pinned": bool(item.get("pinned")),
            "created_at": str(item.get("created_at") or ""),
            "updated_at": str(item.get("updated_at") or ""),
        })
        if len(notes) >= MAX_NOTES:
            break
    return {"version": 1, "notes": notes}


def new_note(state, title="", body="", color=DEFAULT_COLOR):
    """新建一条并放在最前面，返回 (state, note)。

    新建时显式传 title/body，是为了让「速记」能直接带一段内容进来；
    留空就是一张空白便签，用户接着写。
    """
    now = now_iso()
    note = {
        "id": uuid4().hex[:12],
        "title": _clean_text(title, MAX_TITLE),
        "body": _clean_text(body, MAX_BODY),
        "color": color if color in COLORS else DEFAULT_COLOR,
        "pinned": False,
        "created_at": now,
        "updated_at": now,
    }
    state["notes"].insert(0, note)
    del state["notes"][MAX_NOTES:]
    return state, note


def patch_note(state, note_id, patch):
    """按字段打补丁；返回改后的 note，找不到返回 None。"""
    for note in state["notes"]:
        if note["id"] != note_id:
            continue
        if "title" in patch:
            note["title"] = _clean_text(patch.get("title"), MAX_TITLE)
        if "body" in patch:
            note["body"] = _clean_text(patch.get("body"), MAX_BODY)
        color = patch.get("color")
        if color in COLORS:
            note["color"] = color
        if "pinned" in patch:
            note["pinned"] = bool(patch["pinned"])
        note["updated_at"] = now_iso()
        return note
    return None


def delete_note(state, note_id):
    before = len(state["notes"])
    state["notes"] = [n for n in state["notes"] if n["id"] != note_id]
    return len(state["notes"]) != before


def display_title(note):
    """标题留空时用正文首行顶上——列表里不能出现一排「无标题」。"""
    title = (note.get("title") or "").strip()
    if title:
        return title
    for line in (note.get("body") or "").splitlines():
        line = line.strip()
        if line:
            return line[:40]
    return EMPTY_TITLE


def snippet(note, limit=80):
    """列表第二行：正文压成一行；正文以标题开头时去掉重复部分。"""
    body = " ".join((note.get("body") or "").split())
    title = (note.get("title") or "").strip()
    if title and body.startswith(title):
        body = body[len(title):].strip()
    return body[:limit]


def _timestamp(note):
    raw = note.get("updated_at") or note.get("created_at") or ""
    try:
        return datetime.fromisoformat(raw).timestamp()
    except (ValueError, OSError):
        return 0.0


def visible_notes(state, query=""):
    """置顶优先、其余按更新时间倒序；附带界面要用的派生字段。"""
    keyword = (query or "").strip().lower()
    notes = state["notes"]
    if keyword:
        notes = [n for n in notes
                 if keyword in display_title(n).lower() or keyword in (n.get("body") or "").lower()]
    ordered = sorted(notes, key=lambda n: (0 if n.get("pinned") else 1, -_timestamp(n)))
    return [dict(n, display_title=display_title(n), snippet=snippet(n)) for n in ordered]


def stats(state):
    notes = state["notes"]
    return {"total": len(notes), "pinned": sum(1 for n in notes if n.get("pinned"))}
