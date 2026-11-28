//! 插件发现：扫描 `plugins/*/manifest.json`，按目录名做权威 id。

use std::fs;
use std::path::PathBuf;

use crate::paths::get_exe_directory;
use crate::plugin_v2::manifest::{self, LoadedPlugin};

/// 插件根目录（exe 同级 plugins/），不存在时按需创建。
pub fn plugins_root() -> Result<PathBuf, String> {
    let root = get_exe_directory()?.join("plugins");
    if !root.exists() {
        fs::create_dir_all(&root).map_err(|e| format!("无法创建 plugins 目录: {}", e))?;
    }
    Ok(root)
}

/// 扫描并返回所有 v2 插件（含校验失败项，调用方按 `error` 展示）。
pub fn discover_v2() -> Vec<LoadedPlugin> {
    let Ok(root) = plugins_root() else { return Vec::new() };
    let Ok(entries) = fs::read_dir(&root) else { return Vec::new() };

    let mut out = Vec::new();
    for item in entries.flatten() {
        let dir = item.path();
        if !dir.is_dir() { continue; }
        // 有 manifest.json 才算插件（缺清单的目录直接跳过）
        if !dir.join("manifest.json").is_file() { continue; }
        let dir_id = dir.file_name().and_then(|s| s.to_str()).unwrap_or("").to_string();
        if dir_id.starts_with('_') || dir_id.starts_with('.') { continue; }
        out.push(manifest::load(&dir, &dir_id));
    }
    out.sort_by(|a, b| a.id.cmp(&b.id));
    out
}

/// 按 id 找单个已加载插件。
pub fn find_v2(id: &str) -> Option<LoadedPlugin> {
    discover_v2().into_iter().find(|p| p.id == id)
}
