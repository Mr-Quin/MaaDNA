//! 一次运行的步骤图：同一时间只有一步在运行，这里选出下一步并记录每一步的结果。
//!
//! 不依赖 MaaFramework 和界面，时间与任务 ID 都由调用方给出。

use std::collections::HashMap;

use super::run_completion::TaskOutcome;
use super::types::{StepProgress, StepState, TaskConfig, TaskRunState};

const DONE: &str = "done";
const FAILED: &str = "failed";
const SKIPPED: &str = "skipped";
const ABORTED: &str = "aborted";
const BLOCKED: &str = "blocked";
const STOPPED: &str = "stopped";

/// MXU 自带的步骤（等待、通知、关闭程序等）不操作游戏
pub fn is_builtin(entry: &str) -> bool {
    entry.starts_with("MXU_")
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Turn {
    Step(usize),
    Cleanup,
}

struct Step {
    task: TaskConfig,
    skip: bool,
    result: Option<String>,
    began: Option<i64>,
    ended: Option<i64>,
    progress: Option<StepProgress>,
    /// Agent 报告的结果，框架任务成功时才采用
    reported: Option<String>,
}

impl Step {
    fn id(&self) -> &str {
        self.task.selected_task_id.as_deref().unwrap_or_default()
    }

    fn passed_over(&self) -> bool {
        self.task.off || self.skip
    }

    fn end(&mut self, result: &str, now: i64) {
        self.result = Some(result.to_string());
        self.ended = Some(now);
    }

    fn status(&self) -> &'static str {
        match self.result.as_deref() {
            Some(FAILED) => "failed",
            Some(SKIPPED) => "skipped",
            Some(ABORTED) => "aborted",
            Some(BLOCKED) => "blocked",
            Some(STOPPED) => "cancelled",
            Some(_) => "succeeded",
            None if self.began.is_some() => "running",
            None if self.task.off => "idle",
            None => "pending",
        }
    }
}

struct Abort {
    step: usize,
    /// 我们自己提交的 MaaTaskerPostStop；它结束之前框架拒绝新任务
    marker: i64,
}

#[derive(Default)]
pub struct RunPlan {
    steps: Vec<Step>,
    cleanup: Option<TaskConfig>,
    needs_cleanup: bool,
    /// 失败的步骤可能还在关卡中，只在后面还有步骤要操作游戏时才清理
    stranded: bool,
    current: Option<(Turn, i64)>,
    abort: Option<Abort>,
    began: Option<i64>,
    stopped: bool,
}

impl RunPlan {
    pub fn append(&mut self, tasks: Vec<TaskConfig>, cleanup: Option<TaskConfig>, now: i64) {
        self.began.get_or_insert(now);
        if cleanup.is_some() {
            self.cleanup = cleanup;
        }
        self.steps.extend(tasks.into_iter().map(|task| Step {
            task,
            skip: false,
            result: None,
            began: None,
            ended: None,
            progress: None,
            reported: None,
        }));
    }

    /// 还有步骤没有结果，或者框架还在处理我们提交的任务
    pub fn is_open(&self) -> bool {
        !self.stopped
            && (self.current.is_some()
                || self.abort.is_some()
                || self.needs_cleanup
                || self.steps.iter().any(|step| step.result.is_none()))
    }

    /// 没有步骤时返回 None
    pub fn succeeded(&self) -> Option<bool> {
        (!self.steps.is_empty()).then(|| {
            !self.stopped
                && !self
                    .steps
                    .iter()
                    .any(|step| step.result.as_deref() == Some(FAILED))
        })
    }

    fn named<'a>(&'a self, id: &'a str) -> impl Iterator<Item = &'a Step> {
        self.steps.iter().filter(move |step| step.id() == id)
    }

    fn needs_ended(&self, step: &Step) -> bool {
        let ended = |id: &str| self.named(id).all(|step| step.result.is_some());
        match &step.task.needs {
            Some(needs) => needs.iter().all(|need| ended(&need.step)),
            None => step.task.after.as_deref().is_none_or(ended),
        }
    }

