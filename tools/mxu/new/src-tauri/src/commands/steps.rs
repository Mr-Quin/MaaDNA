//! 逐个提交步骤，跳过或中止某一步

use std::sync::Arc;

use log::{info, warn};
use maa_framework::controller::Controller;
use maa_framework::custom_controller::CustomControllerCallback;
use maa_framework::tasker::Tasker;
use tauri::State;

use super::callback_lifecycle::CallbackGuard;
use super::run_completion::RunCompletion;
use super::run_plan::is_builtin;
use super::telemetry::{PostingGuard, TaskMeta};
use super::types::{InstanceRuntime, MaaState, StepProgress};
use super::utils::{emit_state_changed, emit_step_progress};

pub(super) fn now_ms() -> i64 {
    chrono::Utc::now().timestamp_millis()
}

#[derive(Debug, Eq, PartialEq)]
pub(super) enum Advance {
    Posted(i64),
    /// 当前步骤或中止还没有结束
    Waiting,
    Finished,
    /// 有人停止了 Tasker，整个运行都要结束
    Stopped,
}

/// 顶替已失效的控制器，只为让框架继续接受任务
struct NoWindow;

impl CustomControllerCallback for NoWindow {
    fn connect(&self) -> bool {
        true
    }
    fn request_uuid(&self) -> Option<String> {
        Some("no-window".into())
    }
}

fn uses_own_controller(instance: &InstanceRuntime, tasker: &Tasker) -> bool {
    let bound = tasker.controller().map(|c| c.raw());
    bound.is_some() && bound == instance.controller.as_ref().map(|c| c.raw())
}

/// 空闲的 Tasker 如果未初始化，或绑定的不是实例当前的控制器，就要重建
pub(super) fn needs_new_tasker(instance: &InstanceRuntime) -> bool {
    instance.tasker.as_ref().is_none_or(|tasker| {
        !tasker.running() && (!tasker.inited() || !uses_own_controller(instance, tasker))
    })
}

fn bind_no_window(tasker: &Tasker) -> Result<(), String> {
    warn!("[steps] Controller is lost, continuing without it");
    Controller::new_custom(NoWindow)
        .and_then(|controller| tasker.bind_controller(&controller))
        .map_err(|e| e.to_string())
}

/// 游戏关闭后控制器随窗口失效，框架会拒绝所有新任务，也不接受空控制器。
/// MXU 自带的步骤不需要窗口，换上一个始终在线的控制器后仍可运行。
fn post(
    instance: &InstanceRuntime,
    tasker: &Tasker,
    entry: &str,
    pipeline_override: &str,
) -> Result<i64, String> {
    if !is_builtin(entry) {
        if !uses_own_controller(instance, tasker) {
            return Err("Controller not connected".into());
        }
    } else if !tasker.inited() {
        bind_no_window(tasker)?;
    }
    super::maa_core::post_task_id(tasker, entry, pipeline_override)
}

/// 提交下一步。调用方持有实例锁，`posting` 要先于实例锁取得。
///
/// 在终态回调里调用才不会留下空闲间隙，否则空闲观察线程会把运行当成已被丢弃。
pub(super) fn advance(
    instance: &mut InstanceRuntime,
    posting: &mut Option<PostingGuard>,
) -> Advance {
    let Some(tasker) = instance.tasker.clone() else {
        return Advance::Waiting;
    };
    while let Some((turn, task)) = instance.plan.next(now_ms()) {
        info!(
            "[steps] Posting task: entry={}, override_len={}",
            task.entry,
            task.pipeline_override.len()
        );
        match post(instance, &tasker, &task.entry, &task.pipeline_override) {
            Ok(task_id) => {
                instance.plan.posted(turn, task_id);
                instance.task_ids.push(task_id);
                let state = &mut instance.task_run_state;
                state.pending_task_ids.push(task_id);
                if let Some(id) = task.selected_task_id {
                    state.mappings.insert(task_id, id);
                }
                if let Some(posting) = posting {
                    posting.register(
                        task_id,
                        TaskMeta {
                            // 缺少 interface 任务名时退回 entry，保证 Span 有可读的名字
                            name: task.task_name.unwrap_or(task.entry),
                            options: task.options.unwrap_or_default(),
                        },
                    );
                }
                return Advance::Posted(task_id);
            }
            Err(error) if error == "TASKER_STOPPING" => return Advance::Stopped,
            Err(error) => {
                warn!("[steps] Failed to post task {}: {}", task.entry, error);
                instance.plan.rejected(turn, now_ms());
            }
        }
    }
    if instance.plan.is_open() {
        Advance::Waiting
    } else {
        Advance::Finished
    }
}

