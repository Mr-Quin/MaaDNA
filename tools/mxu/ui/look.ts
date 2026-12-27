import type { RunHistoryTask } from '@/services/runHistoryService';
import type { StepRun } from './run';
import { resultsOf } from './steps';

/** 卡片的样子。没有运行过、也没有要显示的结果时是空的 */
export type Look = 'waiting' | 'running' | 'done' | 'failed' | 'passed';

export const LOOKS: Record<string, Look | undefined> = {
  pending: 'waiting',
  running: 'running',
  succeeded: 'done',
  failed: 'failed',
  skipped: 'passed',
  aborted: 'passed',
  blocked: 'passed',
  cancelled: 'passed',
};

export function lookOf(
  run: StepRun | undefined,
  past: RunHistoryTask | undefined,
): Look | undefined {
  if (run) return run.off ? undefined : LOOKS[run.status];
  return past && (past.status === 'pending' ? 'passed' : LOOKS[past.status]);
}

/** 停止时还没有开始的步骤，结果也是「已停止」，显示为未运行 */
export const pastResult = ({ result, startedAt }: RunHistoryTask) =>
  result === 'stopped' && !startedAt ? null : result;

const PLAIN: Record<Look, string> = {
  waiting: '等待中',
  running: '运行中',
  done: '已完成',
  failed: '失败',
  passed: '未运行',
};

/** 结果的文字。旧的记录里没有结果，只有状态 */
export const resultLabel = (taskName: string, result: string | null | undefined, look: Look) =>
  (result && resultsOf(taskName)[result]) || PLAIN[look];

/** 「已完成 1/5 局，本局 12/20 轮」 */
export function progressText(progress: StepRun['progress']) {
  const parts = progress?.parts ?? [];
  return parts
    .map(({ done, total, unit }, i) => {
      const count = total ? `${done}/${total} ${unit}` : `${done} ${unit}`;
      return i ? `本${parts[i - 1].unit} ${count}` : `已完成 ${count}`;
    })
    .join('，');
}