    fn needs_met(&self, step: &Step) -> bool {
        step.task.needs.iter().flatten().all(|need| {
            let Some(on) = &need.on else {
                return true;
            };
            self.named(&need.step)
                .all(|step| step.result.as_ref().is_some_and(|r| on.contains(r)))
        })
    }

    /// 结束所有不用运行的步骤，返回下一个要提交的任务。
    /// 调用方必须接着调用 `posted`、`rejected` 或 `stop`。
    pub fn next(&mut self, now: i64) -> Option<(Turn, TaskConfig)> {
        if self.stopped || self.current.is_some() || self.abort.is_some() {
            return None;
        }
        loop {
            let ready = self
                .steps
                .iter()
                .position(|step| step.result.is_none() && self.needs_ended(step));
            let Some(index) = ready else {
                // 剩下的步骤互相等待
                for step in self.steps.iter_mut().filter(|s| s.result.is_none()) {
                    step.end(if step.passed_over() { SKIPPED } else { BLOCKED }, now);
                }
                // 中止后没有别的步骤要操作游戏，也要退出关卡。游戏已关闭时框架会拒绝
                if !std::mem::take(&mut self.needs_cleanup) {
                    return None;
                }
                return self.cleanup.clone().map(|task| (Turn::Cleanup, task));
            };
            let met = self.needs_met(&self.steps[index]);
            let step = &mut self.steps[index];
            if step.passed_over() {
                step.end(SKIPPED, now);
            } else if !met {
                step.end(BLOCKED, now);
            } else {
                if (self.needs_cleanup || self.stranded) && !is_builtin(&step.task.entry) {
                    self.needs_cleanup = false;
                    self.stranded = false;
                    if let Some(cleanup) = &self.cleanup {
                        return Some((Turn::Cleanup, cleanup.clone()));
                    }
                }
                return Some((Turn::Step(index), self.steps[index].task.clone()));
            }
        }
    }

    pub fn posted(&mut self, turn: Turn, task_id: i64) {
        self.current = Some((turn, task_id));
    }

    pub fn rejected(&mut self, turn: Turn, now: i64) {
        if let Turn::Step(index) = turn {
            self.steps[index].end(FAILED, now);
        }
    }

    pub fn start(&mut self, task_id: i64, now: i64) {
        if let Some((Turn::Step(index), id)) = self.current {
            let step = &mut self.steps[index];
            if id == task_id && step.result.is_none() {
                step.began.get_or_insert(now);
            }
        }
    }

    pub fn finish(&mut self, task_id: i64, outcome: TaskOutcome, now: i64) {
        let Some((turn, _)) = self.current.take_if(|(_, id)| *id == task_id) else {
            return;
        };
        let Turn::Step(index) = turn else {
            return;
        };
        let aborted = self.abort.as_ref().is_some_and(|a| a.step == index);
        let step = &mut self.steps[index];
        let reported = step.reported.take();
        let result = match outcome {
            TaskOutcome::Succeeded => reported.as_deref().unwrap_or(DONE),
            TaskOutcome::Failed => FAILED,
            TaskOutcome::Cancelled if aborted => ABORTED,
            TaskOutcome::Cancelled => STOPPED,
        };
        step.end(result, now);
        self.needs_cleanup |= result == ABORTED && step.task.leaves;
        self.stranded |= result == FAILED && step.task.strands;
    }

    /// 停止整个运行。正在运行的步骤可能恰好自己结束，那时 `finish` 会改写它的结果。
    pub fn stop(&mut self, now: i64) {
        let running = match self.current {
            Some((Turn::Step(index), _)) => Some(index),
            _ => None,
        };
        for (index, step) in self.steps.iter_mut().enumerate() {
            if step.result.is_none() {
                let passed_over = step.passed_over() && running != Some(index);
                step.end(if passed_over { SKIPPED } else { STOPPED }, now);
            }
        }
        self.stopped = true;
        self.abort = None;
    }

    /// 步骤已经提交、结束或被关闭时返回 false
    pub fn set_skip(&mut self, id: &str, skip: bool) -> bool {
        let current = match self.current {
            Some((Turn::Step(index), _)) => Some(index),
            _ => None,
        };
        let step = self.steps.iter_mut().enumerate().find(|(index, step)| {
            step.id() == id && step.result.is_none() && !step.task.off && current != Some(*index)
        });
        match step {
            Some((_, step)) => {
                step.skip = skip;
                true
            }
            None => false,
        }
    }

