"""计划清单的数据层：纯函数，不碰 HTTP / 配置 / 时间之外的东西。

一份待办清单的全部状态就是 {"version": 1, "tasks": [...]}，存到插件私有配置。
这里负责三件事：

1. 收敛脏数据 —— normalize() 保证读出来的东西永远能渲染；
2. 改一条数据 —— new_task / patch_task / set_done / delete_task；
3. 排布视图 —— decorate() 按「逾期 / 今天 / 本周 / 以后 / 未安排 / 已完成」
   分组并排序，分组和「今天是哪天」都在服务端算，避免前端和 Python
   各自按自己的时区判日期，出现两边不一致。

分组只由 due 决定，界面上移动分组 = 改 due，没有隐藏状态。
"""

import datetime
import re
import secrets

MAX_TITLE = 200
MAX_NOTE = 4000

PRIORITIES = ("high", "normal", "low")
DEFAULT_PRIORITY = "normal"

# 视图顺序：先催后放，已完成永远垫底
GROUP_ORDER = ("overdue", "today", "week", "later", "someday", "done")

_PRIORITY_RANK = {"high": 0, "normal": 1, "low": 2}
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ID_RE = re.compile(r"^[0-9a-f]{12}$")


# ─── 时间 ───────────────────────────────────────

def now_iso():
    return datetime.datetime.now().isoformat(timespec="seconds")


def today_str(today=None):
    """今天的 YYYY-MM-DD；测试可以传死日期。"""
    return (today or datetime.date.today()).isoformat()


def week_end_str(today):
    """本周最后一天（周一为一周之始，即周日）。"""
    return (today + datetime.timedelta(days=6 - today.weekday())).isoformat()


def _parse_date(text):
    """严格解析 YYYY-MM-DD，非法一律返回 None（当没设日期）。"""
    if not isinstance(text, str) or not _DATE_RE.match(text):
        return None
    try:
        return datetime.date(int(text[0:4]), int(text[5:7]), int(text[8:10]))
    except ValueError:
        return None


def _clean_due(text):
    """空串 = 未安排；非法日期同样收敛成空串。"""
    if text in ("", None):
        return ""
    parsed = _parse_date(text)
    return parsed.isoformat() if parsed else ""


def _clean_iso(text):
    """时间戳解析不出来就现在，避免排序时 None 参与比较。"""
    if isinstance(text, str) and text:
        try:
            datetime.datetime.fromisoformat(text)
            return text
        except ValueError:
            pass
    return now_iso()


def _clean_text(value, limit):
    if not isinstance(value, str):
        return ""
    # 保留换行（备注是多行的），只做长度与首尾空白处理
    return value.strip()[:limit]


# ─── 构造 ───────────────────────────────────────

def new_id():
    return secrets.token_hex(6)


def new_task(state, title, note="", priority=DEFAULT_PRIORITY, due=""):
    """新建一条，插到最前（未完成内部仍按优先级/日期排序，靠前只影响同日同优先级）。"""
    title = _clean_text(title, MAX_TITLE) or "未命名事项"
    stamp = now_iso()
    task = {
        "id": new_id(),
        "title": title,
        "note": _clean_text(note, MAX_NOTE),
        "priority": priority if priority in PRIORITIES else DEFAULT_PRIORITY,
        "due": _clean_due(due),
        "done": False,
        "created_at": stamp,
        "updated_at": stamp,
        "done_at": "",
    }
    state["tasks"].insert(0, task)
    return state, task


def normalize(raw):
    """把可能被手改坏、旧版本写坏的数据收成可用状态。"""
    tasks = []
    seen = set()
    items = raw.get("tasks") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        items = []
    for item in items:
        if not isinstance(item, dict):
            continue
        task_id = item.get("id")
        if not isinstance(task_id, str) or not _ID_RE.match(task_id) or task_id in seen:
            continue
        seen.add(task_id)
        done = item.get("done") is True
        priority = item.get("priority")
        tasks.append({
            "id": task_id,
            "title": _clean_text(item.get("title"), MAX_TITLE) or "未命名事项",
            "note": _clean_text(item.get("note"), MAX_NOTE),
            "priority": priority if priority in PRIORITIES else DEFAULT_PRIORITY,
            "due": _clean_due(item.get("due")),
            "done": done,
            "created_at": _clean_iso(item.get("created_at")),
            "updated_at": _clean_iso(item.get("updated_at")),
            # 已完成但没记时间的老数据补一个，否则列表没法按完成时间排
            "done_at": _clean_iso(item.get("done_at")) if done else "",
        })
    return {"version": 1, "tasks": tasks}


