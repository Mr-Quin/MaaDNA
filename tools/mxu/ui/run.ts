import { create } from 'zustand';
import { useAppStore } from '@/stores/appStore';
import {
  loadRunHistory,
  RUN_HISTORY_UPDATED_EVENT,
  saveMissedRun,
} from '@/services/runHistoryService';
import type { RunHistoryRecord } from '@/services/runHistoryService';
import type { AutoConnectPhase, TaskStartOptions } from '@/services/taskStartService';
import type { Instance } from '@/types/interface';
import { loggers } from '@/utils/logger';

interface RunState {
  starting: boolean;
  stopping: boolean;
  phase: AutoConnectPhase;
  /** 上一次启动失败的工作流和原因 */
  failed?: { id: string; text: string };
  /** 正在等待启动前的程序的工作流 */
  waiting: string | null;
  /** 各工作流的运行记录，最新的在前 */
  records: Record<string, RunHistoryRecord[]>;
  /** 要在步骤上显示结果的记录。再次运行、修改步骤或关闭后不再显示 */
  shown: Record<string, string | undefined>;
  /** 开始运行的时间。网页在运行途中打开时不知道 */
  since: Record<string, number | undefined>;
}

export const useRun = create<RunState>(() => ({
  starting: false,
  stopping: false,
  phase: 'idle',
  waiting: null,
  records: {},
  shown: {},
  since: {},
}));

interface Engine {
  start: (instance: Instance, options?: TaskStartOptions) => Promise<void>;
  stop: (id: string) => Promise<void>;
}

/** 由 Toolbar 提供，运行的过程都在那里 */
export const engine: Engine = { start: async () => {}, stop: async () => {} };

export const hideResult = (id: string) =>
  useRun.setState(({ shown, failed }) => ({
    shown: { ...shown, [id]: undefined },
    failed: failed?.id === id ? undefined : failed,
  }));

/** 启动失败的具体原因写在日志里，后面可能还有供排查用的警告 */
export function whyFailed(id: string) {
  let reason = '启动失败';
  for (const { type, message } of [...(useAppStore.getState().instanceLogs[id] ?? [])].reverse()) {
    if (type === 'error') return message;
    if (type !== 'warning') break;
    reason = message;
  }
  return reason;
}

/** 没能开始运行。定时运行时没有人在看，要留下记录 */
export function missRun(id: string, text: string) {
  useRun.setState({ failed: { id, text } });
  const instance = useAppStore.getState().instances.find((i) => i.id === id);
  if (!instance?.origin?.tools && !instance?.origin?.lists) void saveMissedRun(id, text);
}

export async function loadRecords(id: string) {
  try {
    const records = await loadRunHistory(id);
    useRun.setState((state) => ({ records: { ...state.records, [id]: records } }));
    return records;
  } catch (e) {
    loggers.ui.warn('读取运行记录失败:', e);
    return [];
  }
}

/** 运行结束后读入新的记录，并显示它的结果 */
export function watchRuns() {
  const finished = new Set<string>();
  const show = async (id: string) => {
    const [latest] = await loadRecords(id);
    const running = useAppStore.getState().instances.find((i) => i.id === id)?.isRunning;
    if (!latest || running || !finished.delete(id)) return;
    useRun.setState(({ shown }) => ({ shown: { ...shown, [id]: latest.id } }));
  };
  const saved = (e: Event) =>
    void show((e as CustomEvent<{ instanceId: string }>).detail.instanceId);
  window.addEventListener(RUN_HISTORY_UPDATED_EVENT, saved);

  const stop = useAppStore.subscribe((state, before) => {
    if (state.instances === before.instances) return;
    for (const { id, isRunning } of state.instances) {
      const was = before.instances.find((i) => i.id === id)?.isRunning ?? false;
      if (isRunning === was) continue;
      if (isRunning) {
        finished.delete(id);
        hideResult(id);
        useRun.setState(({ since }) => ({ since: { ...since, [id]: Date.now() } }));
      } else {
        finished.add(id);
        // 网页收不到保存记录的事件
        setTimeout(() => finished.has(id) && void show(id), 1500);
      }
    }
  });
  return () => {
    window.removeEventListener(RUN_HISTORY_UPDATED_EVENT, saved);
    stop();
  };
}
