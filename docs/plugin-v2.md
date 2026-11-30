# MyLauncher 插件系统契约

> 状态：已实现。旧的「Rust 编译独立 exe + stdout JSON」插件体系已彻底移除，
> 所有插件统一为 **Python 脚本插件 + 宿主 API 网关 + 插件自绘窗口（L3）**。

## 1. 设计原则

- **宿主通用、插件承载语义**：宿主代码里不出现任何 `if plugin_id == "bookmark"` 分支，插件知识全在 `manifest.json` 与插件自身目录。
- **决策与执行分离**：插件只做判断（解析、分析），宿主保留执行权（写条目、删资源、开窗口）。
- **能力票据而非裸权限**：插件拿到的是数据副本 + 一次性 token，不是宿主的活对象或任意路径读写权。
- **模块化**：网关实现放在 `src-tauri/src/plugin_v2/`，单文件单职责。

## 2. 目录结构

```
<exe同级>/
  plugins/                      # 插件目录（每个子目录一个插件）
    <id>/
      manifest.json             # 清单（v2: api_version=2）
      main.py                   # 插件入口（Python）
      index.html                # 插件自绘窗口（可选）
      sdk/                      # 插件可选自带依赖
  data/
    plugins/<id>.json           # 插件私有配置（跟用户数据走）
```

## 3. manifest v2 schema

```json
{
  "api_version": 2,
  "id": "bookmark",
  "name": "书签导入",
  "version": "0.1.0",
  "description": "解析浏览器书签为通用节点树",
  "runtime": "python",
  "command": "python",
  "args": ["main.py"],
  "health_path": "/health",
  "permissions": ["api:read", "config:self"],
  "window": {
    "enabled": true,
    "entry": "index.html",
    "width": 720,
    "height": 560,
    "title": "书签导入"
  },
  "quickLaunch": [
    { "id": "import", "label": "导入书签", "icon": "🔖", "action": "window", "order": 20 }
  ],
  "settings": [
    { "key": "targetCategory", "type": "text", "label": "默认分类", "default": "" }
  ]
}
```

字段约束：
- `id`：`^[a-z][a-z0-9-]{0,31}$`，目录名即权威 id（校验时覆盖 manifest 自称的 id）。
- `api_version`：必须等于 2，其它值拒绝加载。
- `command`：可执行文件（默认 `python`），支持占位符 `{{pluginDir}}` / `{{dataDir}}` / `{{appRoot}}`。
- `provides`：插件对外提供的方法名（宿主可经 `/invoke` 调用）。平台类插件声明 `scan` / `scan_item` 后会出现在「平台游戏」下拉里。
- `permissions`：见第 6 节权限表。
- `window.enabled`：声明此插件会开自绘窗口。
- `quickLaunch`：底栏快速启动区的按钮，**可选**，不声明就什么都不出现（见第 8.1 节）。

### 3.1 quickLaunch 字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` | 是 | 插件内唯一，`^[a-z0-9][a-z0-9-]{0,31}$` |
| `label` | 否 | 按钮文案（≤12 字），留空用插件名 |
| `icon` | 否 | emoji 或单字符，留空用插件名首字 |
| `action` | 否 | `window`（默认）打开插件窗口 / `invoke` 临时调一次插件能力 |
| `method` | action=invoke 时必填 | 要调用的插件方法名 |
| `params` | 否 | 透传给 `method` 的参数 |
| `order` | 否 | 同一插件内的显示顺序，小的靠前 |

约束（**非法项会被静默丢弃，不影响插件其它功能**）：单插件最多 8 个按钮；`action=window` 要求 `window.enabled=true`；`action=invoke` 要求 `method` 非空。停用的插件，其按钮不显示在底栏。

## 4. 进程模型与环境变量

宿主扫描到 v2 插件后，按 `command` + `args` spawn 独立进程（Windows 下 `CREATE_NO_WINDOW` 防黑框）。注入环境变量：

| 变量 | 含义 |
|---|---|
| `MYLAUNCHER_GATEWAY_URL` | `http://127.0.0.1:<随机端口>` |
| `MYLAUNCHER_PLUGIN_TOKEN` | 一次性随机 token（每次启动更换） |
| `MYLAUNCHER_PLUGIN_ID` | 插件 id |
| `MYLAUNCHER_PLUGIN_DIR` | 插件目录绝对路径 |
| `MYLAUNCHER_DATA_DIR` | 用户数据目录绝对路径 |
| `MYLAUNCHER_PLUGIN_PORT` | 插件服务端口（宿主随机分配，插件必须监听此端口） |

进程托管：
- 启动后轮询 `/health`（默认 10s，250ms 一次），超时视为失败并 kill。
- stderr 保留到宿主日志环形缓冲（不丢弃）。
- **插件不常驻**：宿主启动时不拉起任何插件；打开插件窗口时由宿主拉起，窗口关闭即停止并注销 token。宿主在自检、条目编辑器按 ID 查询这类一次性场景里临时拉起，用完即停。
- 作业对象兜底：插件进程被放进 `KILL_ON_JOB_CLOSE` 的 Windows 作业对象，宿主被强杀 / 崩溃时由操作系统回收，不依赖 `RunEvent::Exit`（不能 assign 时静默降级）。
- 停用插件 / 删除插件 / 宿主退出时 kill 进程，不留孤儿。
- 崩溃后是否自动拉起：默认否（第三方插件不做无脑重启）。

