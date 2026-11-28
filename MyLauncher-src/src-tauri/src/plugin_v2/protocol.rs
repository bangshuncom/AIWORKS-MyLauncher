//! JSON-RPC over HTTP 的报文结构、极简 HTTP 解析与响应序列化。
//! 零新增依赖，只用 std::net。

use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Deserialize)]
pub struct RpcRequest {
    pub id: serde_json::Value,
    pub method: String,
    #[serde(default)]
    pub params: serde_json::Value,
}

#[derive(Debug, Clone, Serialize)]
pub struct RpcResponse {
    pub id: serde_json::Value,
    pub ok: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub data: Option<serde_json::Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
}

impl RpcResponse {
    pub fn success(id: serde_json::Value, data: serde_json::Value) -> Self {
        RpcResponse { id, ok: true, data: Some(data), error: None }
    }
    pub fn failure(id: serde_json::Value, msg: impl Into<String>) -> Self {
        RpcResponse { id, ok: false, data: None, error: Some(msg.into()) }
    }
}

/// 从原始 HTTP 请求头里提取 method/path/header（body 由调用方按字节保留）。
#[derive(Debug)]
pub struct HttpRequest {
    pub method: String,
    pub path: String,
    pub headers: Vec<(String, String)>,
}

impl HttpRequest {
    pub fn header(&self, name: &str) -> Option<&str> {
        self.headers.iter()
            .find(|(k, _)| k.eq_ignore_ascii_case(name))
            .map(|(_, v)| v.as_str())
    }
}

/// 只解析请求行 + 头部；body 不在这里处理，避免二进制文件被 UTF-8 转换破坏。
pub fn parse_head(head: &str) -> Result<HttpRequest, String> {
    let mut lines = head.split("\r\n");
    let first = lines.next().ok_or("HTTP 请求行为空")?;
    let mut parts = first.split_whitespace();
    let method = parts.next().unwrap_or("").to_string();
    let path = parts.next().unwrap_or("").to_string();
    if method.is_empty() || path.is_empty() {
        return Err("HTTP 请求行格式错误".to_string());
    }
    let mut headers = Vec::new();
    for line in lines {
        if let Some((k, v)) = line.split_once(':') {
            headers.push((k.trim().to_string(), v.trim().to_string()));
        }
    }
    Ok(HttpRequest { method, path, headers })
}

/// 构造 HTTP 响应（带 CORS 头，便于插件窗口页面跨域调用）。
/// 204 不带 body——带 body 的 204 会被浏览器判为非法响应。
pub fn http_response(status: &str, body: &str) -> String {
    if status.starts_with("204") {
        return format!(
            "HTTP/1.1 {status}\r\nAccess-Control-Allow-Origin: *\r\nAccess-Control-Allow-Headers: Content-Type, X-Plugin-Token\r\nAccess-Control-Allow-Methods: POST, GET, OPTIONS\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
        );
    }
    format!(
        "HTTP/1.1 {status}\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: {}\r\nAccess-Control-Allow-Origin: *\r\nAccess-Control-Allow-Headers: Content-Type, X-Plugin-Token\r\nAccess-Control-Allow-Methods: POST, GET, OPTIONS\r\nConnection: close\r\n\r\n{body}",
        body.as_bytes().len()
    )
}

/// 静态文件响应（插件窗口页面）：按字节输出，不经过字符串转换。
pub fn file_response(status: &str, mime: &str, body: &[u8]) -> Vec<u8> {
    let head = format!(
        "HTTP/1.1 {status}\r\nContent-Type: {mime}\r\nContent-Length: {}\r\nCache-Control: no-store\r\nAccess-Control-Allow-Origin: *\r\nConnection: close\r\n\r\n",
        body.len()
    );
    let mut out = head.into_bytes();
    out.extend_from_slice(body);
    out
}
