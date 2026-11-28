//! 数据类受控原语：插件列表、语言包只读、追加条目、启动已有条目。

use serde_json::{json, Value};
use std::collections::HashMap;
use std::path::Path;

use crate::models::{CoverSource, Entry, Environment, ExeInfo, ProviderRef};
use crate::paths::get_data_dir;
use crate::storage::read_json_file;

/// 宿主自身信息 + 所有插件，绝不返回插件目录绝对路径。
pub fn list_plugins() -> Result<Value, String> {
    let data_dir = get_data_dir()?;
    let disabled = read_json_file::<crate::models::AppConfig>(&data_dir.join("config.json"))
        .map(|c| c.disabled_plugins)
        .unwrap_or_default();

    let mut out: Vec<Value> = Vec::new();
    for p in crate::plugin_v2::discover::discover_v2() {
        let name = p.manifest.as_ref().map(|m| m.name.clone()).filter(|n| !n.is_empty()).unwrap_or_else(|| p.id.clone());
        let version = p.manifest.as_ref().map(|m| m.version.clone()).unwrap_or_default();
        out.push(json!({
            "id": p.id,
            "name": name,
            "version": version,
            "enabled": !disabled.iter().any(|d| d == &p.id),
            "running": crate::plugin_v2::runtime::is_running(&p.id),
            "error": p.error,
        }));
    }
    Ok(json!(out))
}

/// 分类只读列表（插件窗口需要知道往哪儿放条目）。
pub fn list_categories() -> Result<Value, String> {
    let data_dir = get_data_dir()?;
    let cats: Vec<crate::models::Category> =
        read_json_file(&data_dir.join("categories.json")).unwrap_or_default();
    let out: Vec<Value> = cats.iter()
        .map(|c| json!({
            "id": c.id,
            "name": c.name,
            "parent_id": c.parent_id,
            "hidden": c.hidden,
        }))
        .collect();
    Ok(json!(out))
}

pub fn list_languages() -> Result<Value, String> {    let langs = crate::lang::list_languages()?;
    serde_json::to_value(langs).map_err(|e| e.to_string())
}

pub fn read_language(params: &Value) -> Result<Value, String> {
    let code = params.get("code").and_then(|v| v.as_str()).ok_or("read_language 需要 code")?;
    let lang = crate::lang::read_language(code.to_string())?;
    serde_json::to_value(lang).map_err(|e| e.to_string())
}

/// 追加分类：插件按「先父后子」顺序提交，宿主负责分配 id 与排序。
/// 同一父级下同名分类直接复用（返回已有 id），避免重复导入堆出一串同名分类。
pub fn add_categories(params: &Value) -> Result<Value, String> {
    let raw = params.get("categories").and_then(|v| v.as_array())
        .ok_or("plugin_add_categories 需要 categories 数组")?;
    if raw.is_empty() {
        return Ok(json!({ "ids": [] }));
    }
    if raw.len() > 500 {
        return Err("单次最多创建 500 个分类".to_string());
    }

    let path = get_data_dir()?.join("categories.json");
    let mut cats: Vec<crate::models::Category> = read_json_file(&path).unwrap_or_default();
    let mut reused = 0usize;
    let ids = merge_categories(&mut cats, raw, &mut reused)?;
    crate::storage::write_json_file(&path, &cats)?;
    Ok(json!({ "ids": ids, "reused": reused }))
}

/// 纯内存部分（不碰磁盘，便于单测）：把提交项并入 cats，返回与提交顺序对齐的 id。
fn merge_categories(
    cats: &mut Vec<crate::models::Category>,
    raw: &[Value],
    reused: &mut usize,
) -> Result<Vec<String>, String> {
    let mut ids: Vec<String> = Vec::with_capacity(raw.len());

    for item in raw {
        let name = item.get("name").and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
        if name.is_empty() {
            return Err("分类名称不能为空".to_string());
        }
        let parent_raw = item.get("parent_id").and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
        let parent_id = if parent_raw.is_empty() {
            None
        } else if cats.iter().any(|c| c.id == parent_raw) {
            Some(parent_raw)
        } else {
            return Err(format!("父分类不存在: {}", parent_raw));
        };

        if let Some(pos) = cats.iter().position(|c| c.name == name && c.parent_id == parent_id) {
            ids.push(cats[pos].id.clone());
            *reused += 1;
            continue;
        }

        let seq = cats.len() + 1;
        let stamp = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_millis())
            .unwrap_or(0);
        let order = cats.iter()
            .filter(|c| c.parent_id == parent_id)
            .map(|c| c.sort_order)
            .max()
            .unwrap_or(0) + 1;
        let cat = crate::models::Category {
            id: format!("cat_{:03}_{}", seq, stamp),
            name,
            parent_id: parent_id.clone(),
            icon: crate::models::ImageResource { res_type: "lucide".to_string(), source: "Folder".to_string() },
            view_mode: "icon_grid".to_string(),
            sort_order: order,
            is_top_level: parent_id.is_none(),
            hidden: false,
        };
        ids.push(cat.id.clone());
        cats.push(cat);
    }

    Ok(ids)
}

