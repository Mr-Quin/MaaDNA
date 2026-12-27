import type { RunHistoryRecord } from '@/services/runHistoryService';
import type { TaskRunStatus } from '@/stores/types';
import type { Instance, SelectedTask } from '@/types/interface';

type Statuses = Record<string, TaskRunStatus>;

/** 正在运行哪些步骤，以及运行到第几个 */
export function progressOf(instance: Instance, statuses: Statuses = {}) {
  // 已关闭的步骤也有结果，不计入步数
  const steps = instance.selectedTasks.filter(({ id, enabled }) => {
    const status = statuses[id] ?? 'idle';
    return status !== 'idle' && (enabled || status !== 'skipped');
  });
  const running = steps.findIndex((step) => statuses[step.id] === 'running');
  const next = steps.findIndex((step) => statuses[step.id] === 'pending');
  const at = [running, next, steps.length - 1].find((i) => i >= 0) ?? 0;
  return { steps, at };
}

export type StepState = 'done' | 'failed' | 'running' | 'waiting' | undefined;

const STATES: Partial<Record<string, StepState>> = {
  succeeded: 'done',
  failed: 'failed',
  running: 'running',
  pending: 'waiting',
};

export function stateOf(
  step: SelectedTask,
  running: boolean,
  statuses: Statuses | undefined,
  record: RunHistoryRecord | undefined,
): StepState {
  if (running) return STATES[statuses?.[step.id] ?? ''];
  const status = record?.tasks.find((task) => task.stepId === step.id)?.status;
  return status === 'succeeded' || status === 'failed' ? STATES[status] : undefined;
}

/** 日志可能带有图片和记录的位置，只取第一行文字 */
export const firstLine = (message: string) =>
  message
    .replace(/<[^>]*>/g, '')
    .trim()
    .split('\n')[0];

const logsOf = (record: RunHistoryRecord, stepId: string) => {
  const task = record.tasks.find((t) => t.stepId === stepId);
  if (task?.maaTaskId === undefined) return [];
  return record.logs.filter((entry) => entry.taskId === task.maaTaskId).reverse();
};

/** 失败的步骤最后一条说明原因的日志。MXU 自己写的「任务失败：X」不说明原因，没有别的时才用 */
export function reasonOf(record: RunHistoryRecord, stepId: string) {
  const logs = logsOf(record, stepId);
  const reason =
    logs.find((entry) => entry.type === 'focus' || entry.type === 'warning') ??
    logs.find((entry) => entry.type === 'error');
  return {
    text: firstLine(reason?.message ?? ''),
    pictured: logs.some((entry) => entry.html?.includes('<img')),
  };
}

export const lastSaid = (record: RunHistoryRecord, stepId: string) =>
  firstLine(logsOf(record, stepId).find((entry) => entry.type === 'focus')?.message ?? '');

export function resultText(record: RunHistoryRecord) {
  const failed = record.tasks.filter((task) => task.status === 'failed').length;
  if (record.result === 'stopped') return { text: '已停止', tone: '' };
  if (record.result === 'succeeded') {
    const count = (status: string) => record.tasks.filter((task) => task.status === status).length;
    const [aborted, skipped, blocked] = ['aborted', 'skipped', 'blocked'].map(count);
    const others = [
      ...(aborted ? [`中止 ${aborted} 个步骤`] : []),
      ...(skipped ? [`跳过 ${skipped} 个步骤`] : []),
      ...(blocked ? [`${blocked} 个步骤不满足运行条件`] : []),
    ];
    if (others.length && !count('succeeded')) return { text: others.join('，'), tone: '' };
    return { text: others.length ? `已完成，${others.join('，')}` : '全部完成', tone: 'ok' };
  }
  if (!record.tasks.length) return { text: '没有开始运行', tone: 'bad' };
  return { text: `${failed} 个步骤失败`, tone: 'bad' };
}
