//! 局域网内的其他设备要先提交访问码，才能使用网页界面。
//!
//! 来自本机的请求不用访问码：桌面窗口、远程控制的 SSH 隧道和 src/remote/host.py 都从本机连接。
//! 访问码保存在用户文件夹里，不放进 config，因为导出日志时会打包整个 config。

use std::net::SocketAddr;
use std::path::{Path, PathBuf};
use std::sync::{LazyLock, OnceLock};

use axum::{
    extract::{ConnectInfo, Extension, Request, State},
    http::{header, HeaderMap, StatusCode},
    middleware::Next,
    response::{Html, IntoResponse, Response},
    routing::{get, post},
    Json, Router,
};
use tokio::sync::watch;

/// 提交访问码的地址，只有它不检查访问码
const SIGN_IN: &str = "/api/access";
const COOKIE: &str = "maadna-access";
/// 浏览器最多保存 400 天
const COOKIE_AGE: u32 = 400 * 24 * 60 * 60;
/// 没有容易和数字混淆的 I、L、O，也没有 U。正好 32 个，随机字节取余后仍然均匀
const LETTERS: &[u8; 32] = b"0123456789ABCDEFGHJKMNPQRSTVWXYZ";
const LENGTH: usize = 12;

pub static ACCESS: LazyLock<Access> = LazyLock::new(|| {
    let home = std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" });
    Access::new(home.map(|home| Path::new(&home).join(".config/MaaDNA/web-access")))
});

pub struct Access {
    file: Option<PathBuf>,
    code: OnceLock<watch::Sender<String>>,
}

impl Access {
    fn new(file: Option<PathBuf>) -> Self {
        Self {
            file,
            code: OnceLock::new(),
        }
    }

    fn sender(&self) -> &watch::Sender<String> {
        self.code.get_or_init(|| {
            let saved = self
                .file
                .as_ref()
                .and_then(|file| std::fs::read_to_string(file).ok())
                .and_then(|text| tidy(&text));
            let code = saved.unwrap_or_else(|| {
                let code = random_code();
                if let Err(e) = self.save(&code) {
                    log::warn!("Web access code not saved, it changes on restart: {e}");
                }
                code
            });
            watch::Sender::new(code)
        })
    }

    pub fn code(&self) -> String {
        self.sender().borrow().clone()
    }

    /// 换一个访问码，并断开用旧访问码登录的设备
    pub fn reset(&self) -> Result<(), String> {
        let mut saved = Ok(());
        self.sender().send_if_modified(|code| {
            let fresh = random_code();
            saved = self.save(&fresh);
            if saved.is_ok() {
                *code = fresh;
            }
            saved.is_ok()
        });
        saved.map_err(|e| e.to_string())
    }

    fn save(&self, code: &str) -> std::io::Result<()> {
        use std::io::Write;

        let file = self.file.as_ref().ok_or(std::io::ErrorKind::NotFound)?;
        let folder = file.parent().ok_or(std::io::ErrorKind::NotFound)?;
        std::fs::create_dir_all(folder)?;
        // Mac 和 Linux 上，临时文件只有当前用户能读。Windows 上用户文件夹本来就是这样
        let mut half = tempfile::NamedTempFile::new_in(folder)?;
        half.write_all(code.as_bytes())?;
        half.persist(file)?;
        Ok(())
    }
}

fn random_code() -> String {
    let mut bytes = [0u8; LENGTH];
    getrandom::fill(&mut bytes).expect("system random source");
    bytes
        .iter()
        .map(|b| LETTERS[usize::from(b % 32)] as char)
        .collect()
}

/// 用户输入的访问码可能有小写字母、空格和横线，也可能把 0 和 1 看成字母
fn tidy(typed: &str) -> Option<String> {
    let code: String = typed
        .chars()
        .filter(|c| !c.is_whitespace() && *c != '-')
        .map(|c| match c.to_ascii_uppercase() {
            'O' => '0',
            'I' | 'L' => '1',
            other => other,
        })
        .collect();
    let known = |c: char| c.is_ascii() && LETTERS.contains(&(c as u8));
    (code.len() == LENGTH && code.chars().all(known)).then_some(code)
}

/// 用时不随猜对的位数变化
fn same(a: &str, b: &str) -> bool {
    a.len() == b.len()
        && a.bytes()
            .zip(b.bytes())
            .fold(0, |all, (a, b)| all | (a ^ b))
            == 0
}

