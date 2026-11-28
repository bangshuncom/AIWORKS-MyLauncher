// ════════════════════════════════════════════
// 数据模型类型定义
// ════════════════════════════════════════════

export interface ImageResource {
  type: 'custom' | 'default' | 'extracted' | 'lucide' | 'builtin'
  source: string
}

export interface CoverResource {
  enabled: boolean
  source: string
}

/** 条目类型：程序/网址/文件夹/文件/系统功能/APPX应用/平台游戏（插件提供） */
export type EntryType = 'program' | 'url' | 'folder' | 'file' | 'system' | 'appx' | 'provider'

/** 平台来源引用：条目由哪个扫描插件提供（type="provider" 时存在） */
export interface ProviderInfo {
  /** 插件 id，如 "steam" */
  id: string
  /** 平台条目 ID，如 Steam 的 appid */
  item_id: string
  /** 插件自定义元数据（原样透传，仅供显示） */
  meta?: Record<string, string>
}

export interface Entry {
  id: string
  name: string
  type: EntryType
  category_id: string
  relative_path: string
  absolute_paths: Record<string, string>
  path_mode: 'relative' | 'absolute'
  launch_args: string
  working_directory: string
  window_style: 'normal' | 'maximized' | 'minimized'
  run_as_admin: boolean
  url: string
  /** 平台来源（type="provider" 时存在）：插件 id + 平台条目 ID；启动链接存于 url */
  provider?: ProviderInfo | null
  /** 更新地址（可选，仅程序/文件）：开源软件发布页等，编辑页可一键访问查看新版本 */
  update_url?: string
  icon: ImageResource
  /** 图标来源描述（系统功能条目专用）："sys:<文件>|<组索引>" 或 "glyph:<Segoe 码点>"，重提取用；emoji 图标为空 */
  icon_source?: string
  cover: CoverResource
  tags: string[]
  notes: string
  last_used: string
  add_time: string
}

export interface Category {
  id: string
  name: string
  parent_id: string | null
  icon: ImageResource
  view_mode: ViewMode
  sort_order: number
  is_top_level: boolean
  /** 前台隐藏（仅非顶级分类；LOGO 三击弹关于时临时解锁，重启恢复隐藏） */
  hidden: boolean
}

export interface Environment {
  id: string
  name: string
  description: string
  drive_mapping: Record<string, string>
  is_current: boolean
}

export interface AppConfig {
  version: string
  /** LOGO 图标（Lucide 图标名或自定义图片相对路径，按 logo_icon_type 区分），默认 Flower2 */
  logo_icon: string
  /** LOGO 图标类型: "lucide"（图标名） | "custom"（上传的图片相对路径） */
  logo_icon_type: 'lucide' | 'custom'
  /** LOGO 文字，默认 "MyLauncher" */
  logo_text: string
  /** LOGO 图片相对路径（如 "assets/logo/xxx.png"），空表示未设置 */
  logo_image: string
  /** 是否启用 LOGO 图片（启用后 LOGO 区域整体显示为图片） */
  logo_image_enabled: boolean
  /** 关闭按钮行为: "tray"（隐藏到托盘） | "close"（直接退出） */
  close_action: 'tray' | 'close'
  /** 用户自定义 emoji 列表（在设置中粘贴添加） */
  custom_emojis: string[]
  /** Favicon 获取源 API 模板列表（一行一个），支持占位符：{url} 完整链接 | {domain} 域名 | {scheme} 协议；按序尝试任一成功即用 */
  favicon_api_sources: string[]
  /** 界面主题: "light" 明亮 | "dark" 暗黑 | "system" 跟随系统 */
  theme: 'light' | 'dark' | 'system'
  /** 主题色预设 id: blue(默认) | teal | purple | coral | pink | green | amber */
  accent_color?: string
  /** 侧导航是否折叠（隐藏） */
  sidebar_collapsed: boolean
  /** 侧导航折叠/展开按钮样式: circle(悬浮圆钮) | ghost(极简箭头) | tab(贴边凸耳) | pill(悬浮胶囊) */
  sidebar_toggle_style?: string
  /** 界面风格: soft(柔和卡片) | minimal(极简扁平) | glass(玻璃拟态) | fluent(经典 Win11) */
  ui_skin?: string
  /** 竖向卡片封面宽高比例，如 "16:9" | "4:3" | "1:1" | "3:4" | "9:16" */
  card_cover_ratio: string
  /** 瀑布流封面图最大高度（px），默认 480 */
  masonry_max_height: number
  /** 界面语言代码（lang/ 目录下的文件名，如 zh-CN / zh-TW / en-US），空表示未设置 */
  language: string
  /** 已停用的插件 id 列表（设置页开关控制；停用后不参与扫描与平台下拉） */
  disabled_plugins?: string[]
  /** 插件 Python 解释器路径；空 = 系统 PATH 中的 python */
  plugin_python_path?: string
}

