//! Python 环境探测与插件解释器路径配置。
//!
//! 职责：
//! - 探测系统 PATH 中可用的 python（跳过 WindowsApps 的商店占位 exe）
//! - 读取 pip 源（环境变量 / pip.ini），判断是否配了国内镜像 CDN 加速
//! - 读写 `AppConfig.plugin_python_path`（空 = 用系统 python），供 runtime 与自检共用
//!
//! 不负责下载/安装 Python：只检测与切换已有的解释器。

use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

use serde::Serialize;

use crate::models::AppConfig;
use crate::paths::get_data_dir;
use crate::storage;

/// 设置页展示用的 Python 环境信息。
#[derive(Debug, Clone, Serialize)]
pub struct PyEnvInfo {
    /// 是否找到可执行的 Python 解释器
    pub found: bool,
    /// 版本字符串（如 "Python 3.12.10"），失败为空
    pub version: String,
    /// 解释器绝对路径
    pub exe_path: String,
    /// 是否来自系统 PATH（false = 自定义路径）
    pub in_path: bool,
    /// pip 源地址（空 = 未配置，走官方 PyPI）
    pub pip_index_url: String,
    /// pip 源是否来自国内镜像（CDN 加速）
    pub pip_accelerated: bool,
    /// pip 源配置来源："env" / "pip.ini" / "none"
    pub pip_source: String,
    /// 当前配置的自定义路径（空 = 用系统）
    pub custom_path: String,
    /// 自定义路径文件是否存在
    pub custom_exists: bool,
    /// 实际生效的启动命令（自定义路径或 "python"）
    pub effective_command: String,
    /// 异常提示（自定义路径失效等）
    pub warning: String,
}

/// 国内常见 PyPI 镜像域名，命中即视为「CDN 加速」。
const MIRROR_HOSTS: &[&str] = &[
    "mirrors.aliyun.com",
    "pypi.tuna.tsinghua.edu.cn",
    "mirrors.tuna.tsinghua.edu.cn",
    "mirrors.huaweicloud.com",
    "pypi.huaweicloud.com",
    "mirrors.ustc.edu.cn",
    "pypi.mirrors.ustc.edu.cn",
    "pypi.douban.com",
    "pypi.doubanio.com",
    "mirrors.cloud.tencent.com",
    "mirrors.tencent.com",
    "mirrors.bfsu.edu.cn",
    "mirrors.sjtug.sjtu.edu.cn",
    "pypi.sjtu.edu.cn",
];

/// 读取配置里的自定义解释器路径（空 = 未配置）。
fn read_custom_path() -> String {
    read_config()
        .map(|c| c.plugin_python_path.trim().to_string())
        .unwrap_or_default()
}

fn read_config() -> Result<AppConfig, String> {
    storage::read_json_file(&get_data_dir()?.join("config.json"))
}

/// 解析插件实际使用的启动命令：配置了有效自定义路径就用它，否则回退默认。
///
/// 自定义路径若已失效（文件被删），自动回退系统 python —— 不让插件整体瘫痪。
pub fn resolve_command(default: &str) -> String {
    resolve_from(&read_custom_path(), default)
}

fn resolve_from(custom: &str, default: &str) -> String {
    if !custom.is_empty() && Path::new(custom).is_file() {
        custom.to_string()
    } else {
        default.to_string()
    }
}

