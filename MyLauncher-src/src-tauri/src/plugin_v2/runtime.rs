//! v2 插件进程托管：spawn / 健康探活 / 日志环形缓冲 / 停止。
//! 进程句柄与端口保存在内存表，宿主退出时统一回收。

use std::collections::{HashMap, VecDeque};
use std::io::{BufRead, BufReader};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};

use serde::Serialize;

use crate::paths::{get_data_dir, get_exe_directory};
use crate::plugin_v2::discover;
use crate::plugin_v2::manifest::LoadedPlugin;
use crate::plugin_v2::registry;

/// 健康探活：总时长 10s，250ms 一次。
const HEALTH_TIMEOUT: Duration = Duration::from_secs(10);
const HEALTH_INTERVAL: Duration = Duration::from_millis(250);
/// 单插件日志保留行数（只需要看最近失败原因）。
const LOG_CAP: usize = 300;

/// 一个正在运行的插件进程。
struct Running {
    port: u16,
    child: Child,
    logs: Arc<Mutex<VecDeque<String>>>,
    started: Instant,
}

static RUNNING: OnceLock<Mutex<HashMap<String, Running>>> = OnceLock::new();

fn table() -> &'static Mutex<HashMap<String, Running>> {
    RUNNING.get_or_init(|| Mutex::new(HashMap::new()))
}

/// 启动结果（返回给前端的摘要）。
#[derive(Debug, Clone, Serialize)]
pub struct StartInfo {
    pub id: String,
    pub port: u16,
    pub pid: u32,
}

/// 运行状态（设置页展示）。
#[derive(Debug, Clone, Serialize)]
pub struct RunState {
    pub id: String,
    pub port: u16,
    pub pid: u32,
    pub uptime_secs: u64,
}

pub fn is_running(id: &str) -> bool {
    table().lock().map(|t| t.contains_key(id)).unwrap_or(false)
}

pub fn states() -> Vec<RunState> {
    let Ok(t) = table().lock() else { return Vec::new() };
    t.iter()
        .map(|(id, r)| RunState {
            id: id.clone(),
            port: r.port,
            pid: r.child.id(),
            uptime_secs: r.started.elapsed().as_secs(),
        })
        .collect()
}

/// 读取插件最近若干行日志。
pub fn logs(id: &str) -> Vec<String> {
    let Ok(t) = table().lock() else { return Vec::new() };
    t.get(id)
        .map(|r| r.logs.lock().map(|l| l.iter().cloned().collect()).unwrap_or_default())
        .unwrap_or_default()
}

/// 该插件应获得的权限 = manifest 中的非敏感项（自动授予）+ 用户在设置页勾选的敏感项。
pub fn granted_permissions(plugin: &LoadedPlugin) -> Vec<String> {
    let manifest = match &plugin.manifest {
        Some(m) => m,
        None => return Vec::new(),
    };
    let user_granted = load_user_grants(&plugin.id);
    let mut out: Vec<String> = Vec::new();
    for p in &manifest.permissions {
        if !registry::known(p) {
            continue; // 未知权限名直接忽略，不报错（前向兼容）
        }
        let sensitive = registry::is_sensitive(p);
        if !sensitive || user_granted.iter().any(|g| g == p) {
            out.push(p.clone());
        }
    }
    out
}

/// 用户显式授予的敏感权限（存 AppConfig.plugin_permissions）。
fn load_user_grants(id: &str) -> Vec<String> {
    let Ok(data_dir) = get_data_dir() else { return Vec::new() };
    let Ok(cfg) = crate::storage::read_json_file::<crate::models::AppConfig>(&data_dir.join("config.json")) else {
        return Vec::new();
    };
    cfg.plugin_permissions.get(id).cloned().unwrap_or_default()
}

