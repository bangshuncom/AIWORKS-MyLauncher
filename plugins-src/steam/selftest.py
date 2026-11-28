"""Steam 插件自检：在临时目录构造假 Steam 库，验证解析/扫描逻辑。

运行：python selftest.py（不需要真装 Steam，也不碰用户数据）
"""

import os
import shutil
import sys
import tempfile

import steamlib

_passed = 0
_failed = []


def check(name, ok, detail=""):
    global _passed
    if ok:
        _passed += 1
        print("  PASS  %s" % name)
    else:
        _failed.append(name)
        print("  FAIL  %s %s" % (name, detail))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def touch(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"stub")


def vdf_path(path):
    return path.replace("\\", "\\\\")


def build_fake_steam(root, lib2):
    """主库 + 第二库，各放一个游戏；再放一个应被过滤的运行库 appid。"""
    steamapps = os.path.join(root, "steamapps")
    write(os.path.join(steamapps, "libraryfolders.vdf"), """"libraryfolders"
{{
    "0"
    {{
        "path"        "{main}"
    }}
    "1"
    {{
        "path"        "{second}"
    }}
}}
""".format(main=vdf_path(root), second=vdf_path(lib2)))

    write(os.path.join(steamapps, "appmanifest_620.acf"), """"AppState"
{{
    "appid"        "620"
    "name"         "Portal 2"
    "installdir"   "Portal 2"
    "StateFlags"   "4"
}}
""")
    write(os.path.join(steamapps, "appmanifest_228980.acf"), """"AppState"
{{
    "appid"        "228980"
    "name"         "Steamworks Common Redistributables"
    "installdir"   "Steamworks Shared"
}}
""")
    # 干扰项：卸载器 + 深层 crashhandler，都不该成为候选
    touch(os.path.join(steamapps, "common", "Portal 2", "unins000.exe"))
    touch(os.path.join(steamapps, "common", "Portal 2", "bin", "win64", "Portal2.exe"))
    touch(os.path.join(steamapps, "common", "Portal 2", "bin", "crashpad", "crashpad_handler.exe"))
    touch(os.path.join(root, "appcache", "librarycache", "620_header.jpg"))

    lib2_steamapps = os.path.join(lib2, "steamapps")
    write(os.path.join(lib2_steamapps, "appmanifest_570.acf"), """"AppState"
{{
    "appid"        "570"
    "name"         "Dota 2"
    "installdir"   "dota 2 beta"
}}
""")
    touch(os.path.join(lib2_steamapps, "common", "dota 2 beta", "game", "bin", "win64", "dota2.exe"))
    touch(os.path.join(lib2_steamapps, "common", "dota 2 beta", "game", "dota2.exe"))


def test_parse_and_libraries(root, lib2):
    print("[解析]")
    parsed = steamlib.parse_manifest(os.path.join(root, "steamapps", "appmanifest_620.acf"))
    check("acf 解析出 name/installdir", parsed == ("Portal 2", "Portal 2"), str(parsed))

    libs = steamlib.library_dirs(root)
    check("libraryfolders 解析出 2 个库", len(libs) == 2, str(libs))
    check("主库排在第一位", os.path.normcase(libs[0]) == os.path.normcase(os.path.join(root, "steamapps")))
    check("第二库路径正确",
          any(os.path.normcase(p) == os.path.normcase(os.path.join(lib2, "steamapps")) for p in libs))


def test_scan(root):
    print("[扫描]")
    result = steamlib.scan(root)
    games = result["games"]
    names = [g["name"] for g in games]
    check("扫出 2 个游戏", len(games) == 2, str(names))
    check("按名称排序", names == ["Dota 2", "Portal 2"], str(names))
    check("过滤 Steamworks 运行库", all(g["appid"] != "228980" for g in games))
    check("没有警告", result["warnings"] == [], str(result["warnings"]))

    portal = next(g for g in games if g["appid"] == "620")
    check("启动链接是 steam:// 协议", portal["launch_url"] == "steam://rungameid/620")
    check("主程序排在候选第一位",
          portal["candidates"][0]["exe_path"].lower().endswith("portal2.exe"),
          str(portal["candidates"]))
    check("卸载器被过滤",
          all("unins" not in c["exe_path"].lower() for c in portal["candidates"]))
    check("crashpad 被过滤",
          all("crashpad" not in c["exe_path"].lower() for c in portal["candidates"]))
    check("封面本地缓存存在", os.path.isfile(portal["cover"]["local_path"]))
    check("封面附 CDN 兜底地址", portal["cover"]["url"].endswith("/steam/apps/620/header.jpg"))

    dota = next(g for g in games if g["appid"] == "570")
    check("第二库的游戏也能扫到", dota["name"] == "Dota 2")
    check("跨库 exe 路径可用", os.path.isfile(dota["exe_path"]), dota["exe_path"])


def test_scan_item(root):
    print("[按 ID 查询]")
    game = steamlib.scan_item(root, "570")
    check("scan_item 找到 Dota 2", game["name"] == "Dota 2")
    try:
        steamlib.scan_item(root, "999999")
    except ValueError:
        check("不存在的 appid 抛错", True)
    else:
        check("不存在的 appid 抛错", False)


def test_old_library_format():
    print("[旧版 libraryfolders]")
    root = tempfile.mkdtemp(prefix="steamfmt_")
    try:
        lib = os.path.join(root, "oldlib")
        write(os.path.join(root, "steamapps", "libraryfolders.vdf"), """"libraryfolders"
{{
    "TimeNextStatsReport"   "1234567890"
    "ContentStatsID"        "-1234"
    "1"                     "{p}"
}}
""".format(p=vdf_path(lib)))
        libs = steamlib.library_dirs(root)
        check("旧格式库路径可解析", len(libs) == 2, str(libs))
        check("旧格式第二库正确",
              any(os.path.normcase(p) == os.path.normcase(os.path.join(lib, "steamapps")) for p in libs))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_missing_dir():
    print("[异常输入]")
    try:
        steamlib.scan(os.path.join(tempfile.gettempdir(), "no_such_steam_xyz"))
    except ValueError:
        check("非 Steam 目录报错", True)
    else:
        check("非 Steam 目录报错", False)


def main():
    root = tempfile.mkdtemp(prefix="steamroot_")
    lib2 = tempfile.mkdtemp(prefix="steamlib_")
    try:
        build_fake_steam(root, lib2)
        test_parse_and_libraries(root, lib2)
        test_scan(root)
        test_scan_item(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(lib2, ignore_errors=True)

    test_old_library_format()
    test_missing_dir()

    total = _passed + len(_failed)
    print("\n%d/%d 通过" % (_passed, total))
    if _failed:
        print("失败项: %s" % ", ".join(_failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
