//! 插件自绘窗口：页面由本地网关的 `/plugin/<id>/...` 提供（不再依赖自定义协议，
//! WebView2 对 `http://<scheme>.localhost` 的拦截并不可靠）。
//! 窗口不加载任何 Tauri 能力（capability 只授给 main），插件只能走 HTTP 网关。

use std::path::Path;

use serde_json::{json, Value};
use tauri::{AppHandle, Emitter, Manager, WebviewUrl, WebviewWindowBuilder};

use crate::paths::{get_data_dir, normalize_path};
use crate::plugin_v2::{discover, gateway, runtime};

pub fn window_label(id: &str) -> String {
    format!("plugin-{}", id)
}

/// 解析共用库（`_` 开头的非插件目录）里的资源路径，结果必须落在该目录内。
///
/// 独立成纯函数便于测试：它负责拒绝路径穿越，是安全边界，不能只靠"编译通过"。
fn resolve_shared(root: &Path, id: &str, rel: &str) -> Result<std::path::PathBuf, String> {
    if rel.contains("..") {
        return Err("路径非法".to_string());
    }
    let ok = id.bytes().all(|b| {
        b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-' || b == b'_'
    });
    if !ok {
        return Err("非法资源目录".to_string());
    }
    let dir = normalize_path(&root.join(id));
    let file = normalize_path(&dir.join(rel));
    if !file.starts_with(&dir) {
        return Err("越界访问".to_string());
    }
    Ok(file)
}

/// 供网关提供插件静态文件：`<id>/<相对路径>` → (MIME, 字节)。拒绝越界。
///
/// `_` 开头的目录（如 `_shared`）是插件共用资源、不属于任何插件，直接映射到
/// plugins 根下的同名目录。插件页面写 `../_shared/x.js` 时，浏览器会先把它
/// 规范化成 `/plugin/_shared/x.js`，因此服务端收到的 id 就是共用库目录名。
pub fn read_static(id: &str, rel: &str) -> Result<(&'static str, Vec<u8>), String> {
    let file = if id.starts_with('_') {
        resolve_shared(&discover::plugins_root()?, id, rel)?
    } else {
        if rel.contains("..") {
            return Err("路径非法".to_string());
        }
        if !crate::plugin_v2::manifest::is_valid_id(id) {
            return Err("非法插件 id".to_string());
        }
        let plugin = discover::find_v2(id).ok_or("插件不存在")?;
        let file = normalize_path(&plugin.dir.join(rel));
        if !file.starts_with(&plugin.dir) {
            return Err("越界访问".to_string());
        }
        file
    };
    let bytes = std::fs::read(&file).map_err(|e| format!("读取失败: {}", e))?;
    Ok((mime_of(rel), bytes))
}

fn mime_of(name: &str) -> &'static str {
    let ext = Path::new(name).extension().and_then(|s| s.to_str()).unwrap_or("").to_ascii_lowercase();
    match ext.as_str() {
        "html" | "htm" => "text/html; charset=utf-8",
        "js" | "mjs" => "text/javascript; charset=utf-8",
        "css" => "text/css; charset=utf-8",
        "json" => "application/json; charset=utf-8",
        "svg" => "image/svg+xml",
        "png" => "image/png",
        "jpg" | "jpeg" => "image/jpeg",
        "webp" => "image/webp",
        "woff2" => "font/woff2",
        _ => "application/octet-stream",
    }
}

