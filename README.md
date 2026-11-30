# MyLauncher

> 绿色便携程序管理器 —— 把你的软件、游戏、网址、文件夹统统收进一个窗口，一键启动。

MyLauncher 是一款 Windows 桌面应用，帮你把散落在各个磁盘和目录下的程序、游戏、网址、文件夹、系统功能统一收录到一个界面中，按分类整理，双击即可启动。整个程序无需安装，拷贝即用。

- **仓库**：https://github.com/bangshuncom/AIWORKS-MyLauncher
- **镜像 / 开源主页**：https://cnb.cool/bangshun/MyLauncher
- **许可证**：MIT

## 功能特性

### 收录与启动

- **多类型收录** — 程序（exe）、网址、文件夹、文件、Windows 系统功能、UWP/APPX 应用
- **拖拽添加** — 直接把 exe 或快捷方式拖进窗口，自动识别名称与图标
- **文件夹扫描** — 指定目录递归扫描 exe，批量添加
- **书签导入** — 解析 Chrome / Edge 导出的书签 HTML，批量导入网址收藏
- **自动图标提取** — 程序/文件/文件夹提取 Windows 系统图标，网址抓取 favicon；图标统一用 Lucide 矢量图（离线可用）
- **快速启动区** — 底栏固定常用插件，最多 10 个；超过 6 个自动收起文字只显图标；右侧边缘把手可拉开插件抽屉查看全部

### 整理与展示

- **多级分类树** — 分类卡片化、可折叠、可拖拽排序与改层级，弹窗编辑
- **分类隐藏** — 任意层级可勾选「前台隐藏」；三击 LOGO 弹出关于窗口时临时解锁，重启恢复
- **5 种视图** — 图标网格 / 竖向卡片 / 横向卡片 / 表格列表 / 瀑布流，每个分类独立设置
- **多环境支持** — 同一程序在不同电脑配置不同绝对路径，相对/绝对路径互转，路径失效标红提醒
- **批量操作** — 批量删除、移动分类、转换路径模式、重新提取图标

### 插件系统（v2）

- 插件用 **Python 标准库**编写，放在程序目录 `plugins/` 下，新增能力不用改主程序
- 插件通过本地回环网关调用受控 API，权限可逐项授予；自带自绘窗口
- **开窗启动、关窗停止**，宿主进程意外退出时由 Job Object 自动回收插件进程
- 设置 → 插件：启用/停用、权限授予、Python 解释器路径（默认系统 PATH，可自定义）、快速启动开关、自检与日志
- 内置插件：Steam 游戏扫描、便签、待办、今日（贵金属/油价/要闻/热搜/天气/黄历/历史上的今天）、书签导入、资源清理

### 系统与外观

- **系统托盘** — 关窗隐藏到托盘，双击恢复；支持开机自启（可静默启动）
- **明暗主题** — 明亮 / 暗黑 / 跟随系统；多套界面风格与主题色
- **多语言** — 内置简体中文 / 繁体中文 / English，可自行扩展新语言
- **过期资源清理** — 删除条目后自动清理无人引用的图标和封面（移入回收站，可还原）

## 截图

| 明亮主题 | 暗黑主题 |
| --- | --- |
| ![明亮主题](截图/明.png) | ![暗黑主题](截图/暗.png) |

| 添加程序 | 项目编辑 | 分类管理 |
| --- | --- | --- |
| ![添加程序](截图/添加程序.png) | ![项目编辑](截图/项目编辑.png) | ![分类管理](截图/分类管理.png) |

<details>
<summary>更多截图（视图 / 扫描 / 设置等）</summary>

| 竖向卡片 | 横向卡片 | 表格列表 |
| --- | --- | --- |
| ![竖向卡片](截图/卡片1.png) | ![横向卡片](截图/卡片2.png) | ![表格列表](截图/表格列表.png) |

| 系统功能 | 文件和文件夹 | 文件夹扫描 |
| --- | --- | --- |
| ![系统功能](截图/可添加系统功能.png) | ![文件和文件夹](截图/可添加文件和文件夹.png) | ![文件夹扫描](截图/扫描.png) |

| 书签导入 | 多环境路径 | 设置 | 关于 |
| --- | --- | --- | --- |
| ![书签导入](截图/导入书签.png) | ![环境管理](截图/绝对路径环境管理.png) | ![设置](截图/设置.png) | ![关于](截图/关于.png) |

</details>

## 技术栈

| 层面 | 技术 |
| --- | --- |
| 桌面框架 | **Tauri v2** |
| 前端 | **Vue 3** + **TypeScript** + **Vite** |
| 后端 | **Rust**（2021 edition） |
| 图标 | **Lucide** 矢量图标（`AppIcon` 统一渲染，离线可用） |
| 插件 | **Python 3** 标准库（无第三方依赖） |
| 样式 | 纯 CSS（CSS 变量做主题/风格切换） |
| 状态管理 | Vue 3 内置 `reactive`（无第三方状态库） |

## 快速开始

### 环境准备

