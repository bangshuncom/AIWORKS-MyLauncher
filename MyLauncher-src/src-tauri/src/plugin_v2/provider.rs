//! 平台类插件能力：平台下拉、按 ID 查询单个条目、封面落盘。
//!
//! 这些能力属于「宿主对外提供的数据服务」，既服务于插件窗口（导入平台游戏），
//! 也服务于主窗口的条目编辑器，因此放在 v2 模块里由宿主统一实现，
//! 插件只负责给出扫描结果（名称 / 主程序 / 启动链接 / 封面来源）。

use std::fs;
use std::path::Path;
use std::time::Duration;

use serde::Serialize;
use tauri::command;

use crate::models::{AppConfig, CoverSource};
use crate::paths::{
    ensure_dir, get_assets_dir, get_data_dir, get_exe_directory, normalize_path, rel_to_exe_dir,
};
use crate::plugin_v2::{discover, runtime};

const MAX_ITEM_ID_LEN: usize = 256;

/// 设置页 / 条目编辑器下拉用的平台信息。
#[derive(Debug, Clone, Serialize)]
pub struct PlatformInfo {
    pub id: String,
    pub name: String,
    /// 平台客户端是否安装：v2 插件自带探测，客户端缺失时扫描会给出明确报错，
    /// 这里不置灰（否则用户看不到失败原因）。
    pub installed: bool,
    pub enabled: bool,
}

/// 所有声明了 `scan_item` 能力的 v2 插件。
pub fn platforms() -> Vec<PlatformInfo> {
    let disabled = disabled_ids();
    let mut out: Vec<PlatformInfo> = discover::discover_v2()
        .into_iter()
        .filter_map(|p| {
            let m = p.manifest.as_ref()?;
            if !m.provides.iter().any(|c| c == "scan_item") {
                return None;
            }
            Some(PlatformInfo {
                id: p.id.clone(),
                name: if m.name.is_empty() { p.id.clone() } else { m.name.clone() },
                installed: true,
                enabled: !disabled.iter().any(|d| d == &p.id),
            })
        })
        .collect();
    out.sort_by(|a, b| a.id.cmp(&b.id));
    out
}

/// 按 ID 查询单个平台条目的结果（条目编辑器「平台游戏」用）。
#[derive(Debug, Clone, Serialize)]
pub struct ProviderItemResult {
    pub name: String,
    /// 主程序 exe 绝对路径（可能为空，仅靠 launch_url 启动）
    pub exe_path: String,
    /// 启动链接（如 steam://rungameid/730）
    pub launch_url: String,
    /// 封面相对路径（已复制/下载到 assets/covers/<provider_id>/，空表示未获取到）
    pub cover_path: String,
    /// 图标相对路径（从游戏 exe 提取，可能为空）
    pub icon_path: String,
}

/// 按平台 ID 查询单个条目。
/// 查询成功即完成封面落盘与图标提取（单条流程量小，即时处理体验更好）。
///
/// async + spawn_blocking：内部包含插件调用与封面下载（网络 2 秒超时），
/// 同步命令跑在主线程会把 UI 卡住数秒。
#[command]
pub async fn scan_provider_item(provider_id: String, item_id: String) -> Result<ProviderItemResult, String> {
    tauri::async_runtime::spawn_blocking(move || scan_item_blocking(&provider_id, &item_id))
        .await
        .map_err(|e| format!("任务执行失败: {}", e))?
}

fn scan_item_blocking(provider_id: &str, item_id: &str) -> Result<ProviderItemResult, String> {
    let provider_id = provider_id.trim().to_string();
    let item_id = item_id.trim().to_string();
    if !is_valid_plugin_id(&provider_id) {
        return Err(format!("非法的平台标识: {}", provider_id));
    }
    if !is_valid_item_id(&item_id) {
        return Err("条目 ID 为空或含非法字符".to_string());
    }

    let plugin = discover::find_v2(&provider_id)
        .ok_or_else(|| format!("未安装平台扫描插件: {}", provider_id))?;
    let manifest = plugin.manifest.as_ref()
        .ok_or_else(|| plugin.error.clone().unwrap_or_else(|| "插件清单无效".to_string()))?;
    if !manifest.provides.iter().any(|c| c == "scan_item") {
        return Err(format!("插件 {} 不支持按 ID 查询", manifest.name));
    }
    if disabled_ids().iter().any(|d| d == &provider_id) {
        return Err(format!("平台扫描插件已停用: {}", provider_id));
    }

    // 插件不常驻：编辑器查一条就临时拉起，查完立刻停，不留后台进程。
    // 插件窗口开着时 ensure_started 返回 false，此处的 stop 也会被跳过。
    let temporary = runtime::ensure_started(&provider_id)?;
    let fetched = runtime::call(
        &provider_id,
        "scan_item",
        serde_json::json!({ "item_id": item_id }),
    );
    // 先放掉插件进程，再做封面/图标收尾（下载可能慢，没必要占着它）
    runtime::stop_if_temporary(&provider_id, temporary);
    let data = fetched?;

    let name = data.get("name").and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
    if name.is_empty() {
        return Err(format!("平台未返回条目（ID {} 不存在或未安装）", item_id));
    }
    let exe_path = data.get("exe_path").and_then(|v| v.as_str()).unwrap_or("").to_string();
    let launch_url = data.get("launch_url").and_then(|v| v.as_str()).unwrap_or("").to_string();
    let cover = data.get("cover").map(|c| CoverSource {
        local_path: c.get("local_path").and_then(|v| v.as_str()).unwrap_or("").to_string(),
        url: c.get("url").and_then(|v| v.as_str()).unwrap_or("").to_string(),
    }).filter(|c| !c.local_path.is_empty() || !c.url.is_empty());

    Ok(finish_provider_item(name, exe_path, launch_url, cover, &provider_id, &item_id))
}