/// 追加条目：插件产出完整 Entry（id 由插件生成），宿主负责去重与落盘。
/// 这是"执行权归宿主"的体现——插件只提交数据，不直接改文件。
pub fn add_entries(params: &Value) -> Result<Value, String> {
    let raw = params.get("entries").and_then(|v| v.as_array()).ok_or("plugin_add_entries 需要 entries 数组")?;
    if raw.is_empty() {
        return Ok(json!({ "added": 0, "skipped": [] }));
    }
    if raw.len() > 2000 {
        return Err("单次最多追加 2000 条".to_string());
    }
    let incoming: Vec<Entry> = raw.iter()
        .map(|v| serde_json::from_value::<Entry>(v.clone()))
        .collect::<Result<_, _>>()
        .map_err(|e| format!("条目结构不合法: {}", e))?;

    let path = get_data_dir()?.join("entries.json");
    let mut existing: Vec<Entry> = read_json_file(&path).unwrap_or_default();
    let (added, skipped, duplicated) = merge_entries(&mut existing, incoming);
    crate::storage::write_json_file(&path, &existing)?;
    Ok(json!({ "added": added, "skipped": skipped, "duplicated": duplicated }))
}

/// 纯内存部分（不碰磁盘，便于单测）：去重后追加，返回（新增数、id 冲突的条目名、同分类重复 URL 数）。
fn merge_entries(existing: &mut Vec<Entry>, incoming: Vec<Entry>) -> (usize, Vec<String>, usize) {
    let mut added = 0usize;
    let mut skipped: Vec<String> = Vec::new();
    let mut duplicated = 0usize;

    for entry in incoming {
        if entry.id.is_empty() || existing.iter().any(|e| e.id == entry.id) {
            skipped.push(entry.name);
            continue;
        }
        // 同一分类下同一个网址视为重复：重新导入同一份书签不会翻倍
        if is_same_url(existing, &entry) {
            duplicated += 1;
            continue;
        }
        existing.push(entry);
        added += 1;
    }

    (added, skipped, duplicated)
}

fn is_same_url(existing: &[Entry], entry: &Entry) -> bool {
    let url = entry.url.trim();
    if entry.entry_type != "url" || url.is_empty() {
        return false;
    }
    existing.iter().any(|e| {
        e.entry_type == "url" && e.category_id == entry.category_id && e.url.trim() == url
    })
}

/// 平台条目批量导入：插件只提交「扫描结果」（名称 / 平台条目 id / exe / 启动链接 / 封面来源），
/// 图标提取、封面复制下载、条目 id 分配与写盘全部由宿主完成。
/// 这样第三方插件不需要、也不允许直接碰 assets 目录，复用与 v1 扫描完全一致的导入流水线。
pub fn add_provider_entries(app: &tauri::AppHandle, plugin_id: &str, params: &Value) -> Result<Value, String> {
    let category_id = params.get("category_id").and_then(|v| v.as_str())
        .unwrap_or("").trim().to_string();
    if category_id.is_empty() {
        return Err("plugin_add_provider_entries 需要 category_id".to_string());
    }
    let raw = params.get("items").and_then(|v| v.as_array())
        .ok_or("plugin_add_provider_entries 需要 items 数组")?;
    if raw.is_empty() {
        return Ok(json!({ "total": 0, "success": 0, "failed": 0, "entries": [] }));
    }
    if raw.len() > 500 {
        return Err("单次最多导入 500 个平台条目".to_string());
    }

    let exe_items: Vec<ExeInfo> = raw.iter()
        .map(|v| provider_item_to_exe_info(plugin_id, v))
        .collect::<Result<_, _>>()?;

    let summary = crate::import::import_scan_items_blocking(
        app.clone(), exe_items, category_id, current_env_id(),
    )?;
    let entries: Vec<Value> = summary.entries.iter()
        .map(|e| json!({
            "id": e.id,
            "name": e.name,
            "icon": e.icon.source,
            "cover": e.cover.source,
        }))
        .collect();
    Ok(json!({
        "total": summary.total,
        "success": summary.success,
        "failed": summary.failed,
        "entries": entries,
    }))
}

