"""Steam 插件入口。

宿主能力（/invoke，由 sdk.serve 暴露）：
  ping                  -> 自检
  scan   {steam_root?}  -> 全部库的已安装游戏清单
  scan_item {item_id}   -> 单个 appid（编辑器「平台游戏」按 ID 查询）
  steam.import {category_id, items}
                        -> 交给宿主 plugin_add_provider_entries 落盘（图标/封面由宿主处理）

判断在插件、执行在宿主：本插件只读 Steam 目录，从不直接改宿主数据。
"""

import sdk
import steamlib

# 宿主导入一条要提图标 + 落封面，单次调用太大会顶到网关超时；
# 分批提交既能显示进度，也能避免一次失败全丢。
IMPORT_BATCH = 20


def _root(params):
    root = (params.get("steam_root") or "").strip() or steamlib.steam_root()
    if not root:
        raise ValueError("未检测到 Steam 客户端（注册表 Software\\Valve\\Steam 无 SteamPath）")
    return root


def handle_ping(params):
    return {"pong": True, "plugin": sdk.PLUGIN_ID}


def handle_scan(params):
    return steamlib.scan(_root(params))


def handle_scan_item(params):
    appid = str(params.get("item_id") or "").strip()
    if not appid:
        raise ValueError("item_id 为空")
    game = steamlib.scan_item(_root(params), appid)
    return {
        "name": game["name"],
        "exe_path": game["exe_path"],
        "launch_url": game["launch_url"],
        "cover": game["cover"],
    }


def handle_import(params):
    """把一个或多个游戏交给宿主导入：插件只提交扫描结果，不构造 Entry。"""
    category_id = (params.get("category_id") or "").strip()
    if not category_id:
        raise ValueError("请先选择目标分类")
    games = params.get("items") or []
    if not isinstance(games, list) or not games:
        raise ValueError("没有勾选任何游戏")

    items = []
    for game in games:
        appid = str(game.get("appid") or "").strip()
        name = (game.get("name") or "").strip()
        if not appid or not name:
            continue
        exe_path = game.get("exe_path") or ""
        candidates = game.get("candidates") or []
        if not exe_path and candidates:
            exe_path = candidates[0].get("exe_path") or ""
        items.append({
            "name": name,
            "item_id": appid,
            "exe_path": exe_path,
            "launch_url": game.get("launch_url") or "steam://rungameid/%s" % appid,
            "cover": game.get("cover") or {},
            "meta": {
                "install_dir": game.get("installdir") or "",
                "appid": appid,
            },
        })
    if not items:
        raise ValueError("没有可导入的游戏（缺少 appid 或名称）")

    total = 0
    success = 0
    failed = 0
    entries = []
    for start in range(0, len(items), IMPORT_BATCH):
        chunk = items[start:start + IMPORT_BATCH]
        try:
            part = sdk.host("plugin_add_provider_entries", {
                "category_id": category_id,
                "items": chunk,
            }, timeout=120)
        except sdk.HostError as exc:
            raise ValueError("第 %d-%d 个导入失败：%s" % (start + 1, start + len(chunk), exc))
        total += part.get("total", len(chunk))
        success += part.get("success", 0)
        failed += part.get("failed", 0)
        entries.extend(part.get("entries") or [])

    return {"total": total, "success": success, "failed": failed, "entries": entries}


if __name__ == "__main__":
    sdk.serve({
        "ping": handle_ping,
        "scan": handle_scan,
        "scan_item": handle_scan_item,
        "steam.import": handle_import,
    })