/// 打开（或聚焦）插件窗口。插件必须在 manifest.window.enabled 声明。
/// 插件没在运行时先拉起来——窗口依赖 token，没进程就没有 token。
pub fn open(app: &AppHandle, id: &str) -> Result<Value, String> {
    let plugin = discover::find_v2(id).ok_or_else(|| format!("插件不存在: {}", id))?;
    let manifest = plugin.manifest.as_ref().ok_or("插件清单无效")?;
    let spec = manifest.window.as_ref().filter(|w| w.enabled)
        .ok_or_else(|| format!("插件 {} 未声明窗口（manifest.window.enabled = false）", id))?;

    let label = window_label(id);
    if let Some(win) = app.get_webview_window(&label) {
        if runtime::is_running(id) {
            let _ = win.show();
            let _ = win.set_focus();
            return Ok(json!({ "label": label, "reused": true }));
        }
        // 插件进程已不在（崩溃，或上次关窗后按新策略已停止）：
        // 旧窗口里的 token 早已失效，重载救不回来，直接销毁重建
        let _ = win.destroy();
    }

    if !runtime::is_running(id) {
        runtime::start(id)?;
    }

    let token = runtime::token_of(id).ok_or_else(|| format!("插件 {} 未启动，无法注入 token", id))?;
    let port = runtime::port_of(id).unwrap_or(0);
    let base = gateway::url();
    if base.is_empty() {
        return Err("插件网关未启动，无法创建窗口".to_string());
    }
    let entry = {
        let e = spec.entry.trim_start_matches('/');
        if e.is_empty() { "index.html" } else { e }
    };
    // 页面与网关同源，页面里的 fetch('/rpc') 不需要跨域
    let url_str = format!("{}/plugin/{}/{}", base, id, entry);
    let url = url::Url::parse(&url_str).map_err(|e| format!("窗口地址非法: {}", e))?;

    let title = if spec.title.is_empty() { manifest.name.clone() } else { spec.title.clone() };
    let init = init_script(&token, id, port);

    let builder = WebviewWindowBuilder::new(app, &label, WebviewUrl::External(url))
        .title(title)
        .inner_size(spec.width as f64, spec.height as f64)
        .min_inner_size(360.0, 260.0)
        .initialization_script(&init);
    let win = builder.build().map_err(|e| format!("创建插件窗口失败: {}", e))?;

    // 窗口是插件唯一的界面：窗口关掉就停止插件，回到「用时才起」的状态，
    // 不留后台常驻进程（token 同时注销）。
    //
    // 兜底：插件写数据时已发过 entries:changed，但那条链路依赖事件按时到达；
    // 加这道保险后，即使插件漏发/发早了，关窗也一定能看到导入结果。
    let close_handle = app.clone();
    let plugin_id = id.to_string();
    win.on_window_event(move |event| {
        if matches!(event, tauri::WindowEvent::Destroyed) {
            runtime::stop(&plugin_id);
            let _ = close_handle.emit("entries:changed", json!({ "source": "window-closed" }));
        }
    });

    Ok(json!({ "label": label, "reused": false }))
}

pub fn close(app: &AppHandle, id: &str) -> Result<Value, String> {
    let label = window_label(id);
    if let Some(win) = app.get_webview_window(&label) {
        let _ = win.close();
        return Ok(json!({ "closed": true }));
    }
    Ok(json!({ "closed": false }))
}

/// 注入脚本：token、网关地址、插件自身端口、当前主题。
fn init_script(token: &str, id: &str, port: u16) -> String {
    let theme = current_theme();
    format!(
        "window.__PLUGIN_ID__={};window.__PLUGIN_TOKEN__={};window.__PLUGIN_GATEWAY__={};window.__PLUGIN_PORT__={};window.__PLUGIN_THEME__={};",
        json!(id), json!(token), json!(gateway::url()), port, theme
    )
}

fn current_theme() -> Value {
    let cfg = get_data_dir()
        .ok()
        .and_then(|d| crate::storage::read_json_file::<crate::models::AppConfig>(&d.join("config.json")).ok());
    match cfg {
        Some(c) => json!({ "theme": c.theme, "skin": c.ui_skin, "accent": c.accent_color }),
        None => json!({ "theme": "system", "skin": "soft", "accent": "blue" }),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn root() -> std::path::PathBuf {
        std::path::PathBuf::from("C:\\apps\\plugins")
    }

    #[test]
    fn shared_dir_maps_under_plugins_root() {
        let f = resolve_shared(&root(), "_shared", "lucide-icons.js").unwrap();
        assert_eq!(f, root().join("_shared").join("lucide-icons.js"));
    }

    #[test]
    fn shared_dir_rejects_traversal() {
        // 插件的 `../_shared/x` 已被浏览器规范化，这里只接受目录内的相对路径
        assert!(resolve_shared(&root(), "_shared", "../secret.txt").is_err());
        assert!(resolve_shared(&root(), "_shared", "a/../../b").is_err());
        assert!(resolve_shared(&root(), "_shared", "..\\..\\b").is_err());
    }

    #[test]
    fn shared_dir_rejects_illegal_dir_name() {
        assert!(resolve_shared(&root(), "_..", "x.js").is_err());
        assert!(resolve_shared(&root(), "_.", "x.js").is_err());
        assert!(resolve_shared(&root(), "_share d", "x.js").is_err());
        // 合法的带下划线/连字符名字应当通过
        assert!(resolve_shared(&root(), "_shared-lib", "x.js").is_ok());
    }
}