/// 单条插件数据 → ExeInfo：路径模式固定在插件侧不可信，
/// 存在性与去重由导入流水线按宿主规则再判一次。
fn provider_item_to_exe_info(plugin_id: &str, raw: &Value) -> Result<ExeInfo, String> {
    let name = raw.get("name").and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
    if name.is_empty() {
        return Err("平台条目缺少 name".to_string());
    }
    let item_id = raw.get("item_id").and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
    if item_id.is_empty() || item_id.chars().count() > 256 {
        return Err(format!("平台条目 {} 的 item_id 非法", name));
    }
    let launch_url = raw.get("launch_url").and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
    let exe_path = raw.get("exe_path").and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
    if exe_path.is_empty() && launch_url.is_empty() {
        return Err(format!("平台条目 {} 既没有 exe 也没有启动链接", name));
    }

    let meta: HashMap<String, String> = raw.get("meta")
        .and_then(|v| serde_json::from_value(v.clone()).ok())
        .unwrap_or_default();
    let cover = raw.get("cover").map(|c| CoverSource {
        local_path: c.get("local_path").and_then(|v| v.as_str()).unwrap_or("").to_string(),
        url: c.get("url").and_then(|v| v.as_str()).unwrap_or("").to_string(),
    }).filter(|c| !c.local_path.is_empty() || !c.url.is_empty());

    Ok(ExeInfo {
        name,
        icon_path: String::new(),
        suggested_path_mode: "absolute".to_string(),
        relative_path: String::new(),
        file_exists: !exe_path.is_empty() && Path::new(&exe_path).is_file(),
        absolute_path: exe_path,
        provider: Some(ProviderRef {
            id: plugin_id.to_string(),
            item_id,
            launch_url,
            meta,
        }),
        cover,
        multi_exe: false,
        is_primary: true,
    })
}

/// 启动已有条目：只接受 entries.json 里真实存在的条目 id，不接受任意路径。
pub fn launch_entry(params: &Value) -> Result<Value, String> {
    let entry_id = params.get("entry_id").and_then(|v| v.as_str()).ok_or("plugin_launch_entry 需要 entry_id")?;
    let data_dir = get_data_dir()?;
    let entries: Vec<Entry> = read_json_file(&data_dir.join("entries.json")).unwrap_or_default();
    let entry = entries.into_iter().find(|e| e.id == entry_id)
        .ok_or_else(|| format!("条目不存在: {}", entry_id))?;
    let env_id = params.get("env_id").and_then(|v| v.as_str()).map(|s| s.to_string())
        .unwrap_or_else(current_env_id);
    let ok = crate::launch::launch_program(entry, env_id)?;
    Ok(json!({ "launched": ok }))
}

