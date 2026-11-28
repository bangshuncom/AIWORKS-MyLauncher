//! v2 插件运行时注册表：token→插件映射、敏感权限授予、进程句柄。
//! 全部内存态，不落盘；权限授予记录落 AppConfig.plugin_permissions。

use std::collections::HashMap;
use std::sync::Mutex;

/// 权限目录：(id, 是否敏感)。敏感权限须设置页勾选。
pub const PERMISSION_CATALOG: &[(&str, bool)] = &[
    ("api:basic", false),
    ("api:read", false),
    ("config:self", false),
    ("api:window", false),
    ("api:scan", true),
    ("api:entries", true),
    ("api:launch", true),
    ("api:cleanup", true),
];

pub fn is_sensitive(id: &str) -> bool {
    PERMISSION_CATALOG.iter().find(|(p, _)| *p == id).map(|(_, s)| *s).unwrap_or(false)
}

pub fn known(id: &str) -> bool {
    PERMISSION_CATALOG.iter().any(|(p, _)| *p == id)
}

/// 单个插件的运行时条目。
#[derive(Debug, Clone)]
pub struct PluginEntry {
    pub id: String,
    pub token: String,
    pub granted: Vec<String>,
}

impl PluginEntry {
    pub fn has(&self, permission: &str) -> bool {
        self.granted.iter().any(|p| p == permission)
    }
}

/// 全局注册表：token → 插件条目。
pub struct Registry {
    by_token: HashMap<String, PluginEntry>,
    by_id: HashMap<String, String>,
}

impl Registry {
    pub fn new() -> Self {
        Registry { by_token: HashMap::new(), by_id: HashMap::new() }
    }

    /// 注册插件并生成新 token（每次启动更换）。
    pub fn register(&mut self, id: &str, granted: Vec<String>) -> String {
        if let Some(old_token) = self.by_id.remove(id) {
            self.by_token.remove(&old_token);
        }
        let token = new_token();
        self.by_id.insert(id.to_string(), token.clone());
        self.by_token.insert(token.clone(), PluginEntry {
            id: id.to_string(),
            token: token.clone(),
            granted,
        });
        token
    }

    pub fn unregister(&mut self, id: &str) {
        if let Some(token) = self.by_id.remove(id) {
            self.by_token.remove(&token);
        }
    }

    pub fn get_by_token(&self, token: &str) -> Option<&PluginEntry> {
        self.by_token.get(token)
    }

    pub fn token_of(&self, id: &str) -> Option<&str> {
        self.by_id.get(id).map(|t| t.as_str())
    }
}

/// 全局单例（OnceLock + Mutex，进程内共享）。
static REGISTRY: std::sync::OnceLock<Mutex<Registry>> = std::sync::OnceLock::new();

pub fn registry() -> &'static Mutex<Registry> {
    REGISTRY.get_or_init(|| Mutex::new(Registry::new()))
}

/// 生成 32 字节的随机 token（hex）。
fn new_token() -> String {
    use std::time::{SystemTime, UNIX_EPOCH};
    let nanos = SystemTime::now().duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos()).unwrap_or(0);
    let pid = std::process::id() as u128;
    let seed = nanos ^ (pid << 64);
    let mut state = seed ^ 0x9E3779B97F4A7C15;
    let mut out = String::with_capacity(32);
    for _ in 0..16 {
        state = state.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        out.push_str(&format!("{:02x}", (state >> 33) as u8));
    }
    out
}
