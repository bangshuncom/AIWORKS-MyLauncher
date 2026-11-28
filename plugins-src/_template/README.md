# 插件模板

复制整个目录并改成你的插件 id（小写字母开头，只含字母/数字/连字符，如 `my-plugin`），然后：

1. `manifest.json` 里改 `id`、`name`、`description`、`permissions`。
2. `main.py` 里加你的 `handle_xxx` 并注册到 `sdk.serve({...})`。
3. `settings` 里声明配置项，宿主设置页会渲染成表单，值存 `data/plugins/<id>.json`。

## 文件

| 文件 | 作用 |
|---|---|
| `manifest.json` | 清单：id、启动命令、权限、设置项、窗口、底栏按钮 |
| `main.py` | 业务入口，导出 handlers |
| `sdk.py` | 宿主 SDK：`host()` 调宿主、`serve()` 起服务 |
| `index.html` | 可选，插件自绘窗口（`window.enabled=true` 时生效） |

## 约定

- 必须实现 `ping`，宿主自检用它判断插件是否活着。
- 方法名建议加前缀：`bookmark.parse`、`cleanup.analyze`。
- 插件不常驻：打开插件窗口时由宿主拉起，关闭窗口即停止；宿主启动时不会拉起。一次性调用（自检、按 ID 查询）也是用完即停，所以别在启动时做很重的初始化。
- 不要自己 daemon 化；宿主会 kill 进程，宿主异常退出时还有作业对象兜底。
- 日志写 stdout/stderr，宿主会收集最近 300 行。
- 只监听宿主动态分配的端口（`MYLAUNCHER_PLUGIN_PORT`），不要改端口。
- 不要自己 spawn 前台窗口程序，需要界面就声明 `window` 并写 `index.html`。

## 底栏快速启动按钮（可选）

`manifest.quickLaunch` 声明后，按钮会出现在主窗口底栏中间，点一下即用。不声明就完全不出现。

```json
"quickLaunch": [
  { "id": "open",  "label": "打开示例", "icon": "Puzzle", "action": "window", "order": 10 },
  { "id": "quick", "label": "一键处理", "icon": "Zap", "action": "invoke", "method": "hello.quick" }
]
```

- `action: "window"` 需要 `window.enabled=true`，点击等于打开插件窗口（拉起插件 → 关窗即停）。
- `action: "invoke"` 会临时拉起插件调一次 `method`，**用完自动停止进程**，适合一次性动作；参数走 `params`。
- `label` ≤12 字、`icon` 用 emoji 或单字符、单插件最多 8 个按钮。写错的按钮会被静默忽略，不会连带插件失效。

## 调试

```bash
# 宿主会自动注入环境变量，单独跑没有网关，只能验证语法
python -m py_compile main.py
```

改完插件不需要重编译主程序：停用再启用（或重启 MyLauncher）即可。