/// 一步结束后提交下一步，没有下一步时返回收尾所需的内容。
/// 只能在 tasker sink 里、不持有任何锁时调用。
pub(super) fn advance_after(
    maa_state: &Arc<MaaState>,
    instance_id: &str,
    lifetime: &CallbackGuard,
) -> Option<(Option<Tasker>, Arc<RunCompletion>)> {
    let mut posting = super::telemetry::begin_posting(instance_id);
    let mut instances = maa_state.instances.lock().ok()?;
    let instance = instances.get_mut(instance_id)?;
    if !instance.callback_lifetime.is_current(lifetime) || instance.stop_in_progress {
        return None;
    }
    match advance(instance, &mut posting) {
        Advance::Posted(_) | Advance::Waiting => None,
        Advance::Finished => {
            let succeeded = instance.queue_result() == Some(true);
            instance.begin_completion(succeeded)
        }
        Advance::Stopped => instance.stop_run(),
    }
}

/// 跳过（或取消跳过）还没有开始的步骤；返回 false 表示已经来不及
pub fn skip_step_impl(
    app: &tauri::AppHandle,
    state: &Arc<MaaState>,
    instance_id: &str,
    step_id: &str,
    skip: bool,
) -> Result<bool, String> {
    let done = {
        let mut instances = state.instances.lock().map_err(|e| e.to_string())?;
        let instance = instances.get_mut(instance_id).ok_or("Instance not found")?;
        instance.plan.set_skip(step_id, skip)
    };
    if done {
        emit_state_changed(app, instance_id, "task-progress");
    }
    Ok(done)
}

/// 中止正在运行的步骤，运行从下一步继续；返回 false 表示已经来不及或不允许
pub fn abort_step_impl(
    app: &tauri::AppHandle,
    state: &Arc<MaaState>,
    instance_id: &str,
    step_id: &str,
) -> Result<bool, String> {
    let done = {
        let mut instances = state.instances.lock().map_err(|e| e.to_string())?;
        let instance = instances.get_mut(instance_id).ok_or("Instance not found")?;
        begin_abort(instance, instance_id, step_id)?
    };
    if done {
        emit_state_changed(app, instance_id, "task-progress");
    }
    Ok(done)
}

fn begin_abort(
    instance: &mut InstanceRuntime,
    instance_id: &str,
    step_id: &str,
) -> Result<bool, String> {
    if instance.stop_in_progress || !instance.plan.can_abort(step_id) {
        return Ok(false);
    }
    let tasker = instance.tasker.as_ref().ok_or("Tasker not created")?;
    if tasker.stopping() {
        return Ok(false);
    }
    // 控制器失效时停止任务会被拒绝，但当前任务照样停下，之后不知道什么时候可以继续
    if !tasker.inited() {
        bind_no_window(tasker)?;
    }
    // 弹窗会一直占住框架的回调线程，先放开它，步骤才停得下来
    super::focus::cancel_instance(instance_id);
    let marker = tasker.post_stop().map_err(|e| e.to_string())?;
    if marker == 0 {
        warn!("[steps] Stop was rejected while aborting {}", step_id);
        return Ok(false);
    }
    instance.plan.begin_abort(step_id, marker);
    info!("[steps] Aborting step {} (stop {})", step_id, marker);
    Ok(true)
}

#[tauri::command]
pub fn maa_skip_step(
    app: tauri::AppHandle,
    state: State<Arc<MaaState>>,
    instance_id: String,
    step_id: String,
    skip: bool,
) -> Result<bool, String> {
    skip_step_impl(&app, &state, &instance_id, &step_id, skip)
}

#[tauri::command]
pub fn maa_abort_step(
    app: tauri::AppHandle,
    state: State<Arc<MaaState>>,
    instance_id: String,
    step_id: String,
) -> Result<bool, String> {
    abort_step_impl(&app, &state, &instance_id, &step_id)
}

#[derive(Debug, Default, PartialEq, serde::Deserialize)]
struct Report {
    #[serde(default)]
    progress: Option<StepProgress>,
    #[serde(default)]
    result: Option<String>,
}

/// Agent 通过 `focus[消息]` 里只有 `maadna` 键的对象报告进度和结果
fn read_report(message: &str, details: &str) -> Option<Report> {
    // context sink 是高频回调，绝大多数消息不用解析
    if !details.contains("\"maadna\"") {
        return None;
    }
    let mut value: serde_json::Value = serde_json::from_str(details).ok()?;
    let report = value
        .get_mut("focus")?
        .get_mut(message)?
        .get_mut("maadna")?
        .take();
    serde_json::from_value(report)
        .map_err(|e| warn!("[steps] Ignoring malformed report: {}", e))
        .ok()
}