/// 启动插件进程：分配端口 → 签发 token → spawn → 探活 → 入表。
/// 失败时清理已注册 token 与子进程，不留残渣。
pub fn start(id: &str) -> Result<StartInfo, String> {
    let plugin = discover::find_v2(id).ok_or_else(|| format!("未找到插件: {}", id))?;
    if let Some(err) = plugin.error.clone() {
        return Err(format!("插件清单无效: {}", err));
    }
    let manifest = plugin.manifest.clone().ok_or("插件清单缺失")?;

    // 已在运行则先停掉，保证端口/token 都是新的
    stop(id);

    let port = pick_port()?;
    let token = registry::registry()
        .lock()
        .map_err(|_| "插件注册表锁定失败".to_string())?
        .register(id, granted_permissions(&plugin));

    let child = match spawn_process(&plugin, port, &token) {
        Ok(c) => c,
        Err(e) => {
            if let Ok(mut r) = registry::registry().lock() { r.unregister(id); }
            return Err(e);
        }
    };

    let stdout_logs = Arc::new(Mutex::new(VecDeque::<String>::new()));
    let mut child = child;
    if let Some(stderr) = child.stderr.take() {
        let sink = Arc::clone(&stdout_logs);
        std::thread::spawn(move || {
            for line in BufReader::new(stderr).lines().map_while(Result::ok) {
                push_log(&sink, &line);
            }
        });
    }
    if let Some(stdout) = child.stdout.take() {
        let sink = Arc::clone(&stdout_logs);
        std::thread::spawn(move || {
            for line in BufReader::new(stdout).lines().map_while(Result::ok) {
                push_log(&sink, &line);
            }
        });
    }

    if !wait_health(port, &manifest.health_path) {
        let tail = stdout_logs.lock().map(|l| l.iter().cloned().collect::<Vec<_>>()).unwrap_or_default();
        let _ = child.kill();
        let _ = child.wait();
        if let Ok(mut r) = registry::registry().lock() { r.unregister(id); }
        let detail = tail.iter().rev().take(3).cloned().collect::<Vec<_>>().join(" | ");
        return Err(if detail.is_empty() {
            format!("插件 {} 启动超时（{}s 内 /health 未就绪）", id, HEALTH_TIMEOUT.as_secs())
        } else {
            format!("插件 {} 启动失败: {}", id, detail)
        });
    }

    let pid = child.id();
    table()
        .lock()
        .map_err(|_| "插件进程表锁定失败".to_string())?
        .insert(id.to_string(), Running { port, child, logs: stdout_logs, started: Instant::now() });
    Ok(StartInfo { id: id.to_string(), port, pid })
}

/// 停止插件：kill 进程 + 注销 token。未运行时静默成功。
pub fn stop(id: &str) {
    let removed = table().lock().ok().and_then(|mut t| t.remove(id));
    if let Some(mut r) = removed {
        let _ = r.child.kill();
        let _ = r.child.wait();
    }
    if let Ok(mut reg) = registry::registry().lock() {
        reg.unregister(id);
    }
}

/// 宿主退出 / 批量停用时的统一回收。
pub fn stop_all() {
    let ids: Vec<String> = table().lock().map(|t| t.keys().cloned().collect()).unwrap_or_default();
    for id in ids {
        stop(&id);
    }
}

/// 确保插件在运行：已在运行返回 `false`，本次拉起返回 `true`。
///
/// 插件不常驻（只在需要时活一小会儿），「一次性」调用方应当
/// `let temp = ensure_started(id)?; ...; stop_if_temporary(id, temp);`，
/// 这样窗口正开着（插件被窗口占着）时不会被误停。
pub fn ensure_started(id: &str) -> Result<bool, String> {
    if is_running(id) {
        return Ok(false);
    }
    start(id)?;
    Ok(true)
}

/// 只停「本次临时拉起」的插件，窗口占用的插件保持运行。
pub fn stop_if_temporary(id: &str, temporary: bool) {
    if temporary {
        stop(id);
    }
}

/// 分配一个空闲回环端口（先绑 0 再释放，交给插件监听）。
fn pick_port() -> Result<u16, String> {
    let listener = std::net::TcpListener::bind("127.0.0.1:0")
        .map_err(|e| format!("分配插件端口失败: {}", e))?;
    let port = listener.local_addr().map_err(|e| format!("读取端口失败: {}", e))?.port();
    drop(listener);
    Ok(port)
}