fn current_env_id() -> String {
    get_data_dir()
        .ok()
        .and_then(|d| read_json_file::<Vec<Environment>>(&d.join("environments.json")).ok())
        .and_then(|list| list.into_iter().find(|e| e.is_current).map(|e| e.id))
        .unwrap_or_else(|| "env_001".to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::models::Category;

    fn item(name: &str, parent: &str) -> Value {
        json!({ "name": name, "parent_id": parent })
    }

    fn sample(id: &str, name: &str, parent: Option<&str>) -> Category {
        Category {
            id: id.to_string(),
            name: name.to_string(),
            parent_id: parent.map(|p| p.to_string()),
            icon: crate::models::ImageResource { res_type: "lucide".to_string(), source: "Folder".to_string() },
            view_mode: "icon_grid".to_string(),
            sort_order: 1,
            is_top_level: parent.is_none(),
            hidden: false,
        }
    }

    #[test]
    fn creates_tree_in_submit_order() {
        let mut cats = vec![sample("cat_001_0", "网址收藏", None)];
        let mut reused = 0;
        let ids = merge_categories(
            &mut cats,
            &[item("开发", "cat_001_0"), item("前端", ""), item("Vue", "")],
            &mut reused,
        )
        .unwrap();
        assert_eq!(ids.len(), 3);
        assert_eq!(reused, 0);
        assert_eq!(cats.len(), 4);
        assert_eq!(cats[1].name, "开发");
        assert!(!cats[1].is_top_level);
        assert_eq!(cats[2].name, "前端");
        assert!(cats[2].is_top_level);
        assert_eq!(cats[2].sort_order, 2, "同父分类排序递增");
        assert_eq!(cats[3].sort_order, 3);
    }

    #[test]
    fn reuses_same_name_under_same_parent() {
        let mut cats = vec![sample("cat_001_0", "网址收藏", None)];
        let mut reused = 0;
        let first = merge_categories(&mut cats, &[item("开发", "cat_001_0")], &mut reused).unwrap();
        let again = merge_categories(&mut cats, &[item("开发", "cat_001_0")], &mut reused).unwrap();
        assert_eq!(first, again);
        assert_eq!(reused, 1);
        assert_eq!(cats.len(), 2, "重复导入不该堆同名分类");
    }

    #[test]
    fn same_name_different_parent_is_new() {
        let mut cats = vec![sample("cat_001_0", "A", None), sample("cat_002_0", "B", None)];
        let mut reused = 0;
        let ids = merge_categories(&mut cats, &[item("文档", "cat_001_0"), item("文档", "cat_002_0")], &mut reused)
            .unwrap();
        assert_ne!(ids[0], ids[1]);
        assert_eq!(cats.len(), 4);
    }

    fn url_entry(id: &str, cat: &str, url: &str) -> Entry {
        Entry {
            id: id.to_string(),
            name: url.to_string(),
            entry_type: "url".to_string(),
            category_id: cat.to_string(),
            relative_path: String::new(),
            absolute_paths: std::collections::HashMap::new(),
            path_mode: "relative".to_string(),
            launch_args: String::new(),
            working_directory: String::new(),
            window_style: "normal".to_string(),
            run_as_admin: false,
            url: url.to_string(),
            provider: None,
            update_url: String::new(),
            icon: crate::models::ImageResource { res_type: "default".to_string(), source: String::new() },
            icon_source: String::new(),
            cover: crate::models::CoverResource { enabled: false, source: String::new() },
            tags: Vec::new(),
            notes: String::new(),
            last_used: String::new(),
            add_time: String::new(),
        }
    }

    #[test]
    fn builds_provider_item_from_plugin_payload() {
        let info = provider_item_to_exe_info("steam", &json!({
            "name": "Portal 2",
            "item_id": "620",
            "exe_path": "C:\\Games\\Portal 2\\portal2.exe",
            "launch_url": "steam://rungameid/620",
            "cover": {
                "local_path": "C:\\cache\\620_header.jpg",
                "url": "https://cdn.example/620.jpg"
            },
            "meta": { "appid": "620", "install_dir": "Portal 2" }
        }))
        .unwrap();

        assert_eq!(info.name, "Portal 2");
        assert_eq!(info.absolute_path, "C:\\Games\\Portal 2\\portal2.exe");
        let provider = info.provider.expect("平台来源必须存在");
        assert_eq!(provider.id, "steam");
        assert_eq!(provider.item_id, "620");
        assert_eq!(provider.launch_url, "steam://rungameid/620");
        assert_eq!(provider.meta.get("install_dir").map(String::as_str), Some("Portal 2"));
        assert_eq!(info.cover.as_ref().map(|c| c.url.as_str()), Some("https://cdn.example/620.jpg"));
    }

    #[test]
    fn rejects_provider_item_without_id_or_target() {
        let no_id = provider_item_to_exe_info("steam", &json!({
            "name": "No ID", "launch_url": "steam://rungameid/1"
        }));
        assert!(no_id.is_err(), "缺 item_id 应被拒绝");

        let no_target = provider_item_to_exe_info("steam", &json!({
            "name": "No Target", "item_id": "2"
        }));
        assert!(no_target.is_err(), "既无 exe 又无启动链接应被拒绝");

        let empty_name = provider_item_to_exe_info("steam", &json!({
            "name": "  ", "item_id": "3", "launch_url": "steam://rungameid/3"
        }));
        assert!(empty_name.is_err(), "空名称应被拒绝");
    }

    #[test]
    fn skips_duplicate_url_in_same_category_only() {
        let mut existing = vec![url_entry("e1", "cat_a", "https://x.example/")];
        let (added, skipped, dup) = merge_entries(&mut existing, vec![
            url_entry("e2", "cat_a", "https://x.example/"),   // 同分类同网址 -> 重复
            url_entry("e3", "cat_b", "https://x.example/"),   // 换分类允许
            url_entry("e1", "cat_a", "https://y.example/"),   // id 冲突 -> skipped
        ]);
        assert_eq!((added, dup, skipped.len()), (1, 1, 1));
        assert_eq!(existing.len(), 2);
        assert!(existing.iter().any(|e| e.category_id == "cat_b"));
    }

    #[test]
    fn rejects_unknown_parent_and_empty_name() {
        let mut cats = vec![sample("cat_001_0", "A", None)];
        let mut reused = 0;
        let bad_parent = merge_categories(&mut cats, &[item("X", "cat_404_0")], &mut reused);
        assert!(bad_parent.is_err());
        let empty = merge_categories(&mut cats, &[item("   ", "")], &mut reused);
        assert!(empty.is_err());
        assert_eq!(cats.len(), 1, "失败时不应留下半成品分类");
    }
}
