//! 只有主窗口会启动任务：前置程序、锁屏检查和连接都在它里面进行，网页随时可能断开。
//! 网页和重复启动的程序把请求放在这里，由主窗口取走，做完后回答。

use std::collections::HashMap;
use std::sync::{
    atomic::{AtomicU64, Ordering},
    LazyLock, Mutex,
};
use tauri::{AppHandle, Emitter};
use tokio::sync::oneshot;

#[derive(Clone, Default, serde::Serialize, serde::Deserialize)]
#[serde(default, rename_all = "camelCase")]
pub struct RunRequest {
    pub id: u64,
    pub instance_id: String,
    /// 重复启动的程序只知道实例名，留空表示设置里选的自动执行实例
    pub instance_name: String,
    pub stop: bool,
    pub start_from_task_id: Option<String>,
    pub single_task_id: Option<String>,
}

static NEXT_ID: AtomicU64 = AtomicU64::new(1);
/// 主窗口可能还在加载，所以请求留在这里等它来取，事件只用来提醒
static PENDING: Mutex<Vec<RunRequest>> = Mutex::new(Vec::new());
static ANSWERS: LazyLock<Mutex<HashMap<u64, oneshot::Sender<bool>>>> =
    LazyLock::new(Default::default);

pub fn send(app: &AppHandle, mut request: RunRequest) -> oneshot::Receiver<bool> {
    let (answer, answered) = oneshot::channel();
    request.id = NEXT_ID.fetch_add(1, Ordering::Relaxed);
    ANSWERS.lock().unwrap().insert(request.id, answer);
    PENDING.lock().unwrap().push(request);
    if let Err(e) = app.emit("run-request", ()) {
        log::error!("Failed to emit run-request: {}", e);
    }
    answered
}

#[tauri::command]
pub fn take_run_requests() -> Vec<RunRequest> {
    std::mem::take(&mut *PENDING.lock().unwrap())
}

#[tauri::command]
pub fn answer_run_request(id: u64, done: bool) {
    if let Some(answer) = ANSWERS.lock().unwrap().remove(&id) {
        let _ = answer.send(done);
    }
}