/// 按 manifest 的 command/args 启动进程，注入网关地址与 token。
fn spawn_process(plugin: &LoadedPlugin, port: u16, token: &str) -> Result<Child, String> {
    let exe_dir = get_exe_directory()?;
    let data_dir = get_data_dir()?;
    let plugin_dir = plugin.dir.to_string_lossy().to_string();
    let manifest = plugin.manifest.as_ref().ok_or("清单缺失")?;

    let exe_path = exe_dir.to_string_lossy().to_string();
    let data_path = data_dir.to_string_lossy().to_string();
    let replace = |s: &str| -> String {
        s.replace("{{pluginDir}}", &plugin_dir)
            .replace("{{dataDir}}", &data_path)
            .replace("{{appRoot}}", &exe_path)
            .replace("{{pluginId}}", &plugin.id)
            .replace("{{port}}", &port.to_string())
    };

    // 解释器路径以设置页配置为准：配了自定义 python 就用它，否则用 manifest.command
    let program = replace(&crate::plugin_v2::pyenv::resolve_command(&manifest.command));
    let mut cmd = Command::new(&program);
    for arg in &manifest.args {
        cmd.arg(replace(arg));
    }
    cmd.current_dir(&plugin.dir)
        .env("MYLAUNCHER_GATEWAY_URL", crate::plugin_v2::gateway::url())
        .env("MYLAUNCHER_PLUGIN_TOKEN", token)
        .env("MYLAUNCHER_PLUGIN_ID", &plugin.id)
        .env("MYLAUNCHER_PLUGIN_DIR", &plugin_dir)
        .env("MYLAUNCHER_DATA_DIR", &data_path)
        .env("MYLAUNCHER_PLUGIN_PORT", port.to_string())
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());

    // Python 子进程默认会弹控制台黑框，插件是后台服务，不需要窗口
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }

    cmd.spawn().map(|child| {
        // 纳入宿主作业对象：宿主被强杀/崩溃时由系统回收（失败静默降级）
        crate::plugin_v2::job::adopt(&child);
        child
    }).map_err(|e| {
        format!("启动插件进程失败（{}）: {}。请确认已安装 Python 或修改 manifest.command", program, e)
    })
}

/// 轮询插件 /health 直到就绪或超时。
fn wait_health(port: u16, health_path: &str) -> bool {
    let url = format!("http://127.0.0.1:{}{}", port, health_path);
    let client = match reqwest::blocking::Client::builder()
        .timeout(Duration::from_millis(600))
        .build()
    {
        Ok(c) => c,
        Err(_) => return false,
    };
    let deadline = Instant::now() + HEALTH_TIMEOUT;
    while Instant::now() < deadline {
        if let Ok(resp) = client.get(&url).send() {
            if resp.status().is_success() {
                return true;
            }
        }
        std::thread::sleep(HEALTH_INTERVAL);
    }
    false
}

fn push_log(sink: &Arc<Mutex<VecDeque<String>>>, line: &str) {
    if let Ok(mut buf) = sink.lock() {
        if buf.len() >= LOG_CAP {
            buf.pop_front();
        }
        buf.push_back(line.to_string());
    }
}

/// 插件端口（宿主 → 插件方向调用时使用）。
pub fn port_of(id: &str) -> Option<u16> {
    table().lock().ok().and_then(|t| t.get(id).map(|r| r.port))
}

/// 宿主 → 插件：调用插件声明的能力（`POST /invoke`）。
pub fn call(id: &str, method: &str, params: serde_json::Value) -> Result<serde_json::Value, String> {
    let port = port_of(id).ok_or_else(|| format!("插件 {} 未运行", id))?;
    let token = token_of(id).ok_or_else(|| format!("插件 {} 无有效 token", id))?;
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(30))
        .build()
        .map_err(|e| format!("创建请求失败: {}", e))?;
    let payload = serde_json::json!({ "id": 1, "method": method, "params": params });
    let resp = client
        .post(format!("http://127.0.0.1:{}/invoke", port))
        .header("X-Plugin-Token", token)
        .json(&payload)
        .send()
        .map_err(|e| format!("调用插件失败: {}", e))?;
    let value: serde_json::Value = resp.json().map_err(|e| format!("插件响应不是 JSON: {}", e))?;
    if value.get("ok").and_then(|b| b.as_bool()).unwrap_or(false) {
        Ok(value.get("data").cloned().unwrap_or(serde_json::Value::Null))
    } else {
        Err(value.get("error").and_then(|e| e.as_str()).unwrap_or("插件调用失败").to_string())
    }
}

/// 宿主 → 插件：事件通知（尽力而为，插件未实现 /event 时静默忽略）。
pub fn notify(id: &str, event: &str) {
    let Some(port) = port_of(id) else { return };
    let Some(token) = token_of(id) else { return };
    let event = event.to_string();
    std::thread::spawn(move || {
        let Ok(client) = reqwest::blocking::Client::builder()
            .timeout(Duration::from_secs(2))
            .build() else { return };
        let _ = client
            .post(format!("http://127.0.0.1:{}/event", port))
            .header("X-Plugin-Token", token)
            .json(&serde_json::json!({ "event": event }))
            .send();
    });
}

/// 插件 token（插件窗口注入用）。
pub fn token_of(id: &str) -> Option<String> {
    registry::registry().lock().ok().and_then(|r| r.token_of(id).map(|s| s.to_string()))
}