    fn abortable(&self, id: &str) -> Option<usize> {
        let Some((Turn::Step(index), _)) = self.current else {
            return None;
        };
        let step = &self.steps[index];
        (!self.stopped && self.abort.is_none() && step.task.abortable && step.id() == id)
            .then_some(index)
    }

    pub fn can_abort(&self, id: &str) -> bool {
        self.abortable(id).is_some()
    }

    pub fn begin_abort(&mut self, id: &str, marker: i64) {
        if let Some(step) = self.abortable(id) {
            self.abort = Some(Abort { step, marker });
        }
    }

    /// 返回这个停止任务是不是我们为中止步骤提交的
    pub fn end_abort(&mut self, marker: i64) -> bool {
        self.abort.take_if(|a| a.marker == marker).is_some()
    }

    pub fn is_aborting(&self) -> bool {
        self.abort.is_some()
    }

    fn running_step(&mut self) -> Option<&mut Step> {
        match self.current {
            Some((Turn::Step(index), _)) if !self.stopped => Some(&mut self.steps[index]),
            _ => None,
        }
    }

    /// 返回当前步骤的 ID
    pub fn report_progress(&mut self, progress: StepProgress) -> Option<String> {
        let step = self.running_step()?;
        step.progress = Some(progress);
        step.task.selected_task_id.clone()
    }

    pub fn report_result(&mut self, result: String) {
        if let Some(step) = self.running_step() {
            step.reported = Some(result);
        }
    }

    pub fn statuses(&self) -> HashMap<String, String> {
        self.steps
            .iter()
            .filter(|step| !step.id().is_empty())
            .map(|step| (step.id().to_string(), step.status().to_string()))
            .collect()
    }