/// 在 context sink 里记录 Agent 的报告，它属于当前步骤
pub(super) fn on_context_event(
    app: &tauri::AppHandle,
    maa_state: &Arc<MaaState>,
    instance_id: &str,
    lifetime: &CallbackGuard,
    message: &str,
    details: &str,
) {
    if let Some((step_id, progress)) =
        apply_report(maa_state, instance_id, lifetime, message, details)
    {
        emit_step_progress(app, instance_id, &step_id, progress);
    }
}

fn apply_report(
    maa_state: &Arc<MaaState>,
    instance_id: &str,
    lifetime: &CallbackGuard,
    message: &str,
    details: &str,
) -> Option<(String, StepProgress)> {
    let report = read_report(message, details)?;
    let mut instances = maa_state.instances.lock().ok()?;
    let instance = instances
        .get_mut(instance_id)
        .filter(|instance| instance.callback_lifetime.is_current(lifetime))?;
    if let Some(result) = report.result {
        instance.plan.report_result(result);
    }
    let progress = report.progress?;
    let step_id = instance.plan.report_progress(progress.clone())?;
    Some((step_id, progress))
}

#[cfg(test)]
pub(super) mod tests {
    use super::*;

    #[test]
    fn reports_are_read_from_the_event_that_carries_them() {
        let details = serde_json::json!({
            "task_id": 7,
            "focus": {"Node.Action.Succeeded": {"maadna": {
                "progress": {
                    "parts": [
                        {"done": 0, "total": 5, "unit": "局"},
                        {"done": 12, "total": null, "unit": "轮"}
                    ],
                    "until": 1_700_000_000_000_i64
                }
            }}}
        })
        .to_string();
        let progress = read_report("Node.Action.Succeeded", &details)
            .and_then(|report| report.progress)
            .unwrap();
        assert_eq!(progress.parts[0].total, Some(5));
        assert_eq!(progress.parts[1].total, None);
        assert_eq!(progress.until, Some(1_700_000_000_000));
        assert_eq!(read_report("Node.Action.Starting", &details), None);
    }

    #[test]
    fn a_result_can_be_reported_without_progress() {
        let report = read_report(
            "Node.Action.Succeeded",
            r#"{"focus":{"Node.Action.Succeeded":{"maadna":{"result":"no_mission"}}}}"#,
        )
        .unwrap();
        assert_eq!(report.result.as_deref(), Some("no_mission"));
        assert_eq!(report.progress, None);
    }

