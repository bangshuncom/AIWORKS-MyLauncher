"""Steam 库扫描（零第三方依赖，纯标准库）。

职责单一：给一个 Steam 安装目录，产出「已安装游戏清单」。
不碰宿主数据、不写文件、不下载——封面只给出「本地缓存路径 + CDN 地址」，
由宿主导入流水线决定复制还是下载。

模块划分：
  - 注册表定位        steam_root()
  - VDF / acf 解析    library_dirs() / parse_manifest()
  - 目录扫描          find_game_exes() / scan() / scan_item()
  - 封面来源          cover_for()
"""

import os
import re

try:  # 非 Windows 环境（单测/开发机）不因缺 winreg 直接崩
    import winreg
except ImportError:  # pragma: no cover
    winreg = None

# Steam 客户端自身的工具类 appid：不是游戏，导进启动器只会碍眼
SKIP_APPIDS = {
    "228980",   # Steamworks Common Redistributables
    "1070560",  # Steam Linux Runtime 1.0 (scout)
    "1391110",  # Steam Linux Runtime 2.0 (soldier)
    "1628350",  # Steam Linux Runtime 3.0 (sniper)
    "2180100",  # Proton Experimental
    "1493710",  # Proton Experimental (旧)
    "961940",   # Proton 5.13
}

# exe 名字过滤：安装器/更新器/崩溃上报/运行库，不是游戏主程序
_BAD_EXE_PREFIX = ("unins", "win", "vc_redist", "vcredist", "dxsetup", "dxwebsetup",
                   "update", "updater",
                   "crashreport", "crashpad", "unitycrashhandler", "eac_", "easyanticheat")
_BAD_REL_PARTS = ("redist", "vcredist", "directx", "_commonredist", "dotnet", "installers")

_QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')


# ─── 注册表定位 ───

def steam_root():
    """读 HKCU/HKLM 的 Software\\Valve\\Steam\\SteamPath，找不到返回空串。"""
    if winreg is None:
        return ""
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r"Software\Valve\Steam") as key:
                path, _ = winreg.QueryValueEx(key, "SteamPath")
        except OSError:
            continue
        path = (path or "").strip()
        if path:
            # 注册表里常是正斜杠（C:/Program Files (x86)/Steam）
            return os.path.normpath(path)
    return ""


# ─── VDF / acf 解析（行级 key-value，不引入完整 VDF 解析器） ───

def _unescape(text):
    return text.replace("\\\\", "\\")


def _pairs(text):
    """逐行提取 "key" "value" 对；Steam 的 vdf/acf 就这种形态，足够用。"""
    for line in text.splitlines():
        tokens = _QUOTED.findall(line)
        if len(tokens) >= 2:
            yield _unescape(tokens[0]), _unescape(tokens[1])


def _read_text(path):
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as fh:
                return fh.read()
        except UnicodeDecodeError:
            continue
        except OSError:
            return ""
    return ""


def _looks_like_path(value):
    return ":" in value or value.startswith("\\\\")


def library_dirs(root):
    """所有库的 steamapps 目录（含主库，去重保序）。

    兼容两种 libraryfolders 格式：
      新: "0" { "path" "D:\\SteamLibrary" ... }
      旧: "1"   "D:\\SteamLibrary"
    """
    root = os.path.normpath(root)
    main = os.path.join(root, "steamapps")
    dirs = [main]
    seen = {os.path.normcase(main)}

    text = _read_text(os.path.join(main, "libraryfolders.vdf"))
    if not text:
        return dirs

    for key, value in _pairs(text):
        lower = key.lower()
        candidate = ""
        if lower == "path":
            candidate = value
        elif key.isdigit() and _looks_like_path(value):
            candidate = value  # 旧格式：键是序号，值是库根目录
        if not candidate:
            continue
        lib = os.path.normcase(os.path.join(os.path.normpath(candidate), "steamapps"))
        if lib in seen:
            continue
        seen.add(lib)
        dirs.append(os.path.join(os.path.normpath(candidate), "steamapps"))
    return dirs


def parse_manifest(path):
    """读 appmanifest_<appid>.acf，返回 (name, installdir)；缺字段返回 None。"""
    name = ""
    installdir = ""
    for key, value in _pairs(_read_text(path)):
        if key == "name":
            name = value
        elif key == "installdir":
            installdir = value
    if not name or not installdir:
        return None
    return name, installdir


# ─── exe 启发 ───