/// 请求来自哪里。Device 带着登录时的访问码，访问码更换后要断开
#[derive(Clone)]
pub enum Caller {
    Local,
    Device(watch::Receiver<String>),
}

impl Caller {
    /// 一直等到这个设备需要重新登录
    pub async fn signed_out(&mut self) {
        match self {
            Caller::Local => std::future::pending().await,
            Caller::Device(code) => {
                let _ = code.changed().await;
            }
        }
    }
}

/// 本机上的反向代理也从本机连接，但转发的是别的设备的请求
fn from_this_computer(peer: SocketAddr, headers: &HeaderMap) -> bool {
    peer.ip().to_canonical().is_loopback()
        && !headers.contains_key("x-forwarded-for")
        && !headers.contains_key(header::FORWARDED)
}

fn signed_in(headers: &HeaderMap, code: &str) -> bool {
    headers
        .get_all(header::COOKIE)
        .iter()
        .filter_map(|line| line.to_str().ok())
        .flat_map(|line| line.split(';'))
        .filter_map(|pair| pair.trim().split_once('='))
        .any(|(name, value)| name == COOKIE && same(value, code))
}

async fn check(
    State(access): State<&'static Access>,
    ConnectInfo(peer): ConnectInfo<SocketAddr>,
    mut request: Request,
    next: Next,
) -> Response {
    let path = request.uri().path();
    // 界面不从网页启动预任务，而这个请求可以运行任意程序
    if path.starts_with("/api/maa/instances/") && path.ends_with("/pretask") {
        return StatusCode::FORBIDDEN.into_response();
    }
    let caller = if from_this_computer(peer, request.headers()) {
        Caller::Local
    } else {
        // 先订阅再检查，检查以后才更换的也能知道
        let code = access.sender().subscribe();
        let known = signed_in(request.headers(), &code.borrow());
        if !known && path != SIGN_IN {
            let refused = if path.starts_with("/api/") {
                "access code required".into_response()
            } else {
                Html(include_str!("web_access.html")).into_response()
            };
            let no_store = [(header::CACHE_CONTROL, "no-store")];
            return (StatusCode::UNAUTHORIZED, no_store, refused).into_response();
        }
        Caller::Device(code)
    };
    request.extensions_mut().insert(caller);
    next.run(request).await
}

#[derive(serde::Deserialize)]
struct SignIn {
    code: String,
}

/// POST /api/access
async fn sign_in(
    State(access): State<&'static Access>,
    Json(typed): Json<SignIn>,
) -> impl IntoResponse {
    let code = access.code();
    if !tidy(&typed.code).is_some_and(|typed| same(&typed, &code)) {
        return StatusCode::FORBIDDEN.into_response();
    }
    let cookie = format!("{COOKIE}={code}; Path=/; Max-Age={COOKIE_AGE}; HttpOnly; SameSite=Lax");
    (StatusCode::NO_CONTENT, [(header::SET_COOKIE, cookie)]).into_response()
}

/// 设置页面显示的内容
#[derive(serde::Serialize)]
pub struct Shown {
    code: String,
    /// 打开后不用输入访问码。访问码在 # 后面，浏览器不会把它发给服务器
    link: Option<String>,
}

fn shown(access: &Access) -> Shown {
    let code = access
        .code()
        .as_bytes()
        .chunks(4)
        .map(|part| String::from_utf8_lossy(part).into_owned())
        .collect::<Vec<_>>()
        .join("-");
    let port = crate::web_server::get_actual_port();
    let link = crate::web_server::get_local_ip()
        .filter(|_| port != 0)
        .map(|ip| format!("http://{ip}:{port}/#code={code}"));
    Shown { code, link }
}

/// GET /api/access/code：只告诉本机，远程控制时的设置页面也算本机
async fn show_code(
    State(access): State<&'static Access>,
    Extension(caller): Extension<Caller>,
) -> impl IntoResponse {
    match caller {
        Caller::Local => Json(shown(access)).into_response(),
        Caller::Device(_) => StatusCode::FORBIDDEN.into_response(),
    }
}