## 5. HTTP JSON-RPC 协议（双向）

两个方向各自一个 HTTP 端点，都只监听回环：

| 方向 | 端点 | 谁监听 | 用途 |
|---|---|---|---|
| 插件 → 宿主 | 宿主网关 `127.0.0.1:<网关端口>/rpc` | 宿主 | 插件调用宿主受控 API |
| 宿主 → 插件 | 插件服务 `127.0.0.1:<插件端口>/invoke` | 插件进程 | 宿主调用插件能力（如 `bookmark.parse`） |

宿主给每个插件分配独立端口，spawn 时通过 `MYLAUNCHER_PLUGIN_PORT` 注入；插件进程用 `http.server` 监听该端口，提供 `/health` 与 `/invoke`。两方向都是 `POST` + JSON，`X-Plugin-Token` 头鉴权。

宿主在 `127.0.0.1:<随机端口>` 起 HTTP 服务（纯 `std::net::TcpListener`，零新增依赖）。

**插件侧必须提供的三个端点**（由 `sdk.serve()` 封装，插件不用自己写 HTTP）：

| 端点 | 方法 | 说明 |
|---|---|---|
| `/health` | GET | 探活，返回 200 即视为就绪；不需要 token |
| `/invoke` | POST | 宿主调用插件能力，body `{id, method, params}`，返回 `{ok, data}` |
| `/event` | POST | 宿主事件推送（如 `config:changed`），插件可忽略 |

插件必须实现 `ping`（返回任意对象），宿主的自检用它确认插件活着。

**请求**（插件 → 宿主）：
```
POST /rpc HTTP/1.1
Content-Type: application/json
X-Plugin-Token: <token>

{"id": 1, "method": "list_plugins", "params": {}}
```

**响应**：
```json
{"id": 1, "ok": true, "data": { ... }}
{"id": 1, "ok": false, "error": "permission denied: api:write"}
```

- `X-Plugin-Token` 必须与进程注入的 token 匹配，否则 401。
- token → plugin_id → permissions 的映射在宿主内存里维护，不落盘。
- 仅监听回环，绑定端口时由 OS 分配（`bind("127.0.0.1:0")`）。

## 6. 权限表

| 权限 | 覆盖的 API | 敏感 |
|---|---|---|
| `api:basic` | `get_now`、`list_plugins`、`list_languages`、`read_language` | 否 |
| `api:read` | `check_paths`、`resolve_path`、`get_file_info`、`list_categories` | 否 |
| `config:self` | `plugin_get_config` / `plugin_set_config`（仅自身 `data/plugins/<id>.json`） | 否 |
| `api:window` | `plugin_open_window` / `plugin_close_window` | 否 |
| `api:scan` | `scan_directory` | 是 |
| `api:entries` | `plugin_add_entries`、`plugin_add_categories`、`plugin_add_provider_entries` | 是 |
| `api:launch` | `plugin_launch_entry`（仅限已存在条目，禁提权） | 是 |
| `api:cleanup` | `plugin_scan_garbage`（只读）、`plugin_clean_garbage`（宿主复查引用+白名单后移入回收站） | 是 |

敏感权限须在设置页勾选授予。授予记录存 `AppConfig.plugin_permissions: HashMap<String, Vec<String>>`。

**绝不暴露**：`save_*`（全量覆盖）、`launch_program`（裸，可执行任意程序 + 提权）、`set_autorun`、`init_data_dir`、`open_*_dir`、`fetch_favicon`（SSRF）、`copy_file_to_assets`、`parse_bookmarks`（v2 后由插件实现）。

## 7. 受控 API 清单

| method | 说明 | 需要的权限 |
|---|---|---|
| `get_now` | 当前时间 ISO 串 | `api:basic` |
| `list_plugins` | 插件列表（隐藏 `dir` 绝对路径） | `api:basic` |
| `list_languages` / `read_language` | 语言包只读 | `api:basic` |
| `check_paths` | 路径存在性（仅布尔） | `api:read` |
| `resolve_path` | 路径解析（白名单内） | `api:read` |
| `get_file_info` | 元数据（图标由宿主落盘） | `api:read` |
| `list_categories` | 分类只读列表（插件窗口选目标分类） | `api:read` |
| `plugin_get_config` / `plugin_set_config` | 插件私有配置 | `config:self` |
| `plugin_open_window` / `plugin_close_window` | 插件自绘窗口 | `api:window` |
| `scan_directory` | 递归扫描（开销大） | `api:scan` |
| `plugin_add_entries` | 追加条目（复用 import 逻辑） | `api:entries` |
| `plugin_add_provider_entries` | 追加平台条目：插件只交扫描结果（name/item_id/exe/launch_url/cover），宿主提取图标、落盘封面后写盘 | `api:entries` |
| `plugin_launch_entry` | 启动已有条目 | `api:launch` |
| `plugin_scan_garbage` | 未被引用的资源清单（相对路径/大小/目录），只读 | `api:cleanup` |
| `plugin_clean_garbage` | 把选中文件移入回收站；宿主重新扫描，只删仍是孤儿且在白名单内的 | `api:cleanup` |

