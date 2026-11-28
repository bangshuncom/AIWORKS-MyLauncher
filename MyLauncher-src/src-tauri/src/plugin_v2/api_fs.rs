//! 文件类受控原语：只读元数据与目录遍历，不做写入、不做删除。
//! 所有路径先词法规范化，再按调用方给的语义返回。

use std::fs;
use std::path::{Path, PathBuf};

use serde_json::{json, Value};

use crate::paths::normalize_path;

/// 单次目录遍历返回上限，防插件一口气拖死宿主。
const MAX_SCAN_ITEMS: usize = 5000;
const MAX_SCAN_DEPTH: usize = 8;

pub fn check_paths(params: &Value) -> Result<Value, String> {
    let list = params.get("paths").and_then(|v| v.as_array())
        .ok_or("check_paths 需要 paths 数组")?;
    if list.len() > 200 {
        return Err("check_paths 单次最多 200 条".to_string());
    }
    let out: Vec<bool> = list.iter()
        .map(|v| v.as_str().map(|s| Path::new(s).exists()).unwrap_or(false))
        .collect();
    Ok(json!(out))
}

pub fn resolve_path(params: &Value) -> Result<Value, String> {
    let raw = params.get("path").and_then(|v| v.as_str()).ok_or("resolve_path 需要 path")?;
    let path = normalize_path(Path::new(raw));
    Ok(json!({
        "path": path.to_string_lossy(),
        "exists": path.exists(),
    }))
}

pub fn get_file_info(params: &Value) -> Result<Value, String> {
    let raw = params.get("path").and_then(|v| v.as_str()).ok_or("get_file_info 需要 path")?;
    let path = normalize_path(Path::new(raw));
    let meta = fs::metadata(&path).ok();
    let modified = meta.as_ref()
        .and_then(|m| m.modified().ok())
        .map(|t| {
            let dt: chrono::DateTime<chrono::Local> = t.into();
            dt.format("%Y-%m-%dT%H:%M:%S").to_string()
        })
        .unwrap_or_default();
    Ok(json!({
        "path": path.to_string_lossy(),
        "exists": meta.is_some(),
        "is_file": meta.as_ref().map(|m| m.is_file()).unwrap_or(false),
        "is_dir": meta.as_ref().map(|m| m.is_dir()).unwrap_or(false),
        "size": meta.as_ref().map(|m| m.len()).unwrap_or(0),
        "modified": modified,
    }))
}

/// 递归列出目录内容（只返回元数据，不读文件内容）。
pub fn scan_directory(params: &Value) -> Result<Value, String> {
    let raw = params.get("dir").and_then(|v| v.as_str()).ok_or("scan_directory 需要 dir")?;
    let max_depth = params.get("max_depth").and_then(|v| v.as_u64()).unwrap_or(3) as usize;
    let root = normalize_path(Path::new(raw));
    if !root.is_dir() {
        return Err(format!("目录不存在: {}", root.display()));
    }
    let mut items: Vec<Value> = Vec::new();
    walk(&root, 0, max_depth.min(MAX_SCAN_DEPTH), &mut items);
    Ok(json!({ "dir": root.to_string_lossy(), "items": items, "truncated": items.len() >= MAX_SCAN_ITEMS }))
}

fn walk(dir: &Path, depth: usize, max_depth: usize, out: &mut Vec<Value>) {
    if depth > max_depth || out.len() >= MAX_SCAN_ITEMS {
        return;
    }
    let Ok(entries) = fs::read_dir(dir) else { return };
    for entry in entries.flatten() {
        if out.len() >= MAX_SCAN_ITEMS {
            return;
        }
        let path: PathBuf = entry.path();
        let is_dir = path.is_dir();
        out.push(json!({
            "path": path.to_string_lossy(),
            "name": entry.file_name().to_string_lossy(),
            "is_dir": is_dir,
            "size": if is_dir { 0 } else { entry.metadata().map(|m| m.len()).unwrap_or(0) },
        }));
        if is_dir {
            walk(&path, depth + 1, max_depth, out);
        }
    }
}