/// POST /api/access/reset
async fn reset_code(
    State(access): State<&'static Access>,
    Extension(caller): Extension<Caller>,
) -> impl IntoResponse {
    if !matches!(caller, Caller::Local) {
        return StatusCode::FORBIDDEN.into_response();
    }
    match access.reset() {
        Ok(()) => Json(shown(access)).into_response(),
        Err(e) => (StatusCode::INTERNAL_SERVER_ERROR, e).into_response(),
    }
}

#[tauri::command(async)]
pub fn web_access_code() -> Shown {
    shown(&ACCESS)
}

#[tauri::command(async)]
pub fn web_access_reset() -> Result<Shown, String> {
    ACCESS.reset()?;
    Ok(shown(&ACCESS))
}

/// 给整个网页界面加上访问码检查
pub fn protect(app: Router, access: &'static Access) -> Router {
    let own = Router::new()
        .route(SIGN_IN, post(sign_in))
        .route("/api/access/code", get(show_code))
        .route("/api/access/reset", post(reset_code))
        .with_state(access);
    app.merge(own)
        .layer(axum::middleware::from_fn_with_state(access, check))
}

#[cfg(test)]
mod tests {
    use super::*;
    use axum::body::{to_bytes, Body};
    use tower::ServiceExt;

    const DEVICE: &str = "192.0.2.7:50000";
    const HERE: &str = "127.0.0.1:50000";

    /// 访问码保存在临时文件夹里的网页界面
    struct Page {
        access: &'static Access,
        app: Router,
        folder: tempfile::TempDir,
    }

