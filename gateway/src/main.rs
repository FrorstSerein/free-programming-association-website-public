use std::{
    collections::HashMap,
    env,
    error::Error,
    net::{IpAddr, SocketAddr},
    sync::{Arc, Mutex},
    time::{Duration, Instant},
};

use axum::{
    Router,
    body::{Body, Bytes, to_bytes},
    extract::{ConnectInfo, Request, State},
    http::{HeaderMap, HeaderName, HeaderValue, Method, StatusCode, Uri, header},
    response::Response,
};
use http_body_util::{BodyExt, Full, LengthLimitError};
use hyper_util::{
    client::legacy::{Client, connect::HttpConnector},
    rt::TokioExecutor,
};
use percent_encoding::percent_decode_str;
use tokio::{net::TcpListener, time::timeout};

// Python association.REQUEST_LIMIT includes base64 and JSON metadata.
const REQUEST_LIMIT: usize = 11_250_348;
const UPLOAD_TIMEOUT: Duration = Duration::from_secs(15);
const UPSTREAM_TIMEOUT: Duration = Duration::from_secs(20);
const AUTH_WINDOW: Duration = Duration::from_secs(60);
const MAX_AUTH_BUCKETS: usize = 10_000;
const CLIENT_IP_HEADER: &str = "x-association-client-ip";

struct Gateway {
    upstream: SocketAddr,
    trusted_proxy: Option<IpAddr>,
    client: Client<HttpConnector, Full<Bytes>>,
    rate_limiter: Mutex<RateLimiter>,
}

#[derive(Clone, Copy, Eq, Hash, PartialEq)]
enum AuthRoute {
    Login,
    Register,
}

impl AuthRoute {
    fn from_request(method: &Method, path: &str) -> Option<Self> {
        if method != Method::POST {
            return None;
        }
        // Match the Python application's leading slash and percent-decoding rules.
        let decoded = percent_decode_str(path.trim_start_matches('/')).decode_utf8_lossy();
        match decoded.as_ref() {
            "api/login" => Some(Self::Login),
            "api/register" => Some(Self::Register),
            _ => None,
        }
    }

    fn limit(self) -> u32 {
        match self {
            Self::Login => 8,
            Self::Register => 4,
        }
    }
}

struct Bucket {
    start: Instant,
    used: u32,
}

struct RateLimiter {
    buckets: HashMap<(IpAddr, AuthRoute), Bucket>,
    last_cleanup: Instant,
}

impl RateLimiter {
    fn allow(&mut self, address: IpAddr, route: AuthRoute) -> Result<(), u64> {
        let now = Instant::now();
        if now.duration_since(self.last_cleanup) >= AUTH_WINDOW {
            self.buckets
                .retain(|_, bucket| now.duration_since(bucket.start) < AUTH_WINDOW);
            self.last_cleanup = now;
        }

        let key = (address, route);
        if self.buckets.len() >= MAX_AUTH_BUCKETS && !self.buckets.contains_key(&key) {
            return Err(AUTH_WINDOW.as_secs());
        }
        let bucket = self.buckets.entry(key).or_insert(Bucket {
            start: now,
            used: 0,
        });
        let elapsed = now.duration_since(bucket.start);
        if elapsed >= AUTH_WINDOW {
            bucket.start = now;
            bucket.used = 0;
        }
        if bucket.used >= route.limit() {
            return Err((AUTH_WINDOW - elapsed).as_secs() + 1);
        }
        bucket.used += 1;
        Ok(())
    }
}

fn client_address(peer: IpAddr, headers: &HeaderMap, trusted_proxy: Option<IpAddr>) -> IpAddr {
    if trusted_proxy == Some(peer) {
        let mut forwarded = headers.get_all(CLIENT_IP_HEADER).iter();
        if let (Some(value), None) = (forwarded.next(), forwarded.next()) {
            if let Some(address) = value.to_str().ok().and_then(|value| value.parse().ok()) {
                let address: IpAddr = address;
                return address.to_canonical();
            }
        }
    }
    peer.to_canonical()
}

fn strip_forwarding_and_hop_headers(headers: &mut HeaderMap) {
    let connection_headers: Vec<_> = headers
        .get_all(header::CONNECTION)
        .iter()
        .filter_map(|value| value.to_str().ok())
        .flat_map(|value| value.split(','))
        .filter_map(|name| HeaderName::from_bytes(name.trim().as_bytes()).ok())
        .collect();
    for name in connection_headers {
        headers.remove(name);
    }
    for name in [
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "proxy-connection",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
        "forwarded",
        "x-real-ip",
        CLIENT_IP_HEADER,
    ] {
        headers.remove(name);
    }
    let forwarded: Vec<_> = headers
        .keys()
        .filter(|name| name.as_str().starts_with("x-forwarded-"))
        .cloned()
        .collect();
    for name in forwarded {
        headers.remove(name);
    }
}

