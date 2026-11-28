//! 插件系统 v2（Python 脚本 + 宿主 API 网关 + 插件自绘窗口）。
//!
//! 分层：
//! - `manifest`  清单结构与校验
//! - `discover`  扫描 plugins/*/manifest.json
//! - `protocol`  HTTP/JSON-RPC 报文
//! - `registry`  token → 插件 → 权限 的内存表
//! - `runtime`   进程托管（spawn / 探活 / 日志 / 停止 / 双向调用）
//! - `gateway`   宿主侧本地 HTTP 网关（插件 → 宿主）
//! - `api*`      受控原语（分发 / 文件 / 数据 / 配置）
//! - `provider`  平台类插件能力（平台列表 / 按 ID 查询 / 封面落盘）
//! - `quick`     底栏快速启动区按钮（插件 manifest 声明）
//! - `pyenv`     Python 环境探测与解释器路径配置
//! - `window`    插件自绘窗口与静态文件协议
//! - `comm`      Tauri 命令壳
//!
//! 契约见 docs/plugin-v2.md。

pub mod api;
pub mod api_assets;
pub mod api_config;
pub mod api_data;
pub mod api_fs;
pub mod comm;
pub mod discover;
pub mod gateway;
pub mod job;
pub mod manifest;
pub mod protocol;
pub mod provider;
pub mod pyenv;
pub mod quick;
pub mod registry;
pub mod runtime;
pub mod window;

/// 宿主启动：只开网关，**不拉起任何插件**。
///
/// 插件是「用时才起」的：打开插件窗口时由 `window::open` 拉起，
/// 窗口关闭时停止（见 `window.rs` 的 Destroyed 分支）。
/// 这样宿主常驻时后台不会有一排 Python 进程。
pub fn boot(app: tauri::AppHandle) {
    match gateway::start(app) {
        Ok(port) => log_line(&format!("插件网关已启动: 127.0.0.1:{}", port)),
        Err(e) => log_line(&format!("插件网关启动失败: {}", e)),
    }
}

/// 宿主退出：回收仍在运行的插件进程（兜底还有作业对象，见 `job.rs`）。
pub fn shutdown() {
    runtime::stop_all();
}

fn log_line(msg: &str) {
    eprintln!("[plugin-v2] {}", msg);
}
