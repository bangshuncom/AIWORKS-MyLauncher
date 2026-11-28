//! 宿主侧本地 HTTP 网关：只监听回环，按 token 校验插件身份并分发受控 API。
//! 纯 `std::net`，不引入 async 运行时。

use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::sync::OnceLock;
use std::time::Duration;
use std::io::ErrorKind;

use serde_json::json;
use tauri::AppHandle;

use crate::plugin_v2::api;
use crate::plugin_v2::protocol::{self, RpcRequest, RpcResponse};
use crate::plugin_v2::registry;

const MAX_HEAD_BYTES: usize = 64 * 1024;
const MAX_BODY_BYTES: usize = 16 * 1024 * 1024;

static PORT: OnceLock<u16> = OnceLock::new();

/// 网关地址（spawn 插件时注入；未启动时为空串，插件会立即失败并给出明确日志）。
pub fn url() -> String {
    match PORT.get() {
        Some(p) => format!("http://127.0.0.1:{}", p),
        None => String::new(),
    }
}

pub fn port() -> Option<u16> {
    PORT.get().copied()
}

/// 启动网关（幂等）。返回实际监听端口。
pub fn start(app: AppHandle) -> Result<u16, String> {
    if let Some(p) = PORT.get() {
        return Ok(*p);
    }
    let listener = TcpListener::bind("127.0.0.1:0")
        .map_err(|e| format!("插件网关监听失败: {}", e))?;
    let port = listener
        .local_addr()
        .map_err(|e| format!("读取网关端口失败: {}", e))?
        .port();
    let _ = PORT.set(port);

    std::thread::spawn(move || {
        for stream in listener.incoming().flatten() {
            let app = app.clone();
            // 每连接一线程：插件数量与请求频率都很低，不必上线程池
            std::thread::spawn(move || {
                let _ = serve(app, stream);
            });
        }
    });
    Ok(port)
}

fn serve(app: AppHandle, mut stream: TcpStream) -> std::io::Result<()> {
    let _ = stream.set_read_timeout(Some(Duration::from_secs(10)));
    let _ = stream.set_write_timeout(Some(Duration::from_secs(10)));

    let raw = match read_raw(&mut stream) {
        Ok(r) => r,
        Err(e) => {
            let body = json!({ "ok": false, "error": e }).to_string();
            return stream.write_all(protocol::http_response("400 Bad Request", &body).as_bytes());
        }
    };
    if raw.is_empty() {
        return Ok(());
    }

    // 头部按文本解析，body 保留原始字节（静态文件可能含非 UTF-8 内容）
    let sep = find_sub(&raw, b"\r\n\r\n").unwrap_or(raw.len());
    let head = String::from_utf8_lossy(&raw[..sep]).to_string();
    let body_start = (sep + 4).min(raw.len());
    let body = &raw[body_start..];

    let req = match protocol::parse_head(&head) {
        Ok(r) => r,
        Err(e) => {
            let msg = json!({ "ok": false, "error": e }).to_string();
            return stream.write_all(protocol::http_response("400 Bad Request", &msg).as_bytes());
        }
    };

    // 浏览器预检（插件自绘窗口会跨域调用）
    if req.method == "OPTIONS" {
        return stream.write_all(protocol::http_response("204 No Content", "{}").as_bytes());
    }
    // 插件窗口页面：GET /plugin/<id>/<文件>
    if req.method == "GET" {
        return serve_static(&req.path, &mut stream);
    }
    if req.method != "POST" {
        let msg = json!({ "ok": false, "error": "仅支持 POST" }).to_string();
        return stream.write_all(protocol::http_response("405 Method Not Allowed", &msg).as_bytes());
    }

    let (status, resp) = handle(app, &req, body);
    stream.write_all(protocol::http_response(status, &resp).as_bytes())
}