fn error_response(status: StatusCode, message: &'static str) -> Response {
    Response::builder()
        .status(status)
        .header(header::CONTENT_TYPE, "application/json; charset=utf-8")
        .header(header::CACHE_CONTROL, "no-store")
        .header("x-content-type-options", "nosniff")
        .body(Body::from(format!("{{\"error\":\"{message}\"}}")))
        .expect("static response headers")
}

async fn proxy(
    State(state): State<Arc<Gateway>>,
    ConnectInfo(peer): ConnectInfo<SocketAddr>,
    request: Request,
) -> Response {
    let (mut request, body) = request.into_parts();
    if let Some(route) = AuthRoute::from_request(&request.method, request.uri.path()) {
        let address = client_address(peer.ip(), &request.headers, state.trusted_proxy);
        let mut limiter = state.rate_limiter.lock().expect("rate limiter mutex");
        if let Err(seconds) = limiter.allow(address, route) {
            let mut response = error_response(StatusCode::TOO_MANY_REQUESTS, "操作过于频繁，请稍后再试。");
            response
                .headers_mut()
                .insert(header::RETRY_AFTER, HeaderValue::from(seconds));
            return response;
        }
    }
    if request
        .headers
        .get(header::CONTENT_LENGTH)
        .and_then(|value| value.to_str().ok())
        .and_then(|value| value.parse::<u64>().ok())
        .is_some_and(|size| size > REQUEST_LIMIT as u64)
    {
        return error_response(StatusCode::PAYLOAD_TOO_LARGE, "上传文件太大。");
    }

    let payload = match timeout(UPLOAD_TIMEOUT, to_bytes(body, REQUEST_LIMIT)).await {
        Ok(Ok(payload)) => payload,
        Ok(Err(error)) if error.source().is_some_and(|source| source.is::<LengthLimitError>()) => {
            return error_response(StatusCode::PAYLOAD_TOO_LARGE, "上传文件太大。");
        }
        Ok(Err(_)) => return error_response(StatusCode::BAD_REQUEST, "无法读取请求内容。"),
        Err(_) => return error_response(StatusCode::GATEWAY_TIMEOUT, "上传超时，请重试。"),
    };
    let target = request.uri.path_and_query().map_or("/", |part| part.as_str());
    let Ok(uri) = Uri::builder()
        .scheme("http")
        .authority(state.upstream.to_string())
        .path_and_query(target)
        .build()
    else {
        return error_response(StatusCode::BAD_REQUEST, "请求地址无效。");
    };
    request.uri = uri;
    strip_forwarding_and_hop_headers(&mut request.headers);
    request.headers.remove(header::EXPECT);
    request.headers.remove(header::CONTENT_LENGTH);
    let outbound = Request::from_parts(request, Full::new(payload));

    let relay = async {
        let response = state.client.request(outbound).await?;
        let (mut head, body) = response.into_parts();
        let payload = body.collect().await?.to_bytes();
        strip_forwarding_and_hop_headers(&mut head.headers);
        Ok::<_, Box<dyn Error + Send + Sync>>(Response::from_parts(head, Body::from(payload)))
    };
    match timeout(UPSTREAM_TIMEOUT, relay).await {
        Ok(Ok(response)) => response,
        Ok(Err(error)) => {
            eprintln!("Upstream request failed: {error}");
            error_response(StatusCode::BAD_GATEWAY, "服务暂时不可用，请稍后重试。")
        }
        Err(_) => error_response(StatusCode::GATEWAY_TIMEOUT, "服务响应超时，请重试。"),
    }
}

fn loopback_socket(name: &str, default: &str) -> Result<SocketAddr, Box<dyn Error>> {
    let address: SocketAddr = env::var(name).unwrap_or_else(|_| default.to_owned()).parse()?;
    if !address.ip().is_loopback() || address.port() == 0 {
        return Err(format!("{name} requires an explicit loopback address and port").into());
    }
    Ok(address)
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn Error>> {
    let listen = loopback_socket("ASSOCIATION_GATEWAY_LISTEN", "127.0.0.1:8871")?;
    let upstream = loopback_socket("ASSOCIATION_UPSTREAM", "127.0.0.1:8870")?;
    if listen == upstream {
        return Err("Gateway and upstream addresses must differ".into());
    }
    let trusted_proxy = env::var("ASSOCIATION_TRUSTED_PROXY")
        .ok()
        .map(|value| value.parse::<IpAddr>())
        .transpose()?;
    if trusted_proxy.is_some_and(|address| !address.is_loopback()) {
        return Err("ASSOCIATION_TRUSTED_PROXY must be a loopback address".into());
    }
    let state = Arc::new(Gateway {
        upstream,
        trusted_proxy,
        client: Client::builder(TokioExecutor::new()).build_http(),
        rate_limiter: Mutex::new(RateLimiter {
            buckets: HashMap::new(),
            last_cleanup: Instant::now(),
        }),
    });
    let app = Router::new().fallback(proxy).with_state(state);
    let listener = TcpListener::bind(listen).await?;
    println!("Association gateway listening on {listen}");
    axum::serve(listener, app.into_make_service_with_connect_info::<SocketAddr>()).await?;
    Ok(())
}