# ─── 修改 ───────────────────────────────────────

def find(state, task_id):
    for task in state["tasks"]:
        if task["id"] == task_id:
            return task
    return None


def patch_task(state, task_id, patch):
    """改若干字段；不存在的 id 返回 None，由调用方转成错误。"""
    task = find(state, task_id)
    if task is None or not isinstance(patch, dict):
        return None
    if "title" in patch:
        task["title"] = _clean_text(patch.get("title"), MAX_TITLE) or "未命名事项"
    if "note" in patch:
        task["note"] = _clean_text(patch.get("note"), MAX_NOTE)
    if "priority" in patch and patch.get("priority") in PRIORITIES:
        task["priority"] = patch["priority"]
    if "due" in patch:
        task["due"] = _clean_due(patch.get("due"))
    if "done" in patch:
        _apply_done(task, patch.get("done") is True)
    task["updated_at"] = now_iso()
    return task


def set_done(state, task_id, done):
    task = find(state, task_id)
    if task is None:
        return None
    _apply_done(task, bool(done))
    task["updated_at"] = now_iso()
    return task


def _apply_done(task, done):
    if task["done"] == done:
        return
    task["done"] = done
    task["done_at"] = now_iso() if done else ""


def delete_task(state, task_id):
    before = len(state["tasks"])
    state["tasks"] = [t for t in state["tasks"] if t["id"] != task_id]
    return len(state["tasks"]) != before


def clear_done(state):
    """清掉所有已完成，返回清掉的条数。"""
    before = len(state["tasks"])
    state["tasks"] = [t for t in state["tasks"] if not t["done"]]
    return before - len(state["tasks"])


# ─── 视图 ───────────────────────────────────────

def group_of(task, today, week_end):
    """一条任务落在哪个分组。只依赖 due，不维护额外状态。"""
    if task["done"]:
        return "done"
    due = task["due"]
    if not due:
        return "someday"
    if due < today:
        return "overdue"
    if due == today:
        return "today"
    if due <= week_end:
        return "week"
    return "later"


def _sort_key(task):
    # 优先级 → 有日期的先、早的先 → 建得早的先（同日同优先级保持录入顺序）
    return (
        _PRIORITY_RANK.get(task["priority"], 1),
        task["due"] or "9999-12-31",
        task["created_at"],
    )


def decorate(state, today=None):
    """给前端用的快照：带分组、排序、统计。

    统计按全量算（不受前端筛选影响），这样切 tab 时角标不会跳。
    """
    day = today or datetime.date.today()
    today_iso = day.isoformat()
    week_end = week_end_str(day)

    tasks = []
    groups = {name: 0 for name in GROUP_ORDER}
    for task in state["tasks"]:
        group = group_of(task, today_iso, week_end)
        groups[group] += 1
        tasks.append(dict(task, group=group))

    open_tasks = [t for t in tasks if not t["done"]]
    open_tasks.sort(key=_sort_key)
    done_tasks = [t for t in tasks if t["done"]]
    # 完成时间倒序：刚做完的在最上面
    done_tasks.sort(key=lambda t: (t["done_at"], t["updated_at"]), reverse=True)

    due_today = [t for t in tasks if t["due"] == today_iso]
    stats = {
        "total": len(tasks),
        "open": len(open_tasks),
        "done": len(done_tasks),
        "overdue": groups["overdue"],
        "today_open": groups["today"],
        "today_total": len(due_today),
        "today_done": len([t for t in due_today if t["done"]]),
    }
    return {
        "tasks": open_tasks + done_tasks,
        "groups": groups,
        "stats": stats,
        "today": today_iso,
        "week_end": week_end,
    }
