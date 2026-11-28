//! 受控 API 分发：先查权限，再路由到具体实现。
//! 这里就是"插件能做什么"的唯一真相，加新能力必须同时在此登记权限。

use serde_json::{json, Value};
use tauri::{AppHandle, Emitter};

use crate::plugin_v2::registry::PluginEntry;
use crate::plugin_v2::{api_assets, api_config, api_data, api_fs, window};

/// method → 需要的权限。未登记 = 不存在（不暴露）。
pub fn permission_for(method: &str) -> Option<&'static str> {
    match method {
        "get_now" | "list_plugins" | "list_languages" | "read_language" => Some("api:basic"),
        "check_paths" | "resolve_path" | "get_file_info" | "list_categories" => Some("api:read"),
        "plugin_get_config" | "plugin_set_config" => Some("config:self"),
        "plugin_open_window" | "plugin_close_window" => Some("api:window"),
        "scan_directory" => Some("api:scan"),
        "plugin_add_entries" => Some("api:entries"),
        // 分类是「导入条目」的一部分：复用 api:entries，插件不必为建分类再申请一次授权
        "plugin_add_categories" => Some("api:entries"),
        // 平台条目导入同为「写条目」，只是多了一步宿主侧图标/封面处理
        "plugin_add_provider_entries" => Some("api:entries"),
        "plugin_launch_entry" => Some("api:launch"),
        "plugin_scan_garbage" | "plugin_clean_garbage" => Some("api:cleanup"),
        _ => None,
    }
}

/// 全量方法清单（自检与文档用）。
pub fn method_names() -> Vec<&'static str> {
    [
        "get_now", "list_plugins", "list_languages", "read_language",
        "check_paths", "resolve_path", "get_file_info", "list_categories",
        "plugin_get_config", "plugin_set_config",
        "plugin_open_window", "plugin_close_window",
        "scan_directory", "plugin_add_entries", "plugin_add_categories", "plugin_add_provider_entries",
        "plugin_launch_entry",
        "plugin_scan_garbage", "plugin_clean_garbage",
    ].to_vec()
}

pub fn dispatch(app: &AppHandle, entry: &PluginEntry, method: &str, params: Value) -> Result<Value, String> {
    let perm = permission_for(method)
        .ok_or_else(|| format!("unknown method: {}", method))?;
    if !entry.has(perm) {
        return Err(format!("permission denied: {} 需要权限 {}", method, perm));
    }

    match method {
        "get_now" => Ok(json!(crate::paths::get_now_iso())),
        "list_plugins" => api_data::list_plugins(),
        "list_languages" => api_data::list_languages(),
        "read_language" => api_data::read_language(&params),
        "check_paths" => api_fs::check_paths(&params),
        "resolve_path" => api_fs::resolve_path(&params),
        "get_file_info" => api_fs::get_file_info(&params),
        "list_categories" => api_data::list_categories(),
        "scan_directory" => api_fs::scan_directory(&params),
        "plugin_get_config" => api_config::get(&entry.id),
        "plugin_set_config" => {
            let cfg = params.get("config").cloned().unwrap_or(Value::Null);
            api_config::set(&entry.id, &cfg)?;
            crate::plugin_v2::runtime::notify(&entry.id, "config:changed");
            Ok(json!({ "saved": true }))
        }
        "plugin_open_window" => window::open(app, &entry.id),
        "plugin_close_window" => window::close(app, &entry.id),
        "plugin_add_entries" => {
            let result = api_data::add_entries(&params)?;
            // 宿主数据被插件改了，通知前端重新载入（插件窗口与主窗口是两个页面）
            let _ = app.emit("entries:changed", json!({ "source": entry.id }));
            Ok(result)
        }
        "plugin_add_categories" => {
            let result = api_data::add_categories(&params)?;
            // 分类也走同一条刷新通道：主窗口重载时会一并拉取 categories
            let _ = app.emit("entries:changed", json!({ "source": entry.id, "kind": "categories" }));
            Ok(result)
        }
        "plugin_add_provider_entries" => {
            let result = api_data::add_provider_entries(app, &entry.id, &params)?;
            let _ = app.emit("entries:changed", json!({ "source": entry.id, "kind": "provider" }));
            Ok(result)
        }
        "plugin_launch_entry" => api_data::launch_entry(&params),
        "plugin_scan_garbage" => api_assets::scan_garbage(),
        "plugin_clean_garbage" => {
            let result = api_assets::clean_garbage(&params)?;
            // 资源文件变了，主窗口的图片缓存/路径状态需要重新评估
            let _ = app.emit("assets:changed", json!({ "source": entry.id }));
            Ok(result)
        }
        _ => Err(format!("unknown method: {}", method)),
    }
}
