//! v2 插件清单：结构定义、加载与校验。
//! 目录名即权威 id，manifest 自称的 id 会被覆盖，防止路径错乱。

use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

pub const API_VERSION: u32 = 2;
pub const ID_MAX_LEN: usize = 32;
/// 单个插件最多注册的快捷按钮数（底栏空间有限，超出截断）。
pub const QUICK_MAX: usize = 8;
const QUICK_LABEL_MAX: usize = 12;
/// Lucide 图标名（如 BrushCleaning）可达 13+ 字符，旧值 8 会把名字截断导致前端显示问号。
const QUICK_ICON_MAX: usize = 32;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PluginManifest {
    pub api_version: u32,
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub version: String,
    #[serde(default)]
    pub description: String,
    #[serde(default = "default_runtime")]
    pub runtime: String,
    #[serde(default = "default_command")]
    pub command: String,
    #[serde(default = "default_args")]
    pub args: Vec<String>,
    #[serde(default = "default_health_path")]
    pub health_path: String,
    /// 声明的插件能力（宿主可调用的 method 列表）。
    #[serde(default)]
    pub provides: Vec<String>,
    #[serde(default)]
    pub permissions: Vec<String>,
    #[serde(default)]
    pub window: Option<WindowSpec>,
    #[serde(default)]
    pub settings: Vec<SettingField>,
    /// 底部快速启动区按钮；不声明就什么都不出现在底栏。
    #[serde(default, rename = "quickLaunch")]
    pub quick_launch: Vec<QuickActionSpec>,
}