    #[test]
    fn ordinary_and_malformed_focus_is_ignored() {
        for focus in [
            r#""完成""#,
            r#"{"content":"maadna"}"#,
            r#"{"maadna":{"progress":{"parts":[{"done":"x"}]}}}"#,
            r#"{"maadna":null}"#,
        ] {
            let details = format!(r#"{{"focus":{{"Node.Action.Succeeded":{focus}}}}}"#);
            assert_eq!(read_report("Node.Action.Succeeded", &details), None);
        }
    }

    use crate::commands::types::{TaskConfig, TaskRunState};
    use crate::commands::utils::apply_task_callback;
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::mpsc;
    use std::time::{Duration, Instant};

    pub fn load_library() {
        static LOADED: std::sync::Once = std::sync::Once::new();
        LOADED.call_once(|| {
            let library = std::env::var_os("MXU_TEST_MAA_LIBRARY").unwrap();
            maa_framework::load_library(std::path::Path::new(&library)).unwrap()
        });
    }

    struct Window(Arc<AtomicBool>);

    impl CustomControllerCallback for Window {
        fn connect(&self) -> bool {
            true
        }
        fn connected(&self) -> bool {
            self.0.load(Ordering::SeqCst)
        }
        fn request_uuid(&self) -> Option<String> {
            Some("window".into())
        }
    }

    /// 真正的框架加上我们的回调处理，只是不发送界面事件
    struct Rig {
        state: Arc<MaaState>,
        window_open: Arc<AtomicBool>,
        completed: mpsc::Receiver<bool>,
    }

    impl Rig {
        fn start(tasks: Vec<TaskConfig>) -> Self {
            // 框架首次加载资源时初始化显卡推理，几个线程同时做会崩溃
            static LOADING: std::sync::Mutex<()> = std::sync::Mutex::new(());
            let loading = LOADING.lock().unwrap_or_else(|e| e.into_inner());
            load_library();
            let bundle = tempfile::tempdir().unwrap();
            std::fs::create_dir(bundle.path().join("pipeline")).unwrap();
            std::fs::write(
                bundle.path().join("pipeline/steps.json"),
                r#"{"Quick": {"pre_delay": 0, "post_delay": 50},
                    "Named": {"pre_delay": 0, "focus": {"Node.Action.Succeeded": {"maadna": {
                        "progress": {"parts": [{"done": 2, "total": 2, "unit": "局"}]},
                        "result": "no_letters"}}}},
                    "Slow": {"pre_delay": 0, "post_delay": 20000},
                    "Bad": {"pre_delay": 0, "action": "Click"},
                    "AbortCleanup": {"pre_delay": 0, "post_delay": 0},
                    "MXU_SLEEP": {"pre_delay": 0, "post_delay": 0}}"#,
            )
            .unwrap();
            let window_open = Arc::new(AtomicBool::new(true));
            let controller = Controller::new_custom(Window(window_open.clone())).unwrap();
            assert!(controller
                .wait(controller.post_connection().unwrap())
                .succeeded());
            let resource = maa_framework::resource::Resource::new().unwrap();
            let bundle = resource
                .post_bundle(bundle.path().to_str().unwrap())
                .unwrap();
            assert!(bundle.wait().succeeded());
            drop(loading);

            let state = Arc::new(MaaState::default());
            let mut instance = InstanceRuntime::default();
            let tasker = Tasker::new().unwrap();
            let (send, completed) = mpsc::channel();
            let sink_state = Arc::clone(&state);
            let lifetime = instance.callback_lifetime.clone();
            tasker
                .add_sink(move |message, details| {
                    let update =
                        apply_task_callback(&sink_state, "test", &lifetime, message, details);
                    if update.is_some_and(|update| update.completion.is_some()) {
                        let instances = sink_state.instances.lock().unwrap();
                        let result = instances["test"].queue_result() == Some(true);
                        send.send(result).unwrap();
                    }
                })
                .unwrap();
            let sink_state = Arc::clone(&state);
            let lifetime = instance.callback_lifetime.clone();
            tasker
                .add_context_sink(move |message, details| {
                    apply_report(&sink_state, "test", &lifetime, message, details);
                })
                .unwrap();
            tasker.bind(&resource, &controller).unwrap();
            instance.resource = Some(resource);
            instance.controller = Some(controller);
            instance.tasker = Some(tasker);
            instance.prepare_submission(true).unwrap();
            let cleanup = TaskConfig {
                entry: "AbortCleanup".into(),
                pipeline_override: "{}".into(),
                ..Default::default()
            };
            instance.plan.append(tasks, Some(cleanup), now_ms());
            instance.task_run_state.overall_status = Some("Running".into());
            let mut instances = state.instances.lock().unwrap();
            assert!(!needs_new_tasker(&instance));
            let instance = instances.entry("test".into()).or_insert(instance);
            assert!(matches!(advance(instance, &mut None), Advance::Posted(_)));
            drop(instances);
            Self {
                state,
                window_open,
                completed,
            }
        }

        fn with<T>(&self, act: impl FnOnce(&mut InstanceRuntime) -> T) -> T {
            act(self
                .state
                .instances
                .lock()
                .unwrap()
                .get_mut("test")
                .unwrap())
        }

        fn run_state(&self) -> TaskRunState {
            self.with(|instance| instance.run_state())
        }

        fn wait_running(&self, id: &str) {
            let deadline = Instant::now() + Duration::from_secs(5);
            while self.run_state().statuses[id] != "running" {
                assert!(Instant::now() < deadline, "{id} did not start");
                std::thread::sleep(Duration::from_millis(5));
            }
        }

        fn abort(&self, id: &str) -> bool {
            self.with(|instance| begin_abort(instance, "test", id).unwrap())
        }

        fn wait_completed(&self) -> bool {
            self.completed
                .recv_timeout(Duration::from_secs(10))
                .expect("the run ends")
        }

        fn results(&self) -> Vec<String> {
            self.run_state()
                .steps
                .into_iter()
                .map(|step| step.result.unwrap())
                .collect()
        }
    }

    fn step(id: &str, entry: &str) -> TaskConfig {
        TaskConfig {
            entry: entry.into(),
            pipeline_override: "{}".into(),
            selected_task_id: Some(id.into()),
            abortable: true,
            leaves: true,
            ..Default::default()
        }
    }

