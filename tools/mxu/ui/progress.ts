import type { RunHistoryRecord } from '@/services/runHistoryService';
import type { InstanceRun } from '@/stores/types';
import type { Instance, SelectedTask } from '@/types/interface';

/** 正在运行哪些步骤，以及运行到第几个 */
export function progressOf({ selectedTasks }: Instance, run?: InstanceRun) {
  // 已关闭的步骤也有结果，不计入步数
  const runs = (run?.steps ?? []).filter(({ off }) => !off);
  const steps = runs.map((step) => selectedTasks.find(({ id }) => id === step.id));
  const first = (wanted: string) => runs.findIndex(({ status }) => status === wanted);
  const at = [first('running'), first('pending'), runs.length - 1].find((i) => i >= 0) ?? 0;
  return { steps, at };
}

/** 步骤在这次运行中是否成功，没有运行完时不知道 */
export function stateOf(step: SelectedTask, record: RunHistoryRecord | undefined) {
  const status = record?.tasks.find((task) => task.stepId === step.id)?.status;
  if (status === 'succeeded') return 'done';
  return status === 'failed' ? 'failed' : undefined;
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

/**
 * 失败的步骤最后一条说明原因的日志。冒号结尾的是截图的标题。
 * MXU 自己写的「任务失败：X」不说明原因，没有别的时才用。
 */
export function reasonOf(record: RunHistoryRecord, stepId: string) {
  const logs = logsOf(record, stepId);
  const reason =
    logs.find(
      ({ type, message }) =>
        type === 'warning' || (type === 'focus' && !firstLine(message).endsWith('：')),
    ) ?? logs.find((entry) => entry.type === 'error');
  return {
    text: firstLine(reason?.message ?? ''),
    pictured: logs.some((entry) => entry.html?.includes('<img')),
  };
}

export const lastSaid = (record: RunHistoryRecord, stepId: string) =>
  firstLine(
    logsOf(record, stepId).find(({ type }) => type === 'focus' || type === 'warning')?.message ??
      '',
  );

export function resultText(record: RunHistoryRecord) {
  const count = (status: string) => record.tasks.filter((task) => task.status === status).length;
  if (record.result === 'stopped') return { text: '已停止', tone: '' };
  if (record.result === 'succeeded') {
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
  const failed = count('failed');
  const text = failed ? `${failed} 个步骤失败` : `运行中断，${count('pending')} 个步骤未完成`;
  return { text, tone: 'bad' };
}