- [Node.js](https://nodejs.org/) 18+
- [Rust](https://www.rust-lang.org/tools/install)（stable，需 Windows C++ 工作负载）
- [Python 3](https://www.python.org/)（插件运行用；系统 PATH 中有即可，也可在设置里自定义路径）
- Windows 10/11（需要 WebView2，Win11 已内置）

### 开发运行

```bash
cd MyLauncher-src
npm install
npm run tauri dev
```

### 打包

```bash
cd MyLauncher-src
npm run tauri build
```

产物在 `src-tauri/target/release/`。

### 便携版组装

构建完成后把 exe 复制到运行目录，并确认这些子目录存在（首次部署时需要）：

```bash
cp MyLauncher-src/src-tauri/target/release/MyLauncher.exe MyLauncherPortable/
mkdir -p MyLauncherPortable/{data,assets/icons/{custom,extracted,builtin},assets/covers/{custom,thumbs},assets/temp}
```

### 插件部署

`plugins-src/` 下每个含 `manifest.json` 的目录，整体复制到 `MyLauncherPortable/plugins/<插件名>/`。`_` 开头的目录是模板与共用库，不部署。复制前建议先做一次语法检查：

```bash
python -m py_compile plugins-src/note/*.py
```

## 发布

两个发布脚本共用 `pack.mjs` 打包，因此两端产出的 zip 内容完全一致。版本号由 `MyLauncher-src/scripts/set-version.mjs` 在构建时写入 `tauri.conf.json`。

```bash
node scripts/release/index.mjs --dry    # 演练：只打包，不推送
node scripts/release/index.mjs          # 发布到 CNB
node scripts/release/github.mjs         # 发布到 GitHub Releases
```

两个脚本默认复用现有 exe；改了 Rust 或前端代码需要先重新构建。

### CNB 自动发布

CNB 的 CLI 凭据只有 `repo-code` 权限，直接写 Release 会被拒（403 `repo-release`）。
这里采用绕行方案：`scripts/release/` 先把 zip 作为 **commit 附件**上传，再推 tag；
`.cnb.yml` 监听 `tag_push`，由云端流水线创建 Release 并把附件转存过去。脚本按职责拆成六个模块：

| 模块 | 职责 |
| --- | --- |
| `index.mjs` | 流程编排（检查 / 构建 / 打包 / 推送 / 上传 / 打 tag） |
| `git.mjs` | Git 操作、CNB 凭据 helper、远程解析 |
| `assets.mjs` | commit 附件上传（预签名 URL → PUT → 确认） |
| `pack.mjs` | 便携版打包与 SHA256 校验 |
| `version.mjs` | 读取构建时写入的日期版本号 |
| `github.mjs` | 发布到 GitHub Releases（复用同一份打包产物） |

## 项目结构

```
.
├── MyLauncher-src/               # 主程序源码（Tauri v2 + Vue 3）
│   ├── src/                      # 前端
│   │   ├── App.vue               # 根组件（仅布局装配）
│   │   ├── api/                  # Tauri 命令封装
│   │   ├── store/                # 响应式状态（分类/条目/环境/设置/资源）
│   │   ├── components/           # 组件（nav / views / dialogs / settings / category 等）
│   │   ├── composables/          # 组合式函数（快速启动/抽屉/拖拽/对话框等）
│   │   ├── data/                 # 静态数据（Lucide 图标注册表、系统工具）
│   │   ├── i18n/                 # 多语言运行时
│   │   └── styles/               # 全局样式
│   └── src-tauri/                # Rust 后端
│       ├── lang/                 # 内置语言包（首启释放到程序目录 lang/）
│       └── src/
│           ├── plugin_v2/        # 插件系统：清单/进程托管/Job Object/本地网关/受控 API/窗口
│           ├── icon_names.rs     # 默认图标与历史 emoji → Lucide 迁移
│           ├── storage.rs / models.rs / defaults.rs
│           ├── icons*.rs / scan.rs / import.rs / launch.rs / autorun.rs
│           └── lang.rs / assets.rs / favicon.rs
├── plugins-src/                  # 插件源码（每插件一个目录，含 manifest.json）
│   ├── _shared/                  # 插件共用库（Lucide SVG 等）
│   ├── _template/                # 插件模板
│   ├── steam/ note/ plan/ today/ bookmark/ cleanup/
├── docs/
│   └── plugin-v2.md              # 插件开发契约文档
├── MyLauncherPortable/           # 便携版运行目录（含 data/ assets/ lang/ plugins/）
├── scripts/release/              # 发布脚本（六个模块，见上节）
├── .cnb.yml                      # CNB tag_push 流水线：建 Release + 转存附件
├── aiwork.md                     # 项目分析文档（面向 AI 复刻）
└── LICENSE                       # MIT
```

> 插件契约见 [`docs/plugin-v2.md`](docs/plugin-v2.md)。部署插件前建议先跑一次 Python 语法检查。

## 数据存储

所有数据以 JSON 保存在 exe 同目录的 `data/`，不依赖数据库：

```
data/
├── config.json          # 应用配置
├── categories.json      # 分类列表
├── entries.json         # 条目列表
├── environments.json    # 环境列表
└── plugins/<id>.json    # 各插件私有配置
```

图标与封面在 `assets/`，语言文件在 `lang/`（首次启动自动释放内置模板）。

## 新增界面语言

1. 打开程序目录 `lang/`（设置 → 外观 → 界面语言 → 打开语言文件夹）
2. 复制 `zh-CN.json`（权威 key 源），重命名为目标语言代码，如 `ja-JP.json`
3. 修改 `meta` 显示名，逐条翻译 `messages`
4. 设置 → 外观 → 界面语言 → 刷新列表 → 选择新语言

> key 规范 `域.组件.语义`（如 `dialog.entryEditor.saveBtn`）；缺失的 key 自动回退简体中文，设置页显示完成度百分比。

## 绿色便携

- 数据和资源都在 exe 同目录，不写 AppData、不写注册表（开机自启除外）
- 同盘符程序自动用相对路径（`..\..\`），整目录拷到 U 盘或另一台电脑即可用
- 换环境后路径失效会标红提醒

## 许可证

[MIT](LICENSE) © 2026 bangshun