def _rank(path, install_dir, installdir):
    stem = os.path.splitext(os.path.basename(path))[0].lower()
    norm = re.sub(r"[^a-z0-9]", "", stem)
    target = re.sub(r"[^a-z0-9]", "", installdir.lower())
    # 0 = 名字和安装目录对得上，最可能是主程序
    matched = 0 if target and (norm == target or norm.startswith(target) or target.startswith(norm)) else 1
    rel = os.path.relpath(path, install_dir)
    return (matched, rel.count(os.sep), len(rel), norm)


def find_game_exes(install_dir, installdir="", max_depth=4):
    """递归找候选 exe（深度 ≤ 4，跳过安装器/运行库），按「最像主程序」排序。"""
    if not os.path.isdir(install_dir):
        return []
    base_depth = install_dir.rstrip("\\/").count(os.sep)
    found = []
    for current, dirs, files in os.walk(install_dir):
        if current.rstrip("\\/").count(os.sep) - base_depth >= max_depth:
            dirs[:] = []
        dirs[:] = [d for d in dirs if d.lower() not in _BAD_REL_PARTS]
        for fname in files:
            if not fname.lower().endswith(".exe"):
                continue
            lower = fname.lower()
            if lower.startswith(_BAD_EXE_PREFIX):
                continue
            full = os.path.join(current, fname)
            rel = os.path.relpath(full, install_dir).lower()
            if any(part in rel for part in _BAD_REL_PARTS):
                continue
            found.append(full)
    found.sort(key=lambda p: _rank(p, install_dir, installdir))
    return found


def candidates_of(exes):
    out = []
    for path in exes:
        out.append({
            "exe_path": path,
            "label": os.path.splitext(os.path.basename(path))[0],
        })
    return out


# ─── 封面来源 ───

def cover_for(root, appid):
    """本地缓存优先，缺失时宿主会按 url 下载。只给来源，不复制不下载。"""
    cache = os.path.join(root, "appcache", "librarycache")
    options = [
        os.path.join(cache, "%s_header.jpg" % appid),
        os.path.join(cache, appid, "header.jpg"),
    ]
    local = next((p for p in options if os.path.isfile(p)), options[0])
    return {
        "local_path": local,
        "url": "https://cdn.cloudflare.steamstatic.com/steam/apps/%s/header.jpg" % appid,
    }


# ─── 扫描 ───

def _build_game(root, appid, name, installdir, lib):
    install_dir = os.path.join(lib, "common", installdir)
    exes = find_game_exes(install_dir, installdir)
    candidates = candidates_of(exes)
    return {
        "appid": appid,
        "name": name,
        "install_dir": install_dir,
        "installdir": installdir,
        "exe_path": candidates[0]["exe_path"] if candidates else "",
        "candidates": candidates,
        "launch_url": "steam://rungameid/%s" % appid,
        "cover": cover_for(root, appid),
        # 供窗口展示：没有 exe 时提示「仅能通过 steam:// 启动」
        "has_exe": bool(candidates),
    }


def scan(root):
    """扫描全部库：返回 {steam_root, libraries, games, warnings}。"""
    root = os.path.normpath(root)
    steamapps = os.path.join(root, "steamapps")
    if not os.path.isdir(steamapps):
        raise ValueError("不是 Steam 目录（缺少 steamapps）: %s" % root)

    libraries = library_dirs(root)
    games = []
    warnings = []
    seen = set()

    for lib in libraries:
        try:
            names = os.listdir(lib)
        except OSError as exc:
            warnings.append("库目录无法访问: %s (%s)" % (lib, exc))
            continue
        for fname in sorted(names):
            if not fname.startswith("appmanifest_") or not fname.endswith(".acf"):
                continue
            appid = fname[len("appmanifest_"):-len(".acf")]
            if not appid or appid in SKIP_APPIDS or appid in seen:
                continue
            parsed = parse_manifest(os.path.join(lib, fname))
            if not parsed:
                warnings.append("清单缺少 name/installdir: %s" % fname)
                continue
            name, installdir = parsed
            seen.add(appid)
            games.append(_build_game(root, appid, name, installdir, lib))

    games.sort(key=lambda g: g["name"].casefold())
    return {
        "steam_root": root,
        "libraries": libraries,
        "games": games,
        "warnings": warnings,
    }


def scan_item(root, appid):
    """按 appid 在全部库里查单个游戏；不存在抛 ValueError。"""
    root = os.path.normpath(root)
    filename = "appmanifest_%s.acf" % appid
    for lib in library_dirs(root):
        manifest = os.path.join(lib, filename)
        if not os.path.isfile(manifest):
            continue
        parsed = parse_manifest(manifest)
        if not parsed:
            continue
        name, installdir = parsed
        return _build_game(root, appid, name, installdir, lib)
    raise ValueError("appid %s 不存在或未安装" % appid)
