//! v2 插件的 Tauri 命令层：只做前端 ↔ 宿主的薄壳，业务在 runtime/api 里。

use serde::Serialize;
use serde_json::Value;
use tauri::{command, AppHandle, Emitter};

use crate::models::AppConfig;
use crate::paths::get_data_dir;
use crate::plugin_v2::registry::{self, PERMISSION_CATALOG};
use crate::plugin_v2::{api_config, discover, gateway, pyenv, quick, runtime, window};

/// 设置页展示用的插件状态。
#[derive(Debug, Clone, Serialize)]
pub struct V2PluginStatus {
    pub id: String,
    pub name: String,
    pub version: String,
    pub description: String,
    pub status: String,
    pub message: String,
    /// manifest 声明的权限
    pub declared: Vec<String>,
    /// 实际已授予（非敏感自动 + 用户勾选的敏感）
    pub granted: Vec<String>,
    pub permissions: Vec<PermissionInfo>,
    pub running: bool,
    pub port: u16,
    pub pid: u32,
    pub has_window: bool,
    pub settings: Vec<Value>,
    pub enabled: bool,
    /// 是否出现在底栏快速启动区（插件自身开关，默认 true）
    pub quick_visible: bool,
    /// manifest 是否声明了快捷按钮（设置区据此决定显不显示开关）
    pub has_quick: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct PermissionInfo {
    pub id: String,
    pub sensitive: bool,
    pub declared: bool,
    pub granted: bool,
}

#[command]
pub fn plugin_v2_list() -> Result<Vec<V2PluginStatus>, String> {
    let disabled = read_config().map(|c| c.disabled_plugins).unwrap_or_default();
    let mut out = Vec::new();
    for p in discover::discover_v2() {
        let granted = runtime::granted_permissions(&p);
        let declared = p.manifest.as_ref().map(|m| m.permissions.clone()).unwrap_or_default();
        let permissions = PERMISSION_CATALOG.iter()
            .map(|(id, sensitive)| PermissionInfo {
                id: id.to_string(),
                sensitive: *sensitive,
                declared: declared.iter().any(|d| d == id),
                granted: granted.iter().any(|g| g == id),
            })
            .collect();
        let (running, port, pid) = match runtime::states().into_iter().find(|s| s.id == p.id) {
            Some(s) => (true, s.port, s.pid),
            None => (false, 0, 0),
        };
        out.push(V2PluginStatus {
            id: p.id.clone(),
            name: p.manifest.as_ref().map(|m| m.name.clone()).unwrap_or_else(|| p.id.clone()),
            version: p.manifest.as_ref().map(|m| m.version.clone()).unwrap_or_default(),
            description: p.manifest.as_ref().map(|m| m.description.clone()).unwrap_or_default(),
            status: if p.error.is_some() { "error".into() } else { "ok".into() },
            message: p.error.clone().unwrap_or_default(),
            granted,
            permissions,
            declared,
            running,
            port,
            pid,
            has_window: p.manifest.as_ref().and_then(|m| m.window.as_ref()).map(|w| w.enabled).unwrap_or(false),
            settings: p.manifest.as_ref().map(|m| {
                m.settings.iter().map(|s| serde_json::to_value(s).unwrap_or(Value::Null)).collect()
            }).unwrap_or_default(),
            enabled: !disabled.iter().any(|d| d == &p.id),
            quick_visible: api_config::quick_visible(&p.id),
            has_quick: p.manifest.as_ref().map(|m| !m.quick_launch.is_empty()).unwrap_or(false),
        });
    }
    Ok(out)
}

/// 平台扫描插件列表：只认声明了 `scan_item` 能力的 v2 插件。
#[command]
pub fn plugin_v2_platforms() -> Vec<crate::plugin_v2::provider::PlatformInfo> {
    crate::plugin_v2::provider::platforms()
}

/// 底栏快速启动区的按钮（所有已启用、且自身开关打开的插件的 quickLaunch 汇总）。
#[command]
pub fn plugin_v2_quick_actions() -> Vec<quick::QuickAction> {
    quick::list()
}

/// 右侧抽屉的数据源：所有已启用插件（含没有快捷按钮的）。
#[command]
pub fn plugin_v2_drawer_items() -> Vec<quick::DrawerItem> {
    quick::drawer_items()
}

/// 设置插件是否出现在底栏快速启动区。写在插件自身私有配置里，
/// 并广播 `plugins:changed` 让底栏与抽屉立即刷新。
#[command]
pub fn plugin_v2_set_quick_visible(
    app: AppHandle, id: String, visible: bool,
) -> Result<(), String> {
    let mut cfg = api_config::get(&id)?;
    if visible {
        // 打开或恢复默认：移除保留键，避免配置里堆一堆 true
        if let Some(obj) = cfg.as_object_mut() {
            obj.remove(api_config::QUICK_VISIBLE_KEY);
        }
    } else {
        if !cfg.is_object() {
            cfg = serde_json::json!({});
        }
        cfg[api_config::QUICK_VISIBLE_KEY] = serde_json::json!(false);
    }
    api_config::set(&id, &cfg)?;
    let _ = app.emit("plugins:changed", serde_json::json!({ "id": id, "quick_visible": visible }));
    Ok(())
}

/// 执行底栏按钮：`window` 开窗，`invoke` 临时拉起插件调一次能力。
#[command]
pub async fn plugin_v2_run_quick_action(
    app: AppHandle,
    plugin_id: String,
    action_id: String,
) -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(move || quick::run(&app, &plugin_id, &action_id))
        .await
        .map_err(|e| format!("任务执行失败: {}", e))?
}

