# Steam 游戏插件

扫描本机 Steam 库里已安装的游戏，勾选后导入启动器。条目类型为 `provider`，
启动走 `steam://rungameid/<appid>`，由 Steam 客户端处理，不做破解也不注入。

## 文件

| 文件 | 作用 |
|---|---|
| `manifest.json` | 清单：权限、窗口、`provides: ["scan", "scan_item"]` |
| `main.py` | 入口，注册 `ping` / `scan` / `scan_item` / `steam.import` |
| `steamlib.py` | 纯逻辑：注册表定位、VDF/acf 解析、exe 启发、封面来源 |
| `sdk.py` | 宿主 SDK（调 `/rpc`、起 `/health` `/invoke` 服务） |
| `index.html` | 插件自绘窗口（扫描、勾选、选分类、导入） |
| `selftest.py` | 假 Steam 库自检，`python selftest.py` 应 21/21 通过 |

## 数据流

1. 窗口 `POST /invoke {method:"scan"}` → `steamlib.scan()` 读注册表与 acf；
2. 勾选后 `POST /invoke {method:"steam.import"}`，插件只把扫描结果整理成条目描述；
3. 插件调宿主 `plugin_add_provider_entries`，**图标提取与封面落盘由宿主完成**
   （复用启动器原有的导入流水线），插件不写 `data/`、不碰 `assets/`。

## 权限

- 非敏感：`api:basic`、`api:read`（读分类列表）、`config:self`（记默认分类）、`api:window`
- **敏感：`api:entries`** —— 首次使用前须在 设置 → 插件 → Steam 游戏 里勾选授予，
  否则导入会返回 `permission denied`，窗口会提示。

## 已知边界

- 只列「已安装」的游戏（有 `appmanifest_*.acf` 的），不含愿望单与未安装库。
- 主程序 exe 是启发式挑选（名字与安装目录匹配优先、深度浅优先），
  多候选时取第一个；启动始终走 `steam://`，所以选错 exe 也不影响启动。
- Steam 客户端自身的工具（Steamworks 运行库、Proton、Linux Runtime）已按 appid 过滤。
