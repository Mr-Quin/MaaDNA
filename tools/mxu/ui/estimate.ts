import {
  MAX_LOGS_PER_RUN,
  type RunHistoryRecord,
  type RunHistoryTask,
} from '@/services/runHistoryService';
import { useAppStore } from '@/stores/appStore';
import type { InstanceRun, StepProgress, StepRun } from '@/stores/types';
import type { Instance, SelectedTask } from '@/types/interface';
import { MXU_SLEEP_TASK_NAME, MXU_WAITUNTIL_TASK_NAME } from '@/types/specialTasks';
import { isEndless, settingsOf } from './steps';

/** 只看最近几次，游戏更新和换角色后用时会变 */
const RECENT = 10;

/** 旧的记录没有保存时间，用这个任务的第一条和最后一条日志代替 */
function loggedTime({ logs }: RunHistoryRecord, { maaTaskId }: RunHistoryTask) {
  if (maaTaskId === undefined) return undefined;
  const own = logs.filter((entry) => entry.taskId === maaTaskId);
  if (own.length < 2) return undefined;
  // 日志过多时会删去最早的，这时不知道什么时候开始
  if (logs.length >= MAX_LOGS_PER_RUN && own[0] === logs[0]) return undefined;
  const times = own.map(({ timestamp }) => Date.parse(timestamp));
  return Math.max(...times) - Math.min(...times);
}

function tookOf(record: RunHistoryRecord, task: RunHistoryTask) {
  const { startedAt, endedAt } = task;
  if (startedAt && endedAt) return Date.parse(endedAt) - Date.parse(startedAt);
  return loggedTime(record, task);
}

function median(times: number[]) {
  const sorted = [...times].sort((a, b) => a - b);
  const middle = sorted.length >> 1;
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}

const typed = (step: SelectedTask, name: string) =>
  Object.values(step.optionValues)
    .map((value) => (value.type === 'input' ? value.values[name] : undefined))
    .find((text) => text !== undefined);

/** 这个步骤通常的用时（毫秒）。records 中最新的在前。没有运行过时不知道 */
export function usual(
  records: RunHistoryRecord[],
  step: SelectedTask,
  settings = settingsOf(step),
): number | undefined {
  // 等到指定时间的用时取决于什么时候开始，与以前的无关
  if (step.taskName === MXU_WAITUNTIL_TASK_NAME) return undefined;
  if (step.taskName === MXU_SLEEP_TASK_NAME) return Number(typed(step, 'sleep_time') ?? 5) * 1000;

  const ended = records.flatMap((record) =>
    record.tasks.flatMap((task) => {
      if (task.status !== 'succeeded') return [];
      const took = tookOf(record, task);
      return took === undefined ? [] : [{ task, took }];
    }),
  );
  // 没有可做的事而提前结束的很快，只有这样的记录时才参考
  const full = ended.filter(({ task }) => !task.result || task.result === 'done');
  const done = full.some(({ task }) => task.stepId === step.id) ? full : ended;
  const own = ({ task }: (typeof ended)[number]) => task.stepId === step.id;
  const same = ({ task }: (typeof ended)[number]) => task.taskName === step.taskName;
  const alike = done.filter((run) => run.task.settings === settings && (own(run) || same(run)));
  // 只列出计划的用时由设置决定，设置相同才能参考
  const planned = ended.filter(
    (run) =>
      run.task.result === 'plan' && run.task.settings === settings && (own(run) || same(run)),
  );
  const found = [alike, planned, done.filter(own), done.filter(same)].find((runs) => runs.length);
  return found && median(found.slice(0, RECENT).map(({ took }) => took));
}

/** 已完成的部分，0 到 1。不限次数时不知道全部有多少 */
export function fraction(progress: StepProgress | null | undefined): number | undefined {
  const parts = progress?.parts ?? [];
  const endless = parts.findIndex(({ total }) => !total);
  const known = endless < 0 ? parts : parts.slice(0, endless);
  if (!known.length) return undefined;
  const part = known.reduceRight((inside, { done, total }) => (done + inside) / total!, 0);
  return Math.min(1, Math.max(0, part));
}

/** 这个步骤还要多久（毫秒）。没有进度，也没有以前的用时可以参考时不知道 */
export function remaining(
  run: StepRun,
  usually: number | undefined,
  now: number,
): number | undefined {
  if (run.off || run.skip || run.ended !== null) return 0;
  if (run.began === null) return usually;

  const elapsed = Math.max(0, now - run.began);
  const part = fraction(run.progress);
  // 进度越多，按现在的速度推算的结果越可信，占的比重越大
  const byPace = part ? (elapsed * (1 - part)) / part : undefined;
  const byUsual = usually === undefined ? undefined : Math.max(0, usually - elapsed);
  const left =
    byPace === undefined || byUsual === undefined
      ? (byPace ?? byUsual)
      : part! * byPace + (1 - part!) * byUsual;

  const until = run.progress?.until;
  if (!until || until <= now) return left;
  return Math.max(until - now, left ?? 0);
}

/** 从 from 开始等待，会等到什么时候。已过今天的时间时是明天 */
function waitsTo(step: SelectedTask, from: number) {
  // 按运行游戏的电脑的时区计算
  const offset =
    60_000 * (useAppStore.getState().backendUtcOffset ?? -new Date(from).getTimezoneOffset());
  const [hours, minutes] = (typed(step, 'target_time') ?? '08:00').split(':').map(Number);
  const date = new Date(from + offset);
  date.setUTCHours(hours, minutes, 0, 0);
  if (date.getTime() <= from + offset) date.setUTCDate(date.getUTCDate() + 1);
  return date.getTime() - offset;
}

/** 预计会得到什么结果。还没有运行的步骤按正常完成计算 */
function expected(steps: SelectedTask[], runs: Map<string, StepRun>) {
  const known = new Map<string, string>();
  const look = (step: SelectedTask, path: string[]): string => {
    const run = runs.get(step.id)!;
    if (run.result) return run.result;
    if (run.off || run.skip) return 'skipped';
    const cached = known.get(step.id);
    if (cached) return cached;
    if (path.includes(step.id)) return 'blocked';
    const met = (step.needs ?? []).every(({ step: id, on }) => {
      const other = steps.find((one) => one.id === id);
      if (!other || !runs.has(id)) return true;
      return on?.length ? on.includes(look(other, [...path, step.id])) : true;
    });
    const result = run.status === 'running' || met ? 'done' : 'blocked';
    known.set(step.id, result);
    return result;
  };
  return (step: SelectedTask) => look(step, []);
}

/** 整个工作流还要多久（毫秒）。有一个要运行的步骤不知道时，就不知道 */
export function runRemaining(
  { selectedTasks }: Pick<Instance, 'selectedTasks'>,
  run: InstanceRun | undefined,
  records: RunHistoryRecord[],
  now: number,
): number | undefined {
  if (!run?.steps.length) return undefined;
  const runs = new Map(run.steps.map((step) => [step.id, step]));
  const resultOf = expected(selectedTasks, runs);
  let total = 0;
  for (const step of selectedTasks) {
    const going = runs.get(step.id);
    if (!going || going.off || going.ended !== null || resultOf(step) !== 'done') continue;
    if (isEndless(step)) return undefined;
    const start = now + total;
    const left =
      step.taskName === MXU_WAITUNTIL_TASK_NAME
        ? Math.max(0, waitsTo(step, going.began ?? start) - start)
        : remaining(going, usual(records, step), now);
    if (left === undefined || Number.isNaN(left)) return undefined;
    total += left;
  }
  return total;
}