/// 手动拉起插件进程（调试/预热用）。
///
/// 正常路径不靠它：打开插件窗口会自己拉起，关闭窗口即停止，
/// 设置页也不再提供「启动」按钮 —— 插件不常驻。
#[command]
pub async fn plugin_v2_start(id: String) -> Result<runtime::StartInfo, String> {
    tauri::async_runtime::spawn_blocking(move || runtime::start(&id))
        .await
        .map_err(|e| format!("任务执行失败: {}", e))?
}

#[command]
pub fn plugin_v2_stop(id: String) -> Result<(), String> {
    runtime::stop(&id);
    Ok(())
}

#[command]
pub fn plugin_v2_logs(id: String) -> Result<Vec<String>, String> {
    Ok(runtime::logs(&id))
}

/// 宿主 → 插件：调用插件能力。
#[command]
pub async fn plugin_v2_call(id: String, method: String, params: Option<Value>) -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(move || {
        runtime::call(&id, &method, params.unwrap_or(Value::Object(Default::default())))
    })
    .await
    .map_err(|e| format!("任务执行失败: {}", e))?
}

#[command]
pub fn plugin_v2_get_config(id: String) -> Result<Value, String> {
    api_config::get(&id)
}

#[command]
pub fn plugin_v2_set_config(id: String, config: Value) -> Result<(), String> {
    api_config::set(&id, &config)?;
    runtime::notify(&id, "config:changed");
    Ok(())
}

/// 打开插件窗口：插件未运行时先拉起（探活最长 10s，放阻塞线程池避免卡 UI）。
#[command]
pub async fn plugin_v2_open_window(app: AppHandle, id: String) -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(move || window::open(&app, &id))
        .await
        .map_err(|e| format!("任务执行失败: {}", e))?
}

#[command]
pub fn plugin_v2_close_window(app: AppHandle, id: String) -> Result<Value, String> {
    window::close(&app, &id)
}

/// 保存敏感权限授予。整表覆盖该插件的授予记录（前端勾完一次提交）。
#[command]
pub fn plugin_v2_set_grants(id: String, permissions: Vec<String>) -> Result<(), String> {
    let data_dir = get_data_dir()?;
    let path = data_dir.join("config.json");
    let mut cfg: AppConfig = crate::storage::read_json_file(&path)?;
    let filtered: Vec<String> = permissions.into_iter()
        .filter(|p| registry::is_sensitive(p))
        .collect();
    if filtered.is_empty() {
        cfg.plugin_permissions.remove(&id);
    } else {
        cfg.plugin_permissions.insert(id.clone(), filtered);
    }
    crate::storage::write_json_file(&path, &cfg)?;
    // 授权变化需要重建 token 才能生效，重启插件进程最直接
    if runtime::is_running(&id) {
        runtime::stop(&id);
        let _ = runtime::start(&id);
    }
    Ok(())
}

/// 启用/停用插件（沿用 v1 的 disabled_plugins 字段，前端开关直接调）。
/// 停用后广播一次 `plugins:changed`：底栏快捷区要立刻撤掉该插件注册的按钮。
#[command]
pub fn plugin_v2_set_enabled(app: AppHandle, id: String, enabled: bool) -> Result<(), String> {
    let data_dir = get_data_dir()?;
    let path = data_dir.join("config.json");
    let mut cfg: AppConfig = crate::storage::read_json_file(&path)?;
    let mut list = cfg.disabled_plugins.clone();
    if enabled {
        list.retain(|d| d != &id);
    } else if !list.iter().any(|d| d == &id) {
        list.push(id.clone());
    }
    cfg.disabled_plugins = list;
    crate::storage::write_json_file(&path, &cfg)?;
    if !enabled {
        runtime::stop(&id);
    }
    let _ = app.emit("plugins:changed", serde_json::json!({ "id": id, "enabled": enabled }));
    Ok(())
}

/// 自检结果：逐步给出可读结论，便于 dev.bat 与设置页定位问题。
#[derive(Debug, Clone, Serialize)]
pub struct SelfCheckStep {
    pub name: String,
    pub ok: bool,
    pub detail: String,
}