    pub fn describe(&self, state: &mut TaskRunState) {
        state.statuses.extend(self.statuses());
        state.began = self.began;
        state.cleaning = matches!(self.current, Some((Turn::Cleanup, _)));
        state.aborting = self
            .abort
            .as_ref()
            .map(|abort| self.steps[abort.step].id().to_string());
        state.steps = self
            .steps
            .iter()
            .filter(|step| !step.id().is_empty())
            .map(|step| StepState {
                id: step.id().to_string(),
                status: step.status().to_string(),
                result: step.result.clone(),
                began: step.began,
                ended: step.ended,
                skip: step.skip,
                abortable: step.task.abortable,
                off: step.task.off,
                progress: step.progress.clone(),
            })
            .collect();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::commands::types::{ProgressPart, StepNeed};

    const CLEANUP: &str = "AbortCleanup";

    fn step(id: &str) -> TaskConfig {
        TaskConfig {
            entry: format!("{id}Main"),
            selected_task_id: Some(id.into()),
            abortable: true,
            ..Default::default()
        }
    }

    fn need(id: &str, on: Option<&[&str]>) -> StepNeed {
        StepNeed {
            step: id.into(),
            on: on.map(|results| results.iter().map(|r| r.to_string()).collect()),
        }
    }

    fn needing(id: &str, needs: Vec<StepNeed>) -> TaskConfig {
        TaskConfig {
            needs: Some(needs),
            ..step(id)
        }
    }

    /// 像前端那样，让每一步默认接在列表里的上一步后面
    fn chain(mut tasks: Vec<TaskConfig>) -> Vec<TaskConfig> {
        for index in 1..tasks.len() {
            tasks[index].after = tasks[index - 1].selected_task_id.clone();
        }
        tasks
    }

    /// 任务 ID 和时间都用同一个递增的计数
    struct Run {
        plan: RunPlan,
        clock: i64,
        posted: Vec<String>,
    }

    impl Run {
        fn new(tasks: Vec<TaskConfig>) -> Self {
            let mut plan = RunPlan::default();
            let cleanup = TaskConfig {
                entry: CLEANUP.into(),
                ..Default::default()
            };
            plan.append(chain(tasks), Some(cleanup), 0);
            let mut run = Self {
                plan,
                clock: 0,
                posted: Vec::new(),
            };
            run.advance();
            run
        }

        fn advance(&mut self) {
            self.clock += 1;
            if let Some((turn, task)) = self.plan.next(self.clock) {
                self.posted.push(match turn {
                    Turn::Step(_) => task.selected_task_id.unwrap_or(task.entry),
                    Turn::Cleanup => task.entry,
                });
                self.plan.posted(turn, self.clock);
                self.plan.start(self.clock, self.clock);
            }
        }

        fn task_id(&self) -> i64 {
            self.plan.current.expect("a task is running").1
        }

        fn end(&mut self, outcome: TaskOutcome) {
            let id = self.task_id();
            self.clock += 1;
            self.plan.finish(id, outcome, self.clock);
        }

        fn finish(&mut self, outcome: TaskOutcome) {
            self.end(outcome);
            self.advance();
        }

        fn succeed(&mut self) {
            self.finish(TaskOutcome::Succeeded);
        }

        fn abort(&mut self, id: &str) {
            assert!(self.plan.can_abort(id));
            self.plan.begin_abort(id, -1);
            self.end(TaskOutcome::Cancelled);
            assert!(self.plan.next(self.clock).is_none());
            assert!(self.plan.end_abort(-1));
            self.advance();
        }

        fn state(&self) -> TaskRunState {
            let mut state = TaskRunState::default();
            self.plan.describe(&mut state);
            state
        }

        fn results(&self) -> Vec<String> {
            self.state()
                .steps
                .into_iter()
                .map(|s| s.result.unwrap_or_else(|| "-".into()))
                .collect()
        }
    }

    use TaskOutcome::{Cancelled, Failed, Succeeded};

    #[test]
    fn steps_run_in_list_order_however_the_previous_one_ended() {
        let mut run = Run::new(vec![step("a"), step("b"), step("c")]);
        assert_eq!(run.posted, ["a"]);
        assert_eq!(run.state().statuses["a"], "running");
        assert_eq!(run.state().statuses["c"], "pending");
        run.finish(Failed);
        assert_eq!(run.posted, ["a", "b"]);
        run.succeed();
        assert!(run.plan.is_open());
        run.succeed();
        assert_eq!(run.posted, ["a", "b", "c"]);
        assert_eq!(run.results(), ["failed", "done", "done"]);
        assert!(!run.plan.is_open());
        assert_eq!(run.plan.succeeded(), Some(false));
    }

    #[test]
    fn times_are_kept_for_every_step() {
        let mut run = Run::new(vec![step("a"), step("b")]);
        run.succeed();
        let state = run.state();
        assert_eq!(state.began, Some(0));
        assert_eq!(
            (state.steps[0].began, state.steps[0].ended),
            (Some(1), Some(2))
        );
        assert_eq!(
            (state.steps[1].began, state.steps[1].ended),
            (Some(3), None)
        );
    }

    #[test]
    fn needs_without_on_only_set_the_order() {
        let mut run = Run::new(vec![
            needing("a", vec![need("c", None)]),
            needing("b", vec![need("a", None), need("c", None)]),
            needing("c", vec![]),
        ]);
        assert_eq!(run.posted, ["c"]);
        run.finish(Failed);
        run.succeed();
        run.succeed();
        assert_eq!(run.posted, ["c", "a", "b"]);
    }

    #[test]
    fn a_step_waits_for_all_of_its_needs() {
        let mut run = Run::new(vec![
            needing("last", vec![need("a", Some(&["done"])), need("b", None)]),
            needing("a", vec![]),
            needing("b", vec![]),
        ]);
        run.finish(Failed);
        assert_eq!(run.posted, ["a", "b"]);
        assert_eq!(run.results()[0], "-");
        run.succeed();
        assert_eq!(run.results(), ["blocked", "failed", "done"]);
    }

    #[test]
    fn needs_with_on_choose_a_branch() {
        for (outcome, expected) in [(Succeeded, "good"), (Failed, "bad")] {
            let mut run = Run::new(vec![
                step("a"),
                needing("good", vec![need("a", Some(&["done"]))]),
                needing("bad", vec![need("a", Some(&["failed", "aborted"]))]),
            ]);
            run.finish(outcome);
            assert_eq!(run.posted, ["a", expected]);
            run.succeed();
            assert!(!run.plan.is_open());
            let blocked = if expected == "good" { 2 } else { 1 };
            assert_eq!(run.results()[blocked], "blocked");
            assert_eq!(run.state().steps[blocked].status, "blocked");
            assert!(run.state().steps[blocked].ended.is_some());
        }
    }

    #[test]
    fn named_results_replace_done_only() {
        let branches = || {
            vec![
                step("a"),
                needing("none", vec![need("a", Some(&["no_mission"]))]),
                needing("done", vec![need("a", Some(&["done"]))]),
            ]
        };
        let mut run = Run::new(branches());
        run.plan.report_result("no_mission".into());
        run.succeed();
        assert_eq!(run.posted, ["a", "none"]);
        assert_eq!(run.results()[0], "no_mission");
        assert_eq!(run.state().steps[0].status, "succeeded");
        run.succeed();
        assert_eq!(run.plan.succeeded(), Some(true));

        let mut run = Run::new(branches());
        run.plan.report_result("no_mission".into());
        run.finish(Failed);
        assert_eq!(run.results(), ["failed", "blocked", "blocked"]);
    }

    #[test]
    fn steps_switched_off_end_as_skipped_when_their_turn_comes() {
        let off = |id| TaskConfig {
            off: true,
            entry: String::new(),
            ..step(id)
        };
        let mut run = Run::new(vec![
            step("a"),
            off("b"),
            step("c"),
            needing("d", vec![need("b", Some(&["skipped"]))]),
            needing("e", vec![need("b", Some(&["done"]))]),
        ]);
        let state = run.state();
        assert_eq!(state.steps[1].status, "idle");
        assert!(state.steps[1].off && state.steps[1].result.is_none());
        assert!(!run.plan.set_skip("b", true));
        run.succeed();
        assert_eq!(run.posted, ["a", "c"]);
        assert_eq!(run.state().steps[1].status, "skipped");
        run.succeed();
        run.succeed();
        assert_eq!(run.posted, ["a", "c", "d"]);
        assert_eq!(run.results()[4], "blocked");
        assert_eq!(run.plan.succeeded(), Some(true));
    }

    #[test]
    fn a_run_with_nothing_to_post_ends_cleanly() {
        let off = |id| TaskConfig {
            off: true,
            ..step(id)
        };
        let run = Run::new(vec![
            off("a"),
            needing("b", vec![need("a", Some(&["done"]))]),
            off("c"),
        ]);
        assert!(run.posted.is_empty());
        assert!(!run.plan.is_open());
        assert_eq!(run.results(), ["skipped", "blocked", "skipped"]);
        assert_eq!(run.plan.succeeded(), Some(true));
    }

    #[test]
    fn a_need_outside_this_run_counts_as_met() {
        let run = Run::new(vec![needing("a", vec![need("gone", Some(&["done"]))])]);
        assert_eq!(run.posted, ["a"]);
        let mut alone = step("b");
        alone.after = Some("gone".into());
        assert_eq!(Run::new(vec![alone]).posted, ["b"]);
    }

    #[test]
    fn steps_waiting_for_each_other_end_as_blocked() {
        let mut run = Run::new(vec![
            step("a"),
            needing("b", vec![need("c", None)]),
            needing("c", vec![need("b", None)]),
            needing("d", vec![need("d", None)]),
        ]);
        assert!(run.plan.set_skip("c", true));
        run.succeed();
        assert_eq!(run.results(), ["done", "blocked", "skipped", "blocked"]);
        assert!(!run.plan.is_open());
        assert_eq!(run.plan.succeeded(), Some(true));
    }

    #[test]
    fn a_pending_step_can_be_skipped_until_it_is_posted() {
        let mut run = Run::new(vec![step("a"), step("b"), step("c")]);
        assert!(!run.plan.set_skip("a", true));
        assert!(!run.plan.set_skip("unknown", true));
        assert!(run.plan.set_skip("b", true));
        assert!(run.state().steps[1].skip);
        assert_eq!(run.state().steps[1].status, "pending");
        assert!(run.plan.set_skip("c", true));
        assert!(run.plan.set_skip("c", false));
        run.succeed();
        assert_eq!(run.posted, ["a", "c"]);
        assert!(!run.plan.set_skip("b", false));
        assert!(!run.plan.set_skip("c", true));
        assert_eq!(run.results(), ["done", "skipped", "-"]);
    }

    #[test]
    fn a_posted_step_cannot_be_skipped_before_it_starts() {
        let mut plan = RunPlan::default();
        plan.append(vec![step("a")], None, 0);
        let (turn, _) = plan.next(1).unwrap();
        plan.posted(turn, 7);
        assert_eq!(plan.statuses()["a"], "pending");
        assert!(!plan.set_skip("a", true));
        assert!(plan.can_abort("a"));
    }

    #[test]
    fn an_aborted_step_is_followed_by_the_next_one() {
        let mut run = Run::new(vec![step("a"), step("b")]);
        run.plan.begin_abort("a", 90);
        assert_eq!(run.state().aborting.as_deref(), Some("a"));
        run.end(Cancelled);
        assert!(run.plan.next(5).is_none());
        assert!(!run.plan.end_abort(91));
        assert!(run.plan.is_open());
        assert!(run.plan.end_abort(90));
        run.advance();
        assert_eq!(run.posted, ["a", "b"]);
        assert_eq!(run.state().aborting, None);
        assert_eq!(run.state().steps[0].status, "aborted");
        run.succeed();
        assert_eq!(run.results(), ["aborted", "done"]);
        assert_eq!(run.plan.succeeded(), Some(true));
    }

    #[test]
    fn aborting_the_last_step_keeps_the_run_open_until_the_stop_has_ended() {
        let mut run = Run::new(vec![step("a")]);
        run.plan.begin_abort("a", 90);
        run.end(Cancelled);
        assert!(run.plan.is_open());
        assert!(run.plan.end_abort(90));
        run.advance();
        assert_eq!(run.posted, ["a"]);
        assert!(!run.plan.is_open());
    }

    #[test]
    fn clean_up_runs_once_before_the_next_step_that_plays() {
        let leaves = |id| TaskConfig {
            leaves: true,
            ..step(id)
        };
        let builtin = TaskConfig {
            entry: "MXU_SLEEP".into(),
            ..step("wait")
        };
        let mut run = Run::new(vec![
            leaves("a"),
            builtin,
            step("b"),
            leaves("c"),
            step("d"),
        ]);
        run.abort("a");
        assert_eq!(run.posted, ["a", "wait"]);
        run.succeed();
        assert_eq!(run.posted, ["a", "wait", CLEANUP]);
        let state = run.state();
        assert!(state.cleaning);
        assert_eq!(state.steps[2].status, "pending");
        assert!(!run.plan.can_abort("b"));
        assert!(run.plan.report_progress(StepProgress::default()).is_none());
        run.finish(Failed);
        assert!(!run.state().cleaning);
        assert_eq!(run.posted[3..], ["b"]);
        run.succeed();
        run.abort("c");
        assert_eq!(run.posted[4..], ["c", CLEANUP]);
        run.succeed();
        run.succeed();
        assert_eq!(run.posted.last().unwrap(), "d");
        assert_eq!(run.plan.succeeded(), Some(true));
    }

    #[test]
    fn a_failure_that_may_strand_the_game_is_cleaned_up_before_the_next_step_that_plays() {
        let theatre = || TaskConfig {
            leaves: true,
            strands: true,
            ..step("theatre")
        };
        let builtin = TaskConfig {
            entry: "MXU_SLEEP".into(),
            ..step("wait")
        };
        let mut run = Run::new(vec![theatre(), builtin.clone(), step("b"), step("c")]);
        run.finish(Failed);
        run.succeed();
        assert_eq!(run.posted, ["theatre", "wait", CLEANUP]);
        run.succeed();
        run.succeed();
        assert_eq!(run.posted[3..], ["b", "c"]);

        let mut run = Run::new(vec![theatre(), builtin]);
        run.finish(Failed);
        run.succeed();
        assert_eq!(run.posted, ["theatre", "wait"]);
        assert!(!run.plan.is_open());
    }

    #[test]
    fn an_aborted_last_step_is_still_cleaned_up() {
        let leaves = TaskConfig {
            leaves: true,
            ..step("a")
        };
        let mut run = Run::new(vec![leaves, needing("b", vec![need("a", Some(&["done"]))])]);
        run.abort("a");
        assert_eq!(run.posted, ["a", CLEANUP]);
        assert!(run.plan.is_open());
        assert_eq!(run.state().steps[1].status, "blocked");
        run.succeed();
        assert!(!run.plan.is_open());
        assert_eq!(run.plan.succeeded(), Some(true));
    }

    #[test]
    fn no_clean_up_when_nothing_was_left_behind() {
        let mut run = Run::new(vec![step("a"), step("b")]);
        run.abort("a");
        assert_eq!(run.posted, ["a", "b"]);

        let leaves = TaskConfig {
            leaves: true,
            ..step("a")
        };
        let mut run = Run::new(vec![leaves.clone(), step("b")]);
        run.succeed();
        assert_eq!(run.posted, ["a", "b"]);

        let mut plan = RunPlan::default();
        plan.append(chain(vec![leaves, step("b")]), None, 0);
        let (turn, _) = plan.next(1).unwrap();
        plan.posted(turn, 1);
        plan.begin_abort("a", 2);
        plan.finish(1, Cancelled, 2);
        plan.end_abort(2);
        assert_eq!(plan.next(3).unwrap().0, Turn::Step(1));
    }

    #[test]
    fn a_step_can_be_skipped_while_the_clean_up_runs() {
        let mut run = Run::new(vec![
            TaskConfig {
                leaves: true,
                ..step("a")
            },
            step("b"),
            step("c"),
        ]);
        run.abort("a");
        assert_eq!(run.posted, ["a", CLEANUP]);
        assert!(run.plan.set_skip("b", true));
        run.succeed();
        assert_eq!(run.posted, ["a", CLEANUP, "c"]);
    }

    #[test]
    fn only_the_current_abortable_step_can_be_aborted() {
        let fixed = TaskConfig {
            abortable: false,
            ..step("b")
        };
        let mut run = Run::new(vec![step("a"), fixed, step("c")]);
        assert!(!run.plan.can_abort("c"));
        assert!(!run.plan.can_abort("unknown"));
        assert!(run.plan.can_abort("a"));
        run.plan.begin_abort("a", 90);
        assert!(!run.plan.can_abort("a"));
        run.end(Cancelled);
        run.plan.end_abort(90);
        assert!(!run.plan.can_abort("a"));
        run.advance();
        assert!(!run.plan.can_abort("a"));
        assert!(!run.plan.can_abort("b"));
        assert!(!run.state().steps[1].abortable);
        run.plan.begin_abort("b", 91);
        assert!(!run.plan.is_aborting());
        run.succeed();
        run.plan.stop(20);
        assert!(!run.plan.can_abort("c"));
    }

    #[test]
    fn a_step_that_ended_by_itself_keeps_its_result() {
        for (outcome, result) in [(Succeeded, "done"), (Failed, "failed")] {
            let mut run = Run::new(vec![
                TaskConfig {
                    leaves: true,
                    ..step("a")
                },
                step("b"),
            ]);
            run.plan.begin_abort("a", 90);
            run.end(outcome);
            assert!(run.plan.next(5).is_none());
            assert!(run.plan.end_abort(90));
            run.advance();
            assert_eq!(run.posted, ["a", "b"]);
            assert_eq!(run.results()[0], result);
        }
    }

    #[test]
    fn a_stop_wins_over_everything() {
        let mut run = Run::new(vec![
            step("a"),
            step("b"),
            TaskConfig {
                off: true,
                ..step("c")
            },
            step("d"),
            step("e"),
        ]);
        run.succeed();
        run.plan.set_skip("d", true);
        run.plan.begin_abort("b", 90);
        run.plan.stop(20);
        assert!(!run.plan.is_open());
        assert_eq!(run.state().aborting, None);
        run.end(Cancelled);
        assert!(!run.plan.end_abort(90));
        assert!(run.plan.next(21).is_none());
        assert!(!run.plan.set_skip("e", true));
        assert_eq!(
            run.results(),
            ["done", "stopped", "skipped", "skipped", "stopped"]
        );
        assert_eq!(run.state().steps[4].status, "cancelled");
        assert_eq!(run.state().steps[4].began, None);
        assert_eq!(run.plan.succeeded(), Some(false));
    }

    #[test]
    fn a_step_that_ended_just_before_the_stop_keeps_its_result() {
        let mut run = Run::new(vec![step("a"), step("b")]);
        run.plan.stop(20);
        run.end(Succeeded);
        assert_eq!(run.results(), ["done", "stopped"]);
        assert_eq!(run.plan.succeeded(), Some(false));
    }

    #[test]
    fn a_step_cancelled_by_someone_else_was_not_aborted() {
        let mut run = Run::new(vec![
            TaskConfig {
                leaves: true,
                ..step("a")
            },
            step("b"),
        ]);
        run.end(Cancelled);
        run.plan.stop(20);
        assert_eq!(run.results(), ["stopped", "stopped"]);
    }

    #[test]
    fn a_foreign_stop_during_an_abort_ends_the_run() {
        let mut run = Run::new(vec![step("a"), step("b")]);
        run.plan.begin_abort("a", 90);
        run.end(Cancelled);
        assert!(!run.plan.end_abort(89));
        run.plan.stop(20);
        assert_eq!(run.results(), ["aborted", "stopped"]);
        assert!(run.plan.next(21).is_none());
    }

    #[test]
    fn a_rejected_step_fails_and_the_rest_continues() {
        let mut plan = RunPlan::default();
        plan.append(chain(vec![step("a"), step("b")]), None, 0);
        let (turn, _) = plan.next(1).unwrap();
        plan.rejected(turn, 1);
        assert_eq!(plan.statuses()["a"], "failed");
        assert_eq!(plan.next(2).unwrap().0, Turn::Step(1));
    }

    #[test]
    fn appended_steps_join_the_end() {
        let mut run = Run::new(vec![step("a"), step("b")]);
        run.plan.append(vec![step("c")], None, 50);
        assert!(run.plan.next(51).is_none());
        run.succeed();
        run.succeed();
        assert_eq!(run.posted, ["a", "b", "c"]);
        assert_eq!(run.state().began, Some(0));
        run.succeed();
        assert!(!run.plan.is_open());
        run.plan.append(vec![step("d")], None, 60);
        assert!(run.plan.is_open());
        run.advance();
        assert_eq!(run.posted.last().unwrap(), "d");
    }

    #[test]
    fn steps_without_an_id_run_but_are_not_shown() {
        let raw = TaskConfig {
            entry: "Raw".into(),
            ..Default::default()
        };
        let mut run = Run::new(vec![step("a"), raw]);
        run.succeed();
        assert_eq!(run.posted, ["a", "Raw"]);
        assert_eq!(run.state().steps.len(), 1);
        run.finish(Failed);
        assert_eq!(run.plan.succeeded(), Some(false));
    }

    #[test]
    fn late_or_foreign_events_do_not_change_the_current_step() {
        let mut run = Run::new(vec![step("a"), step("b")]);
        let first = run.task_id();
        run.succeed();
        run.plan.finish(first, Failed, 30);
        run.plan.finish(999, Failed, 30);
        assert_eq!(run.results(), ["done", "-"]);
    }

    #[test]
    fn progress_belongs_to_the_current_step() {
        let mut run = Run::new(vec![step("a"), step("b")]);
        let progress = StepProgress {
            parts: vec![ProgressPart {
                done: 1,
                total: None,
                unit: "局".into(),
            }],
            until: Some(5),
        };
        let id = run.plan.report_progress(progress.clone());
        assert_eq!(id.as_deref(), Some("a"));
        run.succeed();
        let state = run.state();
        assert_eq!(state.steps[0].progress, Some(progress));
        assert_eq!(state.steps[1].progress, None);
    }
}