/// 一个底栏快捷按钮。
///
/// `action` 决定点下去发生什么：
/// - `window`（默认）打开插件自绘窗口，等价于设置页的「打开窗口」；
/// - `invoke` 临时拉起插件并调用 `method`，用完即停（适合「新建便签」这类一次性动作）。
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct QuickActionSpec {
    /// 插件内唯一的按钮 id（小写字母/数字/短横线）。
    #[serde(default)]
    pub id: String,
    /// 按钮文案，留空则用插件名。
    #[serde(default)]
    pub label: String,
    /// 按钮图标（emoji 或单字符），留空则用插件名首字。
    #[serde(default)]
    pub icon: String,
    #[serde(default = "default_quick_action")]
    pub action: String,
    /// action = "invoke" 时要调用的插件能力名。
    #[serde(default)]
    pub method: String,
    /// action = "invoke" 时透传给插件的参数。
    #[serde(default)]
    pub params: serde_json::Value,
    /// 同一插件内的显示顺序（小的靠前，相同则按声明顺序）。
    #[serde(default)]
    pub order: i32,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct WindowSpec {
    #[serde(default)]
    pub enabled: bool,
    #[serde(default = "default_entry")]
    pub entry: String,
    #[serde(default = "default_width")]
    pub width: u32,
    #[serde(default = "default_height")]
    pub height: u32,
    #[serde(default)]
    pub title: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SettingField {
    pub key: String,
    #[serde(rename = "type", default = "default_field_type")]
    pub field_type: String,
    #[serde(default)]
    pub label: String,
    #[serde(default)]
    pub default: serde_json::Value,
    /// type = "select" 时的候选项（值即显示文本）
    #[serde(default)]
    pub options: Vec<String>,
}

fn default_runtime() -> String { "python".to_string() }
fn default_command() -> String { "python".to_string() }
fn default_args() -> Vec<String> { vec!["main.py".to_string()] }
fn default_health_path() -> String { "/health".to_string() }
fn default_entry() -> String { "index.html".to_string() }
fn default_width() -> u32 { 720 }
fn default_height() -> u32 { 560 }
fn default_field_type() -> String { "text".to_string() }
fn default_quick_action() -> String { "window".to_string() }

/// 一个已发现的 v2 插件：清单 + 目录 + 校验错误。
#[derive(Debug, Clone)]
pub struct LoadedPlugin {
    pub id: String,
    pub dir: PathBuf,
    pub manifest: Option<PluginManifest>,
    pub error: Option<String>,
}

/// 校验 id：`^[a-z][a-z0-9-]{0,31}$`。
pub fn is_valid_id(id: &str) -> bool {
    if id.is_empty() || id.len() > ID_MAX_LEN { return false; }
    let bytes = id.as_bytes();
    if !bytes[0].is_ascii_lowercase() { return false; }
    bytes.iter().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || *b == b'-')
}

/// 快捷按钮 id：`^[a-z0-9][a-z0-9-]{0,31}$`（比插件 id 宽松，允许数字开头）。
pub fn is_valid_quick_id(id: &str) -> bool {
    if id.is_empty() || id.len() > ID_MAX_LEN { return false; }
    id.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-')
}

/// 规范化 quickLaunch：非法项静默丢弃（一个按钮写错不该让整个插件失效）。
/// 同时做三件事：小写化 id、截断过长的文案/图标、丢弃无法执行的项、按 order 稳定排序。
pub fn sanitize_quick(m: &mut PluginManifest) {
    let has_window = m.window.as_ref().map(|w| w.enabled).unwrap_or(false);
    let mut kept: Vec<(i32, usize, QuickActionSpec)> = Vec::new();
    for (idx, mut spec) in m.quick_launch.drain(..).enumerate() {
        spec.id = spec.id.trim().to_ascii_lowercase();
        if !is_valid_quick_id(&spec.id) {
            continue;
        }
        if kept.iter().any(|(_, _, s)| s.id == spec.id) {
            continue; // 同 id 只认第一个
        }
        spec.action = spec.action.trim().to_ascii_lowercase();
        if spec.action.is_empty() {
            spec.action = default_quick_action();
        }
        spec.method = spec.method.trim().to_string();
        match spec.action.as_str() {
            "window" if has_window => {}
            "invoke" if !spec.method.is_empty() => {}
            _ => continue, // 没有窗口却声明 window、或 invoke 缺 method，都是无效按钮
        }
        spec.label = spec.label.trim().chars().take(QUICK_LABEL_MAX).collect();
        if spec.label.is_empty() {
            spec.label = m.name.chars().take(QUICK_LABEL_MAX).collect();
        }
        spec.icon = spec.icon.trim().chars().take(QUICK_ICON_MAX).collect();
        if spec.icon.is_empty() {
            // 缺省用 Lucide 图标名，不能用中文首字（前端按名找不到会显示 ?）
            spec.icon = "Puzzle".to_string();
        }
        kept.push((spec.order, idx, spec));
        if kept.len() >= QUICK_MAX {
            break;
        }
    }
    kept.sort_by_key(|(order, idx, _)| (*order, *idx));
    m.quick_launch = kept.into_iter().map(|(_, _, s)| s).collect();
}

/// 从目录加载清单；目录名覆盖 manifest.id。
pub fn load(dir: &Path, dir_id: &str) -> LoadedPlugin {
    let path = dir.join("manifest.json");
    let mut loaded = LoadedPlugin {
        id: dir_id.to_string(),
        dir: dir.to_path_buf(),
        manifest: None,
        error: None,
    };
    if !is_valid_id(dir_id) {
        loaded.error = Some(format!("插件目录名不合法: {}", dir_id));
        return loaded;
    }
    let text = match fs::read_to_string(&path) {
        Ok(t) => t,
        Err(e) => {
            loaded.error = Some(format!("读取 manifest.json 失败: {}", e));
            return loaded;
        }
    };
    let mut m: PluginManifest = match serde_json::from_str(&text) {
        Ok(m) => m,
        Err(e) => {
            loaded.error = Some(format!("manifest.json 解析失败: {}", e));
            return loaded;
        }
    };
    if m.api_version != API_VERSION {
        loaded.error = Some(format!("api_version 不支持: {}（需要 {}）", m.api_version, API_VERSION));
        return loaded;
    }
    if m.runtime != "python" {
        loaded.error = Some(format!("不支持的 runtime: {}（仅 python）", m.runtime));
        return loaded;
    }
    if m.command.is_empty() || m.command.contains('/') || m.command.contains('\\') {
        loaded.error = Some("command 必须是可执行文件名，可带占位符但不含路径分隔符".to_string());
        return loaded;
    }
    let entry = m.args.first().cloned().unwrap_or_default();
    if entry.is_empty() || entry.contains("..") {
        loaded.error = Some("args[0] 必须是合法入口文件名".to_string());
        return loaded;
    }
    m.id = dir_id.to_string();
    if m.name.is_empty() { m.name = dir_id.to_string(); }
    sanitize_quick(&mut m);
    loaded.manifest = Some(m);
    loaded
}

#[cfg(test)]
mod tests {
    use super::*;

    fn manifest(json: &str) -> PluginManifest {
        serde_json::from_str(json).expect("manifest 可解析")
    }

    #[test]
    fn quick_defaults_to_window_action() {
        let mut m = manifest(r#"{
            "api_version": 2, "name": "便签",
            "window": { "enabled": true },
            "quickLaunch": [{ "id": "new", "label": "新建便签", "icon": "NotebookPen" }]
        }"#);
        sanitize_quick(&mut m);
        assert_eq!(m.quick_launch.len(), 1);
        assert_eq!(m.quick_launch[0].action, "window");
        assert_eq!(m.quick_launch[0].label, "新建便签");
        assert_eq!(m.quick_launch[0].icon, "NotebookPen", "Lucide 长图标名不能被截断");
    }

    #[test]
    fn quick_drops_invalid_entries() {
        let mut m = manifest(r#"{
            "api_version": 2, "name": "便签",
            "window": { "enabled": false },
            "quickLaunch": [
                { "id": "win", "action": "window" },
                { "id": "no-method", "action": "invoke" },
                { "id": "Bad Id", "action": "window" },
                { "id": "dup", "action": "invoke", "method": "a" },
                { "id": "dup", "action": "invoke", "method": "b" },
                { "id": "ok", "action": "invoke", "method": "note.new" }
            ]
        }"#);
        sanitize_quick(&mut m);
        let ids: Vec<&str> = m.quick_launch.iter().map(|s| s.id.as_str()).collect();
        // 没有窗口却声明 window、invoke 缺 method、id 非法、重复 id 全部被丢弃
        assert_eq!(ids, vec!["dup", "ok"]);
        assert_eq!(m.quick_launch[0].method, "a", "同 id 只保留第一个");
    }

    #[test]
    fn quick_fills_icon_and_label_from_plugin_name() {
        let mut m = manifest(r#"{
            "api_version": 2, "name": "清理资源",
            "quickLaunch": [{ "id": "sweep", "action": "invoke", "method": "sweep" }]
        }"#);
        sanitize_quick(&mut m);
        assert_eq!(m.quick_launch[0].label, "清理资源");
        assert_eq!(m.quick_launch[0].icon, "Puzzle", "缺省图标用 Lucide 名，不能用中文首字");
    }

    #[test]
    fn quick_respects_order_and_cap() {
        let mut items: Vec<String> = (0..12)
            .map(|i| format!(r#"{{ "id": "a{i}", "action": "invoke", "method": "m", "order": {} }}"#, if i == 5 { -1 } else { 0 }))
            .collect();
        let raw = format!(r#"{{ "api_version": 2, "name": "P", "quickLaunch": [{}] }}"#, items.join(","));
        let mut m = manifest(&raw);
        sanitize_quick(&mut m);
        assert_eq!(m.quick_launch.len(), QUICK_MAX);
        assert_eq!(m.quick_launch[0].id, "a5", "order 小的排最前");
        items.clear();
    }
}