    #[test]
    #[ignore = "requires MXU_TEST_MAA_LIBRARY"]
    fn real_steps_run_one_after_another_without_an_idle_gap() {
        let rig = Rig::start(vec![
            step("a", "Quick"),
            step("b", "Bad"),
            step("c", "Missing"),
            step("d", "Named"),
        ]);
        let mut gaps = 0;
        while rig.with(|instance| instance.queue_result()).is_none() {
            gaps += rig.with(|instance| instance.has_abandoned_queue()) as usize;
        }
        assert_eq!(gaps, 0);
        assert!(!rig.wait_completed());
        assert_eq!(rig.results(), ["done", "failed", "failed", "no_letters"]);
        let progress = rig.run_state().steps[3].progress.clone().unwrap();
        assert_eq!(progress.parts[0].done, 2);
    }

    #[test]
    #[ignore = "requires MXU_TEST_MAA_LIBRARY"]
    fn a_finished_run_gives_up_its_resource_when_another_loads() {
        use crate::commands::maa_core::take_idle_resources;
        let rig = Rig::start(vec![step("a", "Quick")]);
        let take = |keep: &str| take_idle_resources(&mut rig.state.instances.lock().unwrap(), keep);
        assert!(take("other").is_empty());
        assert!(rig.wait_completed());
        let (tasker, completion) = rig.with(|instance| {
            (
                instance.tasker.clone().unwrap(),
                Arc::clone(&instance.run_completion),
            )
        });
        completion.finish_when_idle(|| tasker.running(), || {}, || {});
        assert!(take("test").is_empty());
        let (tasker, resource) = take("other").pop().unwrap();
        assert!(tasker.is_some() && resource.is_some());
        assert_eq!(rig.results(), ["done"]);
        assert!(rig.with(|instance| instance.resource.is_none()));
    }

    #[test]
    #[ignore = "requires MXU_TEST_MAA_LIBRARY"]
    fn a_real_abort_continues_with_the_clean_up_and_the_next_step() {
        let rig = Rig::start(vec![
            step("a", "Slow"),
            step("b", "Slow"),
            step("c", "Quick"),
        ]);
        rig.wait_running("a");
        assert!(!rig.abort("b"));
        assert!(rig.abort("a"));
        assert!(!rig.abort("a"));
        rig.wait_running("b");
        assert!(!rig.abort("a"));
        assert!(rig.abort("b"));
        assert!(rig.wait_completed());
        assert_eq!(rig.results(), ["aborted", "aborted", "done"]);
        assert_eq!(
            rig.with(|instance| instance.task_run_state.pending_task_ids.len()),
            5
        );
    }

    #[test]
    #[ignore = "requires MXU_TEST_MAA_LIBRARY"]
    fn a_real_stop_from_elsewhere_ends_the_run() {
        let rig = Rig::start(vec![step("a", "Slow"), step("b", "Quick")]);
        rig.wait_running("a");
        rig.with(|instance| instance.tasker.as_ref().unwrap().post_stop().unwrap());
        assert!(!rig.wait_completed());
        assert_eq!(rig.results(), ["stopped", "stopped"]);

        let rig = Rig::start(vec![step("a", "Slow"), step("b", "Quick")]);
        rig.wait_running("a");
        rig.with(|instance| {
            assert!(begin_abort(instance, "test", "a").unwrap());
            instance.tasker.as_ref().unwrap().post_stop().unwrap();
        });
        assert!(!rig.wait_completed());
        assert_eq!(rig.results(), ["aborted", "stopped"]);
    }

    #[test]
    #[ignore = "requires MXU_TEST_MAA_LIBRARY"]
    fn a_real_abort_works_after_the_game_window_is_gone() {
        let rig = Rig::start(vec![step("a", "Slow"), step("b", "MXU_SLEEP")]);
        rig.wait_running("a");
        rig.window_open.store(false, Ordering::SeqCst);
        assert!(rig.abort("a"));
        assert!(rig.wait_completed());
        assert_eq!(rig.results(), ["aborted", "done"]);
    }

    #[test]
    #[ignore = "requires MXU_TEST_MAA_LIBRARY"]
    fn built_in_steps_still_run_after_the_game_window_is_gone() {
        let rig = Rig::start(vec![
            step("a", "Quick"),
            step("b", "MXU_SLEEP"),
            step("c", "Quick"),
            step("d", "MXU_SLEEP"),
        ]);
        rig.window_open.store(false, Ordering::SeqCst);
        assert!(!rig.wait_completed());
        assert_eq!(rig.results(), ["done", "done", "failed", "done"]);
        rig.with(|instance| {
            let tasker = instance.tasker.as_ref().unwrap();
            while tasker.running() {
                std::thread::sleep(Duration::from_millis(5));
            }
            assert!(needs_new_tasker(instance));
        });
    }
}