/// 探测当前 Python 环境（同步，命令层放 spawn_blocking 调用）。
pub fn detect() -> PyEnvInfo {
    let custom = read_custom_path();
    let custom_exists = !custom.is_empty() && Path::new(&custom).is_file();
    let effective_command = resolve_from(&custom, "python");

    // 自定义路径优先：文件在且能跑 --version 才算有效
    let mut warning = String::new();
    let mut found = false;
    let mut version = String::new();
    let mut exe_path = String::new();
    let mut in_path = false;

    if !custom.is_empty() {
        if !custom_exists {
            warning = format!("自定义 Python 路径不存在：{}（已临时回退系统 python）", custom);
        } else {
            match probe_version(Path::new(&custom)) {
                Some(v) => {
                    found = true;
                    version = v;
                    exe_path = custom.clone();
                }
                None => warning = format!("自定义路径不是可执行的 Python：{}（已临时回退系统 python）", custom),
            }
        }
    }

    // 没配自定义路径、或自定义路径无效 → 探测系统 PATH
    if !found {
        if let Some((exe, ver)) = find_system_python() {
            found = true;
            exe_path = exe;
            version = ver;
            in_path = true;
        } else if warning.is_empty() {
            warning = "系统 PATH 中未找到可用的 python，插件将无法启动".to_string();
        }
    }

    let (pip_index_url, pip_source) = read_pip_index();
    let pip_accelerated = is_mirror(&pip_index_url);

    PyEnvInfo {
        found,
        version,
        exe_path,
        in_path,
        pip_index_url,
        pip_accelerated,
        pip_source,
        custom_path: custom,
        custom_exists,
        effective_command,
        warning,
    }
}

/// 设置自定义解释器路径；传空字符串恢复「使用系统 python」。
/// 返回最新的环境信息；路径无效时拒绝保存。
pub fn set_custom_path(path: &str) -> Result<PyEnvInfo, String> {
    let value = path.trim().to_string();
    if !value.is_empty() {
        let p = Path::new(&value);
        if !p.is_file() {
            return Err(format!("路径不是文件：{}", value));
        }
        if probe_version(p).is_none() {
            return Err(format!("该路径无法执行 `python --version`，不是有效的 Python 解释器：{}", value));
        }
    }

    let data_dir = get_data_dir()?;
    let cfg_path = data_dir.join("config.json");
    let mut cfg: AppConfig = storage::read_json_file(&cfg_path)?;
    cfg.plugin_python_path = value;
    storage::write_json_file(&cfg_path, &cfg)?;

    // 解释器变了：正在运行的插件要重启才能用上新路径；插件不常驻，直接全停
    crate::plugin_v2::runtime::stop_all();

    Ok(detect())
}

/// 执行 `<exe> --version`，成功返回首行版本字符串。
fn probe_version(exe: &Path) -> Option<String> {
    let mut cmd = Command::new(exe);
    cmd.arg("--version")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    hide_console(&mut cmd);
    let out = cmd.output().ok()?;
    if !out.status.success() {
        return None;
    }
    // Windows 上部分 build 把版本写到 stderr，两边都取
    let text = String::from_utf8_lossy(&out.stdout);
    let text = if text.trim().is_empty() {
        String::from_utf8_lossy(&out.stderr)
    } else {
        text
    };
    let line = text.lines().next().unwrap_or("").trim().to_string();
    if line.is_empty() { None } else { Some(line) }
}

/// 在 PATH 中找 python / python3：逐个候选探活，跳过 WindowsApps 商店占位。
fn find_system_python() -> Option<(String, String)> {
    let names = if cfg!(windows) { ["python", "python3"] } else { ["python3", "python"] };
    for name in names {
        for exe in where_exe(name) {
            if let Some(ver) = probe_version(&exe) {
                return Some((exe.to_string_lossy().to_string(), ver));
            }
        }
    }
    None
}

/// 列出 PATH 中名为 `name` 的可执行文件绝对路径（Windows 用 where.exe，其它用 which）。
fn where_exe(name: &str) -> Vec<PathBuf> {
    let (tool, args): (&str, Vec<&str>) = if cfg!(windows) {
        ("where.exe", vec![name])
    } else {
        ("which", vec![name])
    };
    let mut cmd = Command::new(tool);
    cmd.args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    hide_console(&mut cmd);
    let out = match cmd.output() {
        Ok(o) => o,
        Err(_) => return Vec::new(),
    };
    if !out.status.success() {
        return Vec::new();
    }
    String::from_utf8_lossy(&out.stdout)
        .lines()
        .map(|s| PathBuf::from(s.trim()))
        .filter(|p| p.is_file())
        .collect()
}

