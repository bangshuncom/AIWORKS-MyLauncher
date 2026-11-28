//! 底栏快速启动区：插件在 `manifest.quickLaunch` 里声明的按钮。
//!
//! 这里只做三件事：把各插件的声明汇总成一份扁平列表、按 id 找到按钮、
//! 执行按钮（开窗或临时调用一次插件能力）。插件不声明就什么都不出现，
//! 宿主不替插件「猜」入口，也不允许插件直接操作底栏 UI。

use serde::Serialize;
use serde_json::{json, Value};
use tauri::{AppHandle, Emitter, Manager};

use crate::paths::get_data_dir;
use crate::plugin_v2::{api_config, discover, runtime, window};

/// 前端渲染用的按钮（含所属插件信息，便于显示来源与去重）。
#[derive(Debug, Clone, Serialize)]
pub struct QuickAction {
    pub plugin_id: String,
    pub plugin_name: String,
    pub id: String,
    pub label: String,
    pub icon: String,
    /// `window` | `invoke`（invoke 时前端不需要知道 method）
    pub action: String,
}

/// 汇总所有已启用插件的快捷按钮。
///
/// 顺序：插件 id 字典序 → 插件内 order → 声明顺序（manifest 加载时已排好）。
/// 停用的插件不出现：用户关掉插件后底栏不该还留着按不动的按钮。
pub fn list() -> Vec<QuickAction> {
    let disabled = read_disabled();
    let mut out: Vec<QuickAction> = Vec::new();
    for plugin in discover::discover_v2() {
        if plugin.error.is_some() || disabled.iter().any(|d| d == &plugin.id) {
            continue;
        }
        // 插件自身设置里的开关：关掉后底栏不显示它的按钮（抽屉仍可见）
        if !api_config::quick_visible(&plugin.id) {
            continue;
        }
        let Some(manifest) = plugin.manifest.as_ref() else { continue };
        for spec in &manifest.quick_launch {
            out.push(QuickAction {
                plugin_id: plugin.id.clone(),
                plugin_name: manifest.name.clone(),
                id: spec.id.clone(),
                label: spec.label.clone(),
                icon: spec.icon.clone(),
                action: spec.action.clone(),
            });
        }
    }
    out
}

/// 右侧抽屉里的一个插件条目：列出所有已启用插件，含没有快捷按钮的。
#[derive(Debug, Clone, Serialize)]
pub struct DrawerItem {
    pub plugin_id: String,
    pub name: String,
    /// 展示图标：优先取第一个快捷按钮的 icon，没有就给个通用图标
    pub icon: String,
    pub has_window: bool,
    /// 首个快捷按钮 id；空 = 插件没声明快捷按钮
    pub action_id: String,
    /// 首个快捷按钮的文字，抽屉里作副标题
    pub action_label: String,
    /// 是否出现在底栏（插件自身开关），用于抽屉里标灰
    pub in_bar: bool,
}

/// 抽屉数据源：所有已启用且清单有效的插件。顺序按插件 id 字典序。
pub fn drawer_items() -> Vec<DrawerItem> {
    let disabled = read_disabled();
    let mut out: Vec<DrawerItem> = Vec::new();
    for plugin in discover::discover_v2() {
        if plugin.error.is_some() || disabled.iter().any(|d| d == &plugin.id) {
            continue;
        }
        let Some(manifest) = plugin.manifest.as_ref() else { continue };
        let first = manifest.quick_launch.first();
        out.push(DrawerItem {
            plugin_id: plugin.id.clone(),
            name: manifest.name.clone(),
            icon: first.map(|s| s.icon.clone()).filter(|s| !s.is_empty())
                .unwrap_or_else(|| crate::icon_names::DEFAULT_PLUGIN_ICON.to_string()),
            has_window: manifest.window.as_ref().map(|w| w.enabled).unwrap_or(false),
            action_id: first.map(|s| s.id.clone()).unwrap_or_default(),
            action_label: first.map(|s| s.label.clone()).unwrap_or_default(),
            in_bar: api_config::quick_visible(&plugin.id),
        });
    }
    out
}

/// 执行一个按钮。
///
/// - `window` 直接开插件窗口（窗口关闭时插件随之停止，见 `window.rs`）；
/// - `invoke` 临时拉起插件调一次 `method`，无论成败都归还进程，
///   避免「点一下底栏就留一个常驻 Python」。
pub fn run(app: &AppHandle, plugin_id: &str, action_id: &str) -> Result<Value, String> {
    let plugin = discover::find_v2(plugin_id).ok_or_else(|| format!("插件不存在: {}", plugin_id))?;
    if plugin.error.is_some() {
        return Err(format!("插件 {} 清单无效", plugin_id));
    }
    let manifest = plugin.manifest.as_ref().ok_or("插件清单缺失")?;
    let spec = manifest.quick_launch.iter().find(|s| s.id == action_id)
        .ok_or_else(|| format!("插件 {} 没有注册按钮 {}", plugin_id, action_id))?;

    match spec.action.as_str() {
        "window" => window::open(app, plugin_id),
        "invoke" => {
            let temporary = runtime::ensure_started(plugin_id)?;
            let result = runtime::call(plugin_id, &spec.method, spec.params.clone());
            // 插件可能在这次调用里顺手把窗口开了（便签「速记」：新建一条再弹窗）。
            // 窗口只能用插件进程发的 token 访问网关，此时收进程等于把刚开的窗口变成死页面，
            // 所以有窗口就留着，交给关窗时的 Destroyed 回调回收。
            let has_window = app.get_webview_window(&window::window_label(plugin_id)).is_some();
            runtime::stop_if_temporary(plugin_id, temporary && !has_window);
            // 一次性动作可能写了条目（新建便签之类），主窗需要刷新；
            // 插件自己也会发事件，这里是兜底，重复刷新由前端 150ms 合并。
            let _ = app.emit("entries:changed", json!({ "source": "quick-action" }));
            result
        }
        other => Err(format!("不支持的快捷动作: {}", other)),
    }
}

fn read_disabled() -> Vec<String> {
    get_data_dir()
        .ok()
        .and_then(|d| crate::storage::read_json_file::<crate::models::AppConfig>(&d.join("config.json")).ok())
        .map(|c| c.disabled_plugins)
        .unwrap_or_default()
}