#[command]
pub async fn plugin_v2_selfcheck(id: String) -> Result<Vec<SelfCheckStep>, String> {
    tauri::async_runtime::spawn_blocking(move || run_selfcheck(&id))
        .await
        .map_err(|e| format!("任务执行失败: {}", e))?
}

fn run_selfcheck(id: &str) -> Result<Vec<SelfCheckStep>, String> {
    let mut steps = Vec::new();
    let plugin = match discover::find_v2(id) {
        Some(p) => p,
        None => return Ok(vec![step("发现插件", false, format!("plugins/{} 下没有 manifest.json", id))]),
    };
    steps.push(step("发现插件", true, plugin.dir.to_string_lossy().to_string()));

    match &plugin.error {
        Some(e) => {
            steps.push(step("清单校验", false, e.clone()));
            return Ok(steps);
        }
        None => steps.push(step("清单校验", true, "manifest 可通过".to_string())),
    }

    let manifest = plugin.manifest.clone().ok_or("清单缺失")?;
    let entry = plugin.dir.join(manifest.args.first().cloned().unwrap_or_default());
    steps.push(step(
        "入口文件",
        entry.is_file(),
        if entry.is_file() { entry.to_string_lossy().to_string() } else { format!("不存在: {}", entry.display()) },
    ));

    // 与 runtime 启动走同一套解析：配了自定义 python 就探活那个
    let runtime_ok = probe_runtime(&pyenv::resolve_command(&manifest.command));
    steps.push(step("运行时", runtime_ok.0, runtime_ok.1));
    if !runtime_ok.0 {
        return Ok(steps);
    }

    let already_running = runtime::is_running(id);
    match runtime::start(id) {
        Ok(info) => {
            steps.push(step("进程启动", true, format!("pid={} port={}", info.pid, info.port)));
            match runtime::call(id, "ping", Value::Null) {
                Ok(v) => steps.push(step("能力调用 ping", true, v.to_string())),
                Err(e) => steps.push(step("能力调用 ping", false, e)),
            }
        }
        Err(e) => steps.push(step("进程启动", false, e)),
    }
    // 自检只是验一遍能不能跑：本次才拉起的进程用完归还，别留后台
    if !already_running {
        runtime::stop(id);
    }
    Ok(steps)
}

/// 检测 manifest.command 是否可执行（`--version` 探活）。
fn probe_runtime(command: &str) -> (bool, String) {
    use std::process::{Command, Stdio};
    let mut cmd = Command::new(command);
    cmd.arg("--version").stdout(Stdio::piped()).stderr(Stdio::piped()).stdin(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    match cmd.output() {
        Ok(o) => {
            let text = String::from_utf8_lossy(&o.stdout).lines().next().unwrap_or("").trim().to_string();
            (o.status.success(), if text.is_empty() { command.to_string() } else { text })
        }
        Err(e) => (false, format!("无法执行 {}: {}", command, e)),
    }
}

fn step(name: &str, ok: bool, detail: impl Into<String>) -> SelfCheckStep {
    SelfCheckStep { name: name.to_string(), ok, detail: detail.into() }
}

fn read_config() -> Result<AppConfig, String> {
    crate::storage::read_json_file(&get_data_dir()?.join("config.json"))
}

/// 网关地址（前端调试面板展示）。
#[command]
pub fn plugin_v2_gateway_url() -> String {
    gateway::url()
}

/// 检测本机 Python 环境：系统 PATH、版本、pip 源/CDN 加速、当前自定义路径。
/// 同步探测要在线程池跑，避免 where/pip.ini 读取阻塞 UI。
#[command]
pub async fn plugin_v2_pyenv_info() -> Result<pyenv::PyEnvInfo, String> {
    tauri::async_runtime::spawn_blocking(pyenv::detect)
        .await
        .map_err(|e| format!("检测失败: {}", e))
}

/// 设置插件使用的 Python 路径；空字符串 = 恢复使用系统 python。
/// 会校验路径可执行，成功后停止所有运行中的插件（下次开窗用新解释器）。
#[command]
pub async fn plugin_v2_pyenv_set_path(path: String) -> Result<pyenv::PyEnvInfo, String> {
    tauri::async_runtime::spawn_blocking(move || pyenv::set_custom_path(&path))
        .await
        .map_err(|e| format!("设置失败: {}", e))?
}

/// 权限目录（设置页渲染勾选项用，避免前端硬编码）。
#[command]
pub fn plugin_v2_permission_catalog() -> Vec<PermissionInfo> {
    PERMISSION_CATALOG.iter()
        .map(|(id, sensitive)| PermissionInfo {
            id: id.to_string(),
            sensitive: *sensitive,
            declared: false,
            granted: false,
        })
        .collect()
}
