// ════════════════════════════════════════════
// Lucide 图标名集中定义（后端侧）
//
// 图标以 Lucide 组件名（PascalCase）存储，如 "Folder"、"Gamepad2"。
// 前端的 AppIcon 组件按同一套名字渲染，两侧共用这份语义。
// 本模块只负责：默认图标 + 历史 emoji 数据的迁移。
// ════════════════════════════════════════════

use crate::models::{AppConfig, Category, Entry, ImageResource};

/// LOGO 默认图标
pub const DEFAULT_LOGO_ICON: &str = "Flower2";
/// 分类默认图标
pub const DEFAULT_CATEGORY_ICON: &str = "Folder";
/// 插件默认图标
pub const DEFAULT_PLUGIN_ICON: &str = "Puzzle";

/// 按条目类型返回默认 Lucide 图标名。
pub fn entry_type_icon(entry_type: &str) -> &'static str {
    match entry_type {
        "url" => "Globe",
        "folder" => "Folder",
        "file" => "FileText",
        "system" => "Wrench",
        "appx" => "Store",
        "provider" => "Gamepad2",
        _ => "Package",
    }
}

/// 把历史 emoji 图标迁移为「对应类型的默认 Lucide 图标」。
/// 只改 type="emoji" 的项；custom/extracted/default 保持原样（它们本就不是 emoji）。
fn migrate_icon(icon: &mut ImageResource, default_name: &str) {
    if icon.res_type == "emoji" {
        icon.res_type = "lucide".to_string();
        icon.source = default_name.to_string();
    }
}

/// 条目图标迁移：按条目类型取默认图标。
pub fn migrate_entry(entry: &mut Entry) {
    let default = entry_type_icon(&entry.entry_type);
    migrate_icon(&mut entry.icon, default);
}

/// 分类图标迁移：统一为文件夹图标。
pub fn migrate_category(cat: &mut Category) {
    migrate_icon(&mut cat.icon, DEFAULT_CATEGORY_ICON);
}

/// 配置迁移：LOGO 从 emoji 字符改为 Lucide 图标名。
pub fn migrate_config(config: &mut AppConfig) {
    if config.logo_icon_type == "emoji" {
        config.logo_icon_type = "lucide".to_string();
        config.logo_icon = DEFAULT_LOGO_ICON.to_string();
    }
}