/// 静态文件：把 `/plugin/<id>/<path>` 映射到插件目录，越界一律 404。
fn serve_static(path: &str, stream: &mut TcpStream) -> std::io::Result<()> {
    let clean = path.split('?').next().unwrap_or(path);
    let rest = match clean.strip_prefix("/plugin/") {
        Some(r) => r,
        None => {
            return stream.write_all(&protocol::file_response(
                "404 Not Found", "text/plain; charset=utf-8", b"not found"))
        }
    };
    let (id, rel) = match rest.split_once('/') {
        Some((id, rel)) => (id, rel),
        None => (rest, "index.html"),
    };
    let rel = if rel.is_empty() { "index.html" } else { rel };
    match crate::plugin_v2::window::read_static(id, rel) {
        Ok((mime, bytes)) => {
            stream.write_all(&protocol::file_response("200 OK", mime, &bytes))
        }
        Err(_) => stream.write_all(&protocol::file_response(
            "404 Not Found", "text/plain; charset=utf-8", b"not found")),
    }
}

/// 处理一次 RPC 请求，返回 (状态行, JSON 响应体)。
fn handle(app: AppHandle, req: &protocol::HttpRequest, body: &[u8]) -> (&'static str, String) {
    let app = &app;
    if req.path != "/rpc" {
        return ("404 Not Found", json!({ "ok": false, "error": "未知端点" }).to_string());
    }

    let token = match req.header("X-Plugin-Token") {
        Some(t) => t.to_string(),
        None => return ("401 Unauthorized", unauth("缺少 X-Plugin-Token")),
    };
    let entry = {
        let reg = match registry::registry().lock() {
            Ok(r) => r,
            Err(_) => return ("500 Internal Server Error", json!({ "ok": false, "error": "注册表锁定失败" }).to_string()),
        };
        match reg.get_by_token(&token) {
            Some(e) => e.clone(),
            None => return ("401 Unauthorized", unauth("token 无效或插件未启动")),
        }
    };

    let parsed: RpcRequest = match serde_json::from_slice(body) {
        Ok(r) => r,
        Err(e) => {
            let body = RpcResponse::failure(json!(null), format!("请求格式错误: {}", e));
            return ("400 Bad Request", serde_json::to_string(&body).unwrap_or_default());
        }
    };

    let result = api::dispatch(app, &entry, &parsed.method, parsed.params.clone());
    let body = match result {
        Ok(data) => RpcResponse::success(parsed.id, data),
        Err(e) => RpcResponse::failure(parsed.id, e),
    };
    ("200 OK", serde_json::to_string(&body).unwrap_or_default())
}

fn unauth(msg: &str) -> String {
    json!({ "ok": false, "error": msg }).to_string()
}

/// 读一个完整 HTTP 请求（头部 + Content-Length 指定长度的 body），按原始字节返回。
fn read_raw(stream: &mut TcpStream) -> Result<Vec<u8>, String> {
    let mut buf: Vec<u8> = Vec::new();
    let mut chunk = [0u8; 8192];

    let head_end = loop {
        if let Some(pos) = find_sub(&buf, b"\r\n\r\n") {
            break pos;
        }
        if buf.len() > MAX_HEAD_BYTES {
            return Err("请求头过大".to_string());
        }
        match stream.read(&mut chunk) {
            Ok(0) => break usize::MAX,
            Ok(n) => buf.extend_from_slice(&chunk[..n]),
            Err(e) if e.kind() == ErrorKind::WouldBlock || e.kind() == ErrorKind::TimedOut => {
                return Err("读取请求超时".to_string())
            }
            Err(e) => return Err(format!("读取请求失败: {}", e)),
        }
    };
    if head_end == usize::MAX {
        return Ok(Vec::new()); // 空连接
    }

    let head = String::from_utf8_lossy(&buf[..head_end]).to_string();
    let content_len = head
        .lines()
        .find_map(|l| {
            let (k, v) = l.split_once(':')?;
            if k.eq_ignore_ascii_case("content-length") {
                v.trim().parse::<usize>().ok()
            } else {
                None
            }
        })
        .unwrap_or(0);
    if content_len > MAX_BODY_BYTES {
        return Err("请求体过大".to_string());
    }

    let body_start = head_end + 4;
    while buf.len() < body_start + content_len {
        match stream.read(&mut chunk) {
            Ok(0) => break,
            Ok(n) => buf.extend_from_slice(&chunk[..n]),
            Err(_) => break,
        }
    }
    Ok(buf)
}

fn find_sub(haystack: &[u8], needle: &[u8]) -> Option<usize> {
    haystack.windows(needle.len()).position(|w| w == needle)
}
