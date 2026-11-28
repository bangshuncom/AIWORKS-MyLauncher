//! 插件私有配置：`data/plugins/<id>.json`，与用户数据同盘，重装插件不丢。
//! 宿主只读写这一个文件，绝不触碰主配置 config.json——那是丢字段的老坑。

use std::fs;

use serde_json::Value;

use crate::paths::{ensure_dir, get_data_dir};

fn config_path(id: &str) -> Result<std::path::PathBuf, String> {
    let dir = get_data_dir()?.join("plugins");
    ensure_dir(&dir)?;
    Ok(dir.join(format!("{}.json", id)))
}

pub fn get(id: &str) -> Result<Value, String> {
    let path = config_path(id)?;
    if !path.is_file() {
        return Ok(Value::Object(Default::default()));
    }
    let text = fs::read_to_string(&path).map_err(|e| format!("读取插件配置失败: {}", e))?;
    if text.trim().is_empty() {
        return Ok(Value::Object(Default::default()));
    }
    serde_json::from_str(&text).map_err(|e| format!("插件配置不是合法 JSON: {}", e))
}

/// 宿主保留键：该插件是否出现在底栏快速启动区（默认 true）。
/// 开关渲染在插件自身「配置」区；下划线前缀避免和插件自定义字段撞名。
pub const QUICK_VISIBLE_KEY: &str = "_quick_visible";

/// 读插件的快速启动开关；缺省/配置损坏时一律视为显示，保持旧行为。
pub fn quick_visible(id: &str) -> bool {
    get(id)
        .ok()
        .and_then(|v| v.get(QUICK_VISIBLE_KEY).and_then(|b| b.as_bool()))
        .unwrap_or(true)
}

pub fn set(id: &str, config: &Value) -> Result<(), String> {
    if !config.is_object() {
        return Err("插件配置必须是 JSON 对象".to_string());
    }
    let path = config_path(id)?;
    let text = serde_json::to_string_pretty(config).map_err(|e| e.to_string())?;
    fs::write(&path, text).map_err(|e| format!("写入插件配置失败: {}", e))
}

/// 插件删除时一并清掉配置（返回是否真的删了文件）。
pub fn remove(id: &str) -> bool {
    config_path(id).map(|p| fs::remove_file(p).is_ok()).unwrap_or(false)
}
