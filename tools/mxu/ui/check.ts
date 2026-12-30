import type { RunHistoryRecord } from '@/services/runHistoryService';
import type { InstanceRun } from '@/stores/types';
import type { Instance } from '@/types/interface';
import { progressOf, reasonOf, stateOf } from './progress';
import type { useRun } from './run';

export const CHECK = 'Check';

const stepOf = (tools?: Instance) =>
  tools?.selectedTasks.find(({ taskName }) => taskName === CHECK);

/** 其他工具也在同一个实例里运行，要找到检查的那一次 */
export function latestCheck(tools: Instance | undefined, records: RunHistoryRecord[] = []) {
  const step = stepOf(tools);
  return records.find(({ tasks }) => tasks.some(({ stepId }) => stepId === step?.id));
}

/** 「检查运行环境」现在的情况。没有检查过，或者中途停止时是空的 */
export function checkOf(
  tools: Instance | undefined,
  run: InstanceRun | undefined,
  failed: ReturnType<typeof useRun.getState>['failed'],
  record: RunHistoryRecord | undefined,
): { running?: boolean; done?: boolean; problem?: string } {
  const step = stepOf(tools);
  if (!tools || !step) return {};
  if (tools.isRunning) {
    const { steps, at } = progressOf(tools, run);
    // 刚开始的几秒还不知道运行的是哪一个工具
    return { running: !steps.length || steps[at]?.id === step.id };
  }
  if (failed?.id === tools.id) return { problem: `未能开始检查：${failed.text}` };
  const state = stateOf(step, record);
  if (record && state === 'failed')
    return { problem: reasonOf(record, step.id).text || '检查未通过，请重试' };
  return { done: state === 'done' };
}