/// 收尾：路径规范化 + 封面落盘 + 图标提取。
fn finish_provider_item(
    name: String,
    exe_path: String,
    launch_url: String,
    cover: Option<CoverSource>,
    provider_id: &str,
    item_id: &str,
) -> ProviderItemResult {
    let exe_path = if exe_path.is_empty() {
        String::new()
    } else {
        normalize_path(Path::new(&exe_path)).to_string_lossy().to_string()
    };

    // 封面：本地存在则复制，缺失走下载（2 秒超时，失败静默）
    let cover_path = match &cover {
        Some(c) => obtain_provider_cover(c, provider_id, item_id),
        None => String::new(),
    };
    // 图标：从主程序 exe 提取（失败静默，条目用默认图标）
    let icon_path = if exe_path.is_empty() {
        String::new()
    } else {
        crate::icons::extract_icon_to_png(&exe_path).unwrap_or_default()
    };

    ProviderItemResult { name, exe_path, launch_url, cover_path, icon_path }
}

/// 打开插件目录（资源管理器）
#[command]
pub fn open_plugins_dir() -> Result<(), String> {
    let plugins_root = get_exe_directory()?.join("plugins");
    let _ = ensure_dir(&plugins_root);
    crate::launch::shell_execute_open("explorer.exe", Some(&format!("\"{}\"", plugins_root.display())), false, 1)
        .map(|_| ())
}

// ─── 封面落盘 ───

/// 把插件给的封面来源落到 assets/covers/<provider_id>/<item_id>.<ext>：
/// 本地文件优先复制；缺失时下载 cover.url（2 秒超时，JPEG/PNG 校验，失败静默返回空）。
pub fn obtain_provider_cover(cover: &CoverSource, provider_id: &str, item_id: &str) -> String {
    // 目录名由插件 id 决定，id 已在发现阶段校验过，这里再防一次
    if !is_valid_plugin_id(provider_id) || item_id.is_empty() { return String::new(); }
    // item_id 只用作文件名，过滤路径分隔符与控制字符
    let safe_item: String = item_id.chars()
        .filter(|c| c.is_ascii_alphanumeric() || *c == '-' || *c == '_' || *c == '.')
        .collect();
    if safe_item.is_empty() { return String::new(); }

    let ext = cover.local_path.rsplit('.').next()
        .filter(|e| !e.is_empty() && e.len() <= 5 && !e.contains('\\') && !e.contains('/'))
        .unwrap_or("jpg");
    let file_name = format!("{}.{}", safe_item, ext);

    let assets_dir = match get_assets_dir() {
        Ok(d) => d,
        Err(_) => return String::new(),
    };
    let target_dir = assets_dir.join("covers").join(provider_id);
    if ensure_dir(&target_dir).is_err() {
        return String::new();
    }
    let target = target_dir.join(&file_name);

    // 目标已存在直接复用（同一游戏多 exe 并发导入时避免并发写同一文件失败）
    if target.is_file() {
        return rel_to_exe_dir(&target);
    }

    // 1. 本地文件复制
    if !cover.local_path.is_empty() {
        let src = Path::new(&cover.local_path);
        if src.is_file() && fs::copy(src, &target).is_ok() {
            return rel_to_exe_dir(&target);
        }
    }

    // 2. 下载（与 favicon 相同的 2 秒超时客户端）
    if !cover.url.is_empty() {
        if let Some(bytes) = download_image(&cover.url) {
            if fs::write(&target, &bytes).is_ok() {
                return rel_to_exe_dir(&target);
            }
        }
    }
    String::new()
}

/// 下载图片（2 秒超时），校验 JPEG/PNG 魔数，失败返回 None
fn download_image(url: &str) -> Option<Vec<u8>> {
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(2))
        .build()
        .ok()?;
    let bytes = client.get(url).send().and_then(|r| r.bytes()).ok()?;
    let v = bytes.to_vec();
    let is_jpeg = v.starts_with(&[0xFF, 0xD8, 0xFF]);
    let is_png = v.starts_with(&[0x89, 0x50, 0x4E, 0x47]);
    if v.is_empty() || (!is_jpeg && !is_png) { return None; }
    Some(v)
}

// ─── 校验 ───

/// 插件 id：小写字母开头，只允许小写字母数字连字符，1-32 位。
/// 校验通过才允许拼目录路径（防路径穿越）。
fn is_valid_plugin_id(id: &str) -> bool {
    let b = id.as_bytes();
    if b.is_empty() || b.len() > 32 { return false; }
    if !b[0].is_ascii_lowercase() { return false; }
    b[1..].iter().all(|&c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == b'-')
}

/// 平台条目 ID：非空、长度合理、不含控制字符（作为进程参数数组传递，无注入风险）。
fn is_valid_item_id(id: &str) -> bool {
    !id.is_empty() && id.chars().count() <= MAX_ITEM_ID_LEN && id.chars().all(|c| !c.is_control())
}

/// 停用的插件 id 列表（读取失败一律视为全部启用）。
fn disabled_ids() -> Vec<String> {
    get_data_dir()
        .ok()
        .and_then(|d| crate::storage::read_json_file::<AppConfig>(&d.join("config.json")).ok())
        .map(|c| c.disabled_plugins)
        .unwrap_or_default()
}
