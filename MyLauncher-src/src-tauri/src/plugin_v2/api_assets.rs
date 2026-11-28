//! 清理类受控原语：只读扫描 + 白名单回收站删除。
//! 「删哪些、要不要删」的决策交给插件；「能不能删、怎么删」留在宿主。
//! 安全底线：路径必须在白名单内，且必须是本次重新扫描后仍未被引用的孤儿。

use std::collections::HashSet;

use serde_json::{json, Value};

use crate::assets::{find_orphan_assets, is_allowed_asset_path, recycle_files};
use crate::paths::{get_assets_dir, normalize_path};

/// 扫描未被引用的资源。返回相对 `assets/` 的路径，插件不需要知道绝对路径。
pub fn scan_garbage() -> Result<Value, String> {
    let assets_dir = get_assets_dir()?;
    let (orphans, bytes) = find_orphan_assets()?;

    let items: Vec<Value> = orphans
        .iter()
        .filter_map(|p| {
            let rel = p.strip_prefix(&assets_dir).ok()?;
            let rel = rel.to_string_lossy().replace('\\', "/");
            let size = std::fs::metadata(p).map(|m| m.len()).unwrap_or(0);
            let dir = rel.rsplit_once('/').map(|(d, _)| d.to_string()).unwrap_or_default();
            Some(json!({ "path": rel, "size": size, "dir": dir }))
        })
        .collect();

    Ok(json!({ "count": items.len(), "bytes": bytes, "items": items }))
}

/// 把指定文件移入回收站（可还原）。
/// 只接受「本次重新扫描仍是孤儿」且在白名单内的相对路径，插件无法借此删除任意文件。
pub fn clean_garbage(params: &Value) -> Result<Value, String> {
    let wanted: Vec<String> = params
        .get("paths")
        .and_then(|v| v.as_array())
        .map(|arr| {
            arr.iter()
                .filter_map(|v| v.as_str())
                .map(|s| s.trim().replace('\\', "/"))
                .filter(|s| !s.is_empty())
                .collect()
        })
        .unwrap_or_default();
    if wanted.is_empty() {
        return Ok(json!({ "deleted": 0, "bytes": 0, "failed": [] }));
    }

    let assets_dir = get_assets_dir()?;
    // 复查引用：即使插件拿着上一次扫描的旧清单，也不会删掉刚被引用的文件
    let (orphans, _) = find_orphan_assets()?;
    let still_orphan: HashSet<String> = orphans
        .iter()
        .filter_map(|p| p.strip_prefix(&assets_dir).ok())
        .map(|p| p.to_string_lossy().replace('\\', "/"))
        .collect();

    let mut to_recycle = Vec::new();
    let mut bytes = 0u64;
    let mut rejected: Vec<String> = Vec::new();

    for rel in wanted {
        if !is_allowed_asset_path(&format!("assets/{}", rel)) || !still_orphan.contains(&rel) {
            rejected.push(rel);
            continue;
        }
        let abs = normalize_path(&assets_dir.join(&rel));
        // 双重防线：规范化后必须仍在 assets 目录内，且确实是文件
        if !abs.starts_with(&assets_dir) || !abs.is_file() {
            rejected.push(rel);
            continue;
        }
        if let Ok(meta) = std::fs::metadata(&abs) {
            bytes += meta.len();
        }
        to_recycle.push(abs);
    }

    let total = to_recycle.len();
    let failures = recycle_files(&to_recycle);
    let deleted = if failures.is_empty() { total } else { 0 };

    Ok(json!({
        "deleted": deleted,
        "bytes": if deleted > 0 { bytes } else { 0 },
        "rejected": rejected,
        "failed": failures,
    }))
}