/** 语言文件 meta 信息（lang/*.json 文件头） */
export interface LangMeta {
  /** 显示名（如 "简体中文" / "English"） */
  name: string
  /** 语言自称 */
  native_name: string
  /** 英文名 */
  english_name: string
  /** 作者 */
  author: string
  /** 模板版本（与内置模板比对，提示补充新增 key） */
  template_version: string
}

/** 语言列表条目（list_languages 返回，设置页下拉展示用） */
export interface LangInfo {
  /** 语言代码（文件名去扩展名） */
  code: string
  /** 显示名（meta.name 为空时回落 code） */
  name: string
  /** 语言自称 */
  native_name: string
  /** 英文名 */
  english_name: string
  /** 是否内置默认语言（三种模板之一） */
  is_default: boolean
  /** 文件是否可解析（损坏时置灰不可选） */
  valid: boolean
  /** 相对权威 key 源（zh-CN）的完成度 0-100 */
  completeness: number
  /** 已翻译的 key 数 */
  key_count: number
  /** 缺失的 key 数 */
  missing_count: number
}

/** 单个语言文件的完整内容（read_language 返回） */
export interface LangFile {
  code: string
  /** 显示名 */
  name: string
  /** 扁平消息表（点分层 key → 译文） */
  messages: Record<string, string>
}

/** 开机自启状态（读注册表实际值） */
export interface AutorunStatus {
  enabled: boolean
  silent: boolean
}

export interface AllData {
  config: AppConfig
  environments: Environment[]
  categories: Category[]
  entries: Entry[]
}

/** 扫描结果携带的封面来源（宿主负责复制/下载落盘） */
export interface CoverSource {
  /** 本地图片路径（存在时优先复制） */
  local_path: string
  /** 网络图片地址（本地缺失时下载，失败静默） */
  url: string
}

export interface ExeInfo {
  name: string
  icon_path: string
  suggested_path_mode: string
  relative_path: string
  absolute_path: string
  file_exists: boolean
  /** 平台来源（插件/内置扫描识别的平台游戏，普通程序为 null） */
  provider?: ProviderRef | null
  /** 封面来源（导入时落盘） */
  cover?: CoverSource | null
  /** 发现多个候选 exe（后端已展开为多条，红色提示用户勾选） */
  multi_exe?: boolean
  /** 是否主程序 exe（多候选时的第一个，默认选中；单 exe 时为 true） */
  is_primary?: boolean
}

/** 扫描结果中的平台引用（含启动链接，导入时拆分到 Entry.url / Entry.provider） */
export interface ProviderRef {
  id: string
  item_id: string
  launch_url: string
  meta?: Record<string, string>
}

/** 按 ID 查询单个平台条目的结果（scan_provider_item 返回） */
export interface ProviderItemResult {
  name: string
  /** 主程序 exe 绝对路径（可能为空，仅靠启动链接启动） */
  exe_path: string
  /** 启动链接（如 steam://rungameid/730） */
  launch_url: string
  /** 封面相对路径（已落盘 assets/covers/<provider_id>/，空表示未获取到） */
  cover_path: string
  /** 图标相对路径（从主程序 exe 提取，可能为空） */
  icon_path: string
}

/** 平台扫描插件（plugin_v2_platforms 返回） */
export interface PlatformInfo {
  id: string
  name: string
  /** 平台客户端是否已安装 */
  installed: boolean
  enabled: boolean
}

/** v2 插件的一条权限状态 */
export interface PluginV2Permission {
  id: string
  /** 敏感权限须用户在设置页手动授予 */
  sensitive: boolean
  /** manifest 是否声明了该权限 */
  declared: boolean
  /** 当前是否已授予 */
  granted: boolean
}

/** v2 插件的设置项（manifest.settings 声明，宿主渲染表单） */
export interface PluginV2Setting {
  key: string
  type: string
  label: string
  default: unknown
  /** type === 'select' 时的候选项 */
  options?: string[]
}

/** v2（Python 脚本）插件状态 */
export interface PluginV2Status {
  id: string
  name: string
  version: string
  description: string
  status: 'ok' | 'error'
  message: string
  declared: string[]
  granted: string[]
  permissions: PluginV2Permission[]
  running: boolean
  port: number
  pid: number
  /** manifest 是否声明了自绘窗口 */
  has_window: boolean
  settings: PluginV2Setting[]
  enabled: boolean
  /** manifest 是否声明了快捷按钮 */
  has_quick: boolean
  /** 该插件的按钮是否出现在底栏快速启动区 */
  quick_visible: boolean
}

