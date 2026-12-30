import { useEffect, useMemo, useState } from 'react';
import { toast } from 'sonner';
import { create } from 'zustand';
import i18n from '@/i18n';
import { useAppStore } from '@/stores/appStore';
import {
  loadRunHistory,
  loadRunRecord,
  RUN_HISTORY_UPDATED_EVENT,
  saveMissedRun,
} from '@/services/runHistoryService';
import type { RunHistoryRecord } from '@/services/runHistoryService';
import type { AutoConnectPhase, TaskStartOptions } from '@/services/taskStartService';
import { maaService } from '@/services/maaService';
import type { InstanceRun, StepRun } from '@/stores/types';
import type { Instance } from '@/types/interface';
import { loggers } from '@/utils/logger';

export type { InstanceRun, StepRun } from '@/stores/types';

interface RunState {
  starting: boolean;
  stopping: boolean;
  phase: AutoConnectPhase;
  /** 上一次启动失败的工作流和原因 */
  failed?: { id: string; text: string };
  /** 正在等待启动前的程序的工作流 */
  waiting: string | null;
  /** 各工作流的运行记录，最新的在前。没有日志，要显示日志时用 useFullRecord */
  records: Record<string, RunHistoryRecord[]>;
  /** 要在步骤上显示结果的记录。再次运行、修改步骤或关闭后不再显示 */
  shown: Record<string, string | undefined>;
}

export const useRun = create<RunState>(() => ({
  starting: false,
  stopping: false,
  phase: 'idle',
  waiting: null,
  records: {},
  shown: {},
}));

interface Engine {
  start: (instance: Instance, options?: TaskStartOptions) => Promise<void>;
  stop: (id: string) => Promise<void>;
}

/** 由 Toolbar 提供，运行的过程都在那里 */
export const engine: Engine = { start: async () => {}, stop: async () => {} };

/** 正在进行的，或最近一次运行的各个步骤 */
export function useStepRuns(id: string): Record<string, StepRun> {
  const steps = useAppStore((s) => s.instanceRun[id]?.steps);
  return useMemo(() => Object.fromEntries((steps ?? []).map((step) => [step.id, step])), [steps]);
}

const changeRun = (id: string, change: (run: InstanceRun) => InstanceRun) =>
  useAppStore.setState(({ instanceRun }) =>
    instanceRun[id] ? { instanceRun: { ...instanceRun, [id]: change(instanceRun[id]) } } : {},
  );

/** 按下后马上显示，后端的状态稍后才会刷新 */
async function ask(request: Promise<boolean>, accept: () => void, late: string) {
  try {
    const done = await request;
    if (done) accept();
    else toast.info(late);
    return done;
  } catch (e) {
    loggers.ui.error('跳过或中止步骤失败:', e);
    toast.error('操作失败，请重试');
    return false;
  }
}

/** 跳过还没有开始的步骤，skip 为 false 时取消跳过。失败时已经提示用户 */
export const skipStep = (id: string, stepId: string, skip: boolean) =>
  ask(
    maaService.skipStep(id, stepId, skip),
    () =>
      changeRun(id, (run) => ({
        ...run,
        steps: run.steps.map((step) => (step.id === stepId ? { ...step, skip } : step)),
      })),
    '步骤已开始或已结束，无法更改',
  );

/** 中止正在运行的步骤，后面的步骤继续运行。失败时已经提示用户 */
export const abortStep = (id: string, stepId: string) =>
  ask(
    maaService.abortStep(id, stepId),
    () =>
      changeRun(id, (run) => {
        const going = run.steps.some(({ id: at, status }) => at === stepId && status === 'running');
        return going ? { ...run, aborting: stepId } : run;
      }),
    '步骤已结束或正在停止，无法中止',
  );

export const hideResult = (id: string) =>
  useRun.setState(({ shown, failed }) => ({
    shown: { ...shown, [id]: undefined },
    failed: failed?.id === id ? undefined : failed,
  }));

const NO_GAME = '未检测到游戏，请先打开并登录';

/** 启动失败的具体原因写在日志里，后面可能还有供排查用的警告 */
export function whyFailed(id: string) {
  let reason = '启动失败';
  for (const { type, message } of [...(useAppStore.getState().instanceLogs[id] ?? [])].reverse()) {
    if (type === 'error') {
      const why = message.replace(`${i18n.t('taskList.autoConnect.startFailed')}: `, '');
      return why === i18n.t('taskList.autoConnect.noWindowFound') ? NO_GAME : why;
    }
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

/** 包括日志的记录。日志读到之前是空的 */
export function useFullRecord(instanceId = '', recordId = ''): RunHistoryRecord | undefined {
  const brief = useRun((s) => s.records[instanceId]?.find(({ id }) => id === recordId));
  const [full, setFull] = useState<RunHistoryRecord>();
  // 运行结束前写入的记录，之后会用同一个 ID 再写入一次
  const saved = brief?.endedAt;
  useEffect(() => {
    if (!saved) return;
    let gone = false;
    loadRunRecord(instanceId, recordId).then(
      (record) => gone || setFull(record),
      (e) => loggers.ui.warn('读取运行记录失败:', e),
    );
    return () => {
      gone = true;
    };
  }, [instanceId, recordId, saved]);
  return brief && full?.id === recordId ? full : brief;
}

/** 运行结束后读入新的记录，并显示它的结果 */
export function watchRuns() {
  const finished = new Set<string>();
  // 开始运行时最新的记录，保存得慢时要避免把它当成这次的结果
  const previous = new Map<string, string | undefined>();
  const show = async (id: string) => {
    const [latest] = await loadRecords(id);
    const running = useAppStore.getState().instances.find((i) => i.id === id)?.isRunning;
    if (!latest || running || latest.id === previous.get(id) || !finished.delete(id)) return;
    useRun.setState(({ shown }) => ({ shown: { ...shown, [id]: latest.id } }));
  };
  const saved = (e: Event) =>
    void show((e as CustomEvent<{ instanceId: string }>).detail.instanceId);
  window.addEventListener(RUN_HISTORY_UPDATED_EVENT, saved);

  // 网页收不到保存记录的事件
  const poll = (id: string, left = 10) =>
    setTimeout(async () => {
      if (finished.has(id)) await show(id);
      if (finished.has(id) && left > 1) poll(id, left - 1);
    }, 1500);

  const stop = useAppStore.subscribe((state, before) => {
    if (state.instances === before.instances) return;
    for (const { id, isRunning } of state.instances) {
      const was = before.instances.find((i) => i.id === id)?.isRunning ?? false;
      if (isRunning === was) continue;
      if (isRunning) {
        finished.delete(id);
        hideResult(id);
        void loadRecords(id).then(([latest]) => previous.set(id, latest?.id));
      } else {
        finished.add(id);
        poll(id);
      }
    }
  });
  return () => {
    window.removeEventListener(RUN_HISTORY_UPDATED_EVENT, saved);
    stop();
  };
}