/// 读取 pip 源：优先环境变量 PIP_INDEX_URL / PIP_EXTRA_INDEX_URL，其次 pip.ini。
fn read_pip_index() -> (String, String) {
    for key in ["PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL"] {
        if let Ok(v) = std::env::var(key) {
            let v = v.trim().to_string();
            if !v.is_empty() {
                return (v, "env".to_string());
            }
        }
    }
    for path in pip_ini_paths() {
        if let Ok(text) = std::fs::read_to_string(&path) {
            if let Some(url) = parse_ini_index_url(&text) {
                return (url, "pip.ini".to_string());
            }
        }
    }
    (String::new(), "none".to_string())
}

/// pip 配置文件常见位置（用户级 / 全局）。
fn pip_ini_paths() -> Vec<PathBuf> {
    let mut paths = Vec::new();
    if let Ok(appdata) = std::env::var("APPDATA") {
        paths.push(Path::new(&appdata).join("pip").join("pip.ini"));
    }
    if let Ok(home) = std::env::var("USERPROFILE") {
        paths.push(Path::new(&home).join("pip").join("pip.ini"));
    }
    paths
}

/// 从 pip.ini 文本里提取 [global] 段的 index-url（简单逐行解析）。
fn parse_ini_index_url(text: &str) -> Option<String> {
    let mut in_global = false;
    for raw in text.lines() {
        let line = raw.trim();
        if line.is_empty() || line.starts_with('#') || line.starts_with(';') {
            continue;
        }
        if line.starts_with('[') {
            in_global = line.eq_ignore_ascii_case("[global]");
            continue;
        }
        if !in_global {
            continue;
        }
        if let Some((key, value)) = line.split_once('=') {
            if key.trim().eq_ignore_ascii_case("index-url") {
                let url = value.trim().to_string();
                if !url.is_empty() {
                    return Some(url);
                }
            }
        }
    }
    None
}

/// URL 是否指向已知的国内镜像域名。
fn is_mirror(url: &str) -> bool {
    let lower = url.to_ascii_lowercase();
    MIRROR_HOSTS.iter().any(|host| lower.contains(host))
}

/// Windows 下隐藏子进程控制台黑框。
fn hide_console(cmd: &mut Command) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    #[cfg(not(windows))]
    let _ = cmd;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resolve_command_uses_custom_when_file_exists() {
        let exe = std::env::current_exe().unwrap();
        let p = exe.to_string_lossy();
        assert_eq!(resolve_from(&p, "python"), p.as_ref());
    }

    #[test]
    fn resolve_command_falls_back_when_custom_missing() {
        assert_eq!(resolve_from("/no/such/python.exe", "python"), "python");
        assert_eq!(resolve_from("", "python"), "python");
    }

    #[test]
    fn mirror_detection() {
        assert!(is_mirror("https://mirrors.aliyun.com/pypi/simple/"));
        assert!(is_mirror("HTTPS://PYPI.TUNA.TSINGHUA.EDU.CN/simple"));
        assert!(!is_mirror("https://pypi.org/simple"));
        assert!(!is_mirror(""));
    }

    #[test]
    fn parse_pip_ini() {
        let text = "[global]\ntimeout = 60\nindex-url = https://mirrors.aliyun.com/pypi/simple/\n\n[install]\ntrusted-host = mirrors.aliyun.com\n";
        assert_eq!(
            parse_ini_index_url(text),
            Some("https://mirrors.aliyun.com/pypi/simple/".to_string())
        );
        assert_eq!(parse_ini_index_url("[global]\nindex-url=\n"), None);
        assert_eq!(parse_ini_index_url("[install]\nindex-url = x\n"), None);
    }
}