/** 底栏快速启动区的一个按钮（插件 manifest.quickLaunch 声明） */
export interface PluginQuickAction {
  plugin_id: string
  plugin_name: string
  id: string
  label: string
  icon: string
  /** 'window' 打开插件窗口 | 'invoke' 临时调用一次插件能力 */
  action: 'window' | 'invoke'
}

/** 右侧插件抽屉里的一个插件条目 */
export interface DrawerItem {
  plugin_id: string
  name: string
  icon: string
  has_window: boolean
  /** 首个快捷按钮 id；空 = 插件没声明快捷按钮 */
  action_id: string
  action_label: string
  /** 是否出现在底栏（插件自身开关） */
  in_bar: boolean
}

/** 本机 Python 环境（插件解释器） */
export interface PyEnvInfo {
  found: boolean
  version: string
  exe_path: string
  /** 是否来自系统 PATH */
  in_path: boolean
  /** pip 源地址；空 = 未配置（官方 PyPI） */
  pip_index_url: string
  pip_accelerated: boolean
  /** 'env' | 'pip.ini' | 'none' */
  pip_source: string
  custom_path: string
  custom_exists: boolean
  effective_command: string
  warning: string
}

/** 自检单步结果 */
export interface SelfCheckStep {
  name: string
  ok: boolean
  detail: string
}

/** 文件/文件夹信息 */export interface FileInfo {
  name: string
  entry_type: string  // "folder" | "file"
  icon_path: string
  suggested_path_mode: string
  relative_path: string
  absolute_path: string
  file_exists: boolean
}

/** 快捷方式解析结果 */
export interface LnkInfo {
  name: string
  target_path: string
  target_exists: boolean
  working_directory: string
  arguments: string
  window_style: string
  description: string
  icon_path: string
  suggested_path_mode: string
  relative_path: string
}

export interface ScanResult {
  results: ExeInfo[]
  total: number
  /** 扫描警告（插件超时/输出非法/目录不可访问等） */
  warnings?: string[]
}

export interface PathInfo {
  resolved: string
  exists: boolean
  path_mode: string
}

export interface ConvertPathResult {
  success: boolean
  message: string
  new_path_mode: string
  new_relative_path: string
  new_absolute_path: string
}

export interface InitResult {
  data_dir: string
}

// 视图模式
export type ViewMode = 'vertical_card' | 'horizontal_card' | 'icon_grid' | 'table' | 'waterfall'

/** APPX / UWP 应用信息（来自 Get-StartApps 枚举） */
export interface AppxAppInfo {
  /** 显示名称 */
  name: string
  /** shell:AppsFolder\{family_name}!{app_id} */
  shell_uri: string
  /** 应用唯一标识（安全字符版 AUMID），用于图标缓存命名 */
  app_key: string
  /** 提取的图标相对路径（空表示未提取） */
  icon_path: string
}

/** 图标重提取结果 */
export interface IconRefreshResult {
  success: boolean
  /** 新图标相对路径（失败时为空） */
  icon_path: string
  /** 失败原因（成功时为空） */
  message: string
}

/** 批量重置图标 - 单条状态 */
export type BatchIconStatus = 'success' | 'skipped' | 'failed'

/** 批量重置图标 - 事件推送的单条进度 */
export interface BatchIconProgressEvent {
  done: number
  total: number
  entry_id: string
  entry_name: string
  entry_type: string
  status: BatchIconStatus
  /** 跳过或失败原因（成功时为空） */
  message: string
  /** 成功时的新图标相对路径 */
  icon_path: string
}

/** 批量重置图标 - 单条结果 */
export interface BatchIconItemResult {
  entry_id: string
  entry_name: string
  entry_type: string
  status: BatchIconStatus
  /** 跳过或失败原因（成功时为空） */
  message: string
  /** 成功时的新图标相对路径 */
  icon_path: string
}

/** 批量重置图标 - 整体统计（后端批量命令返回值） */
export interface BatchIconSummary {
  total: number
  success: number
  skipped: number
  failed: number
  results: BatchIconItemResult[]
}

/** 批量导入扫描结果 - 事件推送的单条进度 */
export interface ImportProgressEvent {
  done: number
  total: number
  /** 当前正在导入的条目名 */
  name: string
  /** success | failed */
  status: 'success' | 'failed'
  /** 失败或提示信息（成功且无提示时为空） */
  message: string
}

/** 批量导入扫描结果 - 整体统计（后端命令返回值） */
export interface ImportScanSummary {
  total: number
  success: number
  failed: number
  /** 新导入并已写盘的 Entry（含 id，前端直接同步内存状态） */
  entries: Entry[]
}

/** 设置对话框的 Tab 标识（外部打开时可指定定位到哪个 Tab） */
export type SettingsTabId = 'appearance' | 'advanced' | 'plugins'