所有文件类 API 做路径规范化 + 前缀白名单；返回统一包 `{ok, data, error}`。

## 8. 插件窗口

插件调用 `plugin_open_window` 后，宿主用 `WebviewWindowBuilder` 创建窗口，加载 `http://127.0.0.1:<网关端口>/plugin/<id>/<entry>`（由网关自身提供静态文件，页面与 `/rpc` 同源），并注入：

```js
window.__PLUGIN_TOKEN__ = '<token>';
window.__pluginInvoke = (method, params) =>
  fetch('<gateway>/rpc', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Plugin-Token': '<token>' },
    body: JSON.stringify({ id: ++seq, method, params })
  }).then(r => r.json());
```

窗口 capability 收紧：只给 `core:default` 中必要的项，权限靠网关按 token + manifest 校验，不靠注入桥裸转发（避免 Live2DBuddy 的 `core:default` 漏洞）。

主题 token 注入：宿主把当前皮肤/主题色 CSS 变量以 `<style>` 注入插件窗口，保证 4 套皮肤 / 7 主题色一致。

### 8.1 底栏快速启动区

宿主在底栏中间留了一块固定区域（菜单按钮右侧、视图切换左侧），渲染所有已启用插件通过 `manifest.quickLaunch` 注册的按钮：

- `action: "window"`：点击等价于「打开插件窗口」——插件未运行先拉起，窗口关闭时插件随之停止，不新增常驻进程。
- `action: "invoke"`：点击时临时拉起插件、调用一次 `method`，**无论成功失败都归还进程**（`ensure_started` + `stop_if_temporary`）。适合「新建便签」「立即清理」这类一次性动作；调用后会向主窗广播 `entries:changed`，让导入/写入立刻可见。
- 例外：插件若在这次调用里自己 `plugin_open_window` 开了窗口（建一条数据再弹窗这类），宿主检测到该窗口存在就不回收进程，改由关窗时回收——否则窗口会拿着已注销的 token。
- 插件没注册按钮就完全不占空间；一个插件都没注册时，底栏显示一条淡色引导，点击进设置。
- 启用/停用插件会广播 `plugins:changed`，底栏即时增删按钮，不需要重启宿主。

## 9. 配置存储

- 插件私有配置：`data/plugins/<id>.json`，由 `plugin_get_config` / `plugin_set_config` 读写。
- 权限授予：`AppConfig.plugin_permissions`（Rust `AppConfig` 必须显式声明，否则 `save_config` 反序列化时丢字段）。
- `disabled_plugins`：停用的插件 id 列表（字段名为历史沿用，语义不变）。

## 10. 生命周期与兼容

- 发现：扫描 `plugins/*/manifest.json`，有清单即为插件。
- 启停：设置页开关写 `disabled_plugins`；停用即 kill 插件进程。
- 运行时机：**随窗口启停** —— 打开插件窗口才拉起，关窗即停止；宿主启动不拉起任何插件。设置页只保留「打开窗口」，不再提供启动/停止按钮。
- 删除：删插件目录 + `data/plugins/<id>.json`。

## 11. 演进记录

1. 网关 + Python 模板 + 自检 → 2. 书签插件迁移（删内置 `bookmarks.rs`）→ 3. 配置 schema + 设置页 → 4. 插件窗口托管 → 5. 清理插件迁移（拆扫描/执行）→ 6. Steam 插件迁移（平台条目导入 API + 按 ID 查询）→ 7. 删除旧插件体系（`plugin_host.rs`、独立 exe 调度、目录认领扫描）→ 8. 底栏快速启动区（`manifest.quickLaunch`，`window` / `invoke` 两种动作）→ 9. 便签插件 `note`（便签存自身私有配置 `data/plugins/note.json`，不需要敏感权限；底栏只注册一个 `📝 便签` 开窗按钮）→ 10. 待办插件 `plan`（分组清单，按 due 自动归位到逾期/今天/本周/以后/未安排，勾选即完成）→ 11. 今日插件 `today`（九块内容分块加载、各块独立重试：贵金属走新浪行情、油价按省取页面、要闻走央视 JSONP、微博/抖音走各自热搜接口、天气走 MET Norway 逐小时、农历干支节气纯离线算、黄历与历史上的今天走站点 + 本地缓存；共用库 `_shared/lucide-paths.json` 由 `scripts/gen-plugin-icons.mjs` 从宿主已装的 `@lucide/vue` 生成，插件页图标与宿主一致）。