    impl Page {
        fn new() -> Self {
            let folder = tempfile::tempdir().unwrap();
            let access: &'static Access = Box::leak(Box::new(Access::new(Some(
                folder.path().join("new/web-access"),
            ))));
            let app = Router::new()
                .route("/api/maa/state", get(|| async { "state" }))
                .route("/api/maa/instances/:id/pretask", post(|| async { "ran" }))
                .route(
                    "/api/maa/instances/:id/pretask/stop",
                    post(|| async { "set" }),
                )
                .fallback(|| async { "page" });
            Self {
                access,
                app: protect(app, access),
                folder,
            }
        }

        async fn send(&self, from: &str, request: Request) -> Response {
            let mut request = request;
            let peer: SocketAddr = from.parse().unwrap();
            request.extensions_mut().insert(ConnectInfo(peer));
            self.app.clone().oneshot(request).await.unwrap()
        }

        async fn get(&self, from: &str, path: &str, headers: &[(&str, &str)]) -> StatusCode {
            let mut request = Request::get(path);
            for (name, value) in headers {
                request = request.header(*name, *value);
            }
            let request = request.body(Body::empty()).unwrap();
            self.send(from, request).await.status()
        }

        async fn sign_in(&self, typed: &str) -> Result<String, StatusCode> {
            let request = Request::post(SIGN_IN)
                .header(header::CONTENT_TYPE, "application/json")
                .body(Body::from(serde_json::json!({ "code": typed }).to_string()))
                .unwrap();
            let response = self.send(DEVICE, request).await;
            let cookie = response.headers().get(header::SET_COOKIE);
            match cookie {
                Some(cookie) => {
                    let cookie = cookie.to_str().unwrap();
                    assert!(cookie.contains("HttpOnly") && cookie.contains("SameSite=Lax"));
                    Ok(cookie.split(';').next().unwrap().to_string())
                }
                None => Err(response.status()),
            }
        }
    }

    #[tokio::test]
    async fn this_computer_needs_no_code() {
        let page = Page::new();
        for from in [HERE, "[::1]:50000", "[::ffff:127.0.0.1]:50000"] {
            assert_eq!(page.get(from, "/api/maa/state", &[]).await, StatusCode::OK);
        }
    }

    #[tokio::test]
    async fn no_caller_can_start_a_program_as_a_pretask() {
        let page = Page::new();
        let cookie = page.sign_in(&page.access.code()).await.unwrap();
        for (path, expected) in [
            ("/api/maa/instances/a/pretask", StatusCode::FORBIDDEN),
            ("/api/maa/instances/a/pretask/stop", StatusCode::OK),
        ] {
            for from in [HERE, DEVICE] {
                let request = Request::post(path)
                    .header("cookie", &cookie)
                    .body(Body::from(r#"{"program":"calc.exe","args":[]}"#))
                    .unwrap();
                assert_eq!(page.send(from, request).await.status(), expected, "{from}");
            }
        }
    }

    #[tokio::test]
    async fn requests_a_proxy_passes_on_need_the_code() {
        let page = Page::new();
        for name in ["x-forwarded-for", "forwarded"] {
            let status = page.get(HERE, "/api/maa/state", &[(name, "x")]).await;
            assert_eq!(status, StatusCode::UNAUTHORIZED, "{name}");
        }
    }

    #[tokio::test]
    async fn other_devices_see_only_the_sign_in_page() {
        let page = Page::new();
        for path in ["/", "/assets/index.js", "/api/access/code"] {
            let status = page.get(DEVICE, path, &[]).await;
            assert_eq!(status, StatusCode::UNAUTHORIZED, "{path}");
        }
        let request = Request::get("/").body(Body::empty()).unwrap();
        let response = page.send(DEVICE, request).await;
        let body = to_bytes(response.into_body(), usize::MAX).await.unwrap();
        assert!(String::from_utf8_lossy(&body).contains("访问码"));
    }

    #[tokio::test]
    async fn the_right_code_signs_in_and_a_wrong_one_does_not() {
        let page = Page::new();
        let code = page.access.code();
        for wrong in ["", "000000000000", &code[1..], &format!("{code}0")] {
            assert_eq!(page.sign_in(wrong).await, Err(StatusCode::FORBIDDEN));
        }
        let cookie = page.sign_in(&code).await.unwrap();
        let both = format!("theme=dark; {cookie}");
        for cookie in [cookie.as_str(), both.as_str()] {
            let status = page.get(DEVICE, "/", &[("cookie", cookie)]).await;
            assert_eq!(status, StatusCode::OK);
        }
        let other = [("cookie", "maadna-access=000000000000")];
        let status = page.get(DEVICE, "/", &other).await;
        assert_eq!(status, StatusCode::UNAUTHORIZED);
    }

    #[tokio::test]
    async fn a_signed_in_device_cannot_see_or_change_the_code() {
        let page = Page::new();
        let code = page.access.code();
        let cookie = page.sign_in(&code).await.unwrap();
        let status = page
            .get(DEVICE, "/api/access/code", &[("cookie", &cookie)])
            .await;
        assert_eq!(status, StatusCode::FORBIDDEN);
        let request = Request::post("/api/access/reset")
            .header("cookie", &cookie)
            .body(Body::empty())
            .unwrap();
        assert_eq!(
            page.send(DEVICE, request).await.status(),
            StatusCode::FORBIDDEN
        );
        assert_eq!(page.access.code(), code);
        assert_eq!(
            page.get(HERE, "/api/access/code", &[]).await,
            StatusCode::OK
        );
    }

    #[tokio::test]
    async fn a_new_code_signs_every_device_out() {
        let page = Page::new();
        let cookie = page.sign_in(&page.access.code()).await.unwrap();
        let mut connected = Caller::Device(page.access.sender().subscribe());

        page.access.reset().unwrap();

        connected.signed_out().await;
        let status = page.get(DEVICE, "/", &[("cookie", &cookie)]).await;
        assert_eq!(status, StatusCode::UNAUTHORIZED);
        assert!(page.sign_in(&page.access.code()).await.is_ok());
    }

    #[test]
    fn the_code_survives_a_restart_and_a_broken_file_gets_a_new_one() {
        let page = Page::new();
        let code = page.access.code();
        let file = page.folder.path().join("new/web-access");
        assert_eq!(Access::new(Some(file.clone())).code(), code);

        std::fs::write(&file, "").unwrap();
        let fresh = Access::new(Some(file.clone())).code();
        assert_eq!(tidy(&fresh), Some(fresh.clone()));
        assert_eq!(std::fs::read_to_string(&file).unwrap(), fresh);
    }

    #[test]
    fn typed_codes_may_have_dashes_spaces_and_look_alike_letters() {
        assert_eq!(tidy(" ab1o-CDEF ghjl\n").as_deref(), Some("AB10CDEFGHJ1"));
        assert_eq!(tidy("AB10-CDEF-GHJ"), None);
        assert_eq!(tidy("AB10-CDEF-GHJ\u{131}"), None);
        assert_eq!(tidy("AB10-CDEF-GHJ!"), None);
    }
}
