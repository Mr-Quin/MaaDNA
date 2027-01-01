import { useEffect } from 'react';
import { create } from 'zustand';
import { localFileExists } from '@/services/contentResolver';
import { maaService } from '@/services/maaService';
import { useAppStore } from '@/stores/appStore';
import type { Instance } from '@/types/interface';
import { getDesktopWindowFilters } from '@/utils/controller';
import { loggers } from '@/utils/logger';
import { isTauri } from '@/utils/paths';
import {
  cannotRunHere,
  selectTarget,
  startBlocked,
  useStartBlocked,
  useRemoteStore,
} from './remote';
import { badNeeds, nameOf, unfilled } from './steps';
import { openPage, openPanel, openWorkflow } from './ui';
import { isReplacing, useUpdate } from './update';
import { isBusy } from './workflows';

/** 检测到反作弊提示后，由 src/ 写入。只有玩家能解除 */
const LATCH = 'config/anticheat_stop';

export const useLatch = create(() => ({ locked: false }));

export const isLocked = () => localFileExists(LATCH);

const readLatch = () =>
  isLocked().then(
    (locked) => useLatch.setState({ locked }),
    (e) => loggers.ui.warn('读取反作弊锁定状态失败:', e),
  );

export function useWatchLatch() {
  const running = useAppStore((s) => s.instances.some((i) => i.isRunning));
  useEffect(() => {
    void readLatch();
    const timer = setInterval(() => void readLatch(), 5000);
    return () => clearInterval(timer);
  }, [running]);
}

/** 游戏窗口是否存在。只有 Windows 上能查，查不到时是空的 */
export const useGame = create<{ open?: boolean }>(() => ({}));

export function useWatchGame() {
  const os = useAppStore((s) => s.backendOS);
  const controller = useAppStore((s) => s.projectInterface?.controller[0]);
  useEffect(() => {
    if (os !== 'windows' || !controller) return;
    const { classRegex, titleRegex } = getDesktopWindowFilters(controller);
    const look = async () => {
      if (document.hidden) return;
      const windows = await maaService.findWin32Windows(classRegex, titleRegex).catch(() => null);
      useGame.setState({ open: windows ? windows.length > 0 : undefined });
    };
    void look();
    const timer = setInterval(() => void look(), 10_000);
    return () => clearInterval(timer);
  }, [os, controller]);
}

export interface Block {
  text: string;
  bad?: true;
  action?: { label: string; onClick: () => void };
}

/** 现在不能运行任何任务的原因 */
export function useBlock(id?: string): Block | undefined {
  const remote = useStartBlocked();
  const { target, link } = useRemoteStore();
  const os = useAppStore((s) => s.backendOS);
  const instances = useAppStore((s) => s.instances);
  useAppStore((s) => s.instanceStarting);
  useAppStore((s) => s.startingElsewhere);
  const { locked } = useLatch();
  const replacing = useUpdate(isReplacing);

  if (replacing) return { text: '正在安装更新，完成后将自动重启' };
  if (locked) return { text: '检测到反作弊提示，任务已锁定', bad: true };
  if (remote || (!isTauri() && cannotRunHere(os))) {
    if (!isTauri()) return { text: '游戏只能在 Windows 电脑上运行' };
    if (!target)
      return {
        text: startBlocked(),
        action: {
          label: '选择电脑',
          onClick: () => document.getElementById('computer-picker')?.click(),
        },
      };
    if (link.state !== 'failed') return { text: remote };
    return {
      text: remote,
      bad: true,
      action: { label: '重新连接', onClick: () => selectTarget(target) },
    };
  }
  const other = instances.find((i) => i.id !== id && isBusy(i));
  if (!other) return undefined;
  if (other.origin?.tools) return { text: '正在运行工具' };
  if (other.origin?.lists)
    return {
      text: '正在更新清单',
      action: { label: '查看', onClick: () => openPage('inventory') },
    };
  return {
    text: `正在运行「${other.name}」`,
    action: { label: '查看', onClick: () => openWorkflow(other.id) },
  };
}

/** 这个工作流还不能运行的原因 */
export function unready(instance: Instance): Block | undefined {
  const steps = instance.selectedTasks.filter((step) => step.enabled);
  if (!steps.length)
    return {
      text: '没有已开启的步骤',
      action: {
        label: '添加步骤',
        onClick: () => openPanel({ kind: 'add', at: instance.selectedTasks.length }),
      },
    };
  for (const step of steps) {
    const option = unfilled(step);
    if (option)
      return {
        text: `「${nameOf(step)}」的「${option}」未设置或格式不正确`,
        action: { label: '去设置', onClick: () => openPanel({ kind: 'step', id: step.id }) },
      };
  }
  const bad = badNeeds(instance.selectedTasks);
  if (bad)
    return {
      text: bad.text,
      action: { label: '去设置', onClick: () => openPanel({ kind: 'step', id: bad.id }) },
    };
  return undefined;
}
