import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { useAppStore } from '@/stores/appStore';
import type { PageView } from '@/stores/types';

/** 工作流页面右侧显示的内容 */
export type Panel =
  | { kind: 'add'; at: number }
  | { kind: 'step'; id: string }
  | { kind: 'start' }
  | undefined;

interface UiState {
  panel: Panel;
  /** 侧边栏中的工作流列表是否展开 */
  listOpen: boolean;
  deviceOpen: boolean;
  /** 在运行记录中打开的记录 */
  record?: { instanceId: string; id: string };
  /** 刚新建或正在重命名的工作流，它的名称输入框要获得焦点 */
  naming?: string;
}

export const useUi = create<UiState>()(
  persist((): UiState => ({ panel: undefined, listOpen: true, deviceOpen: true }), {
    name: 'maadna-ui',
    partialize: ({ listOpen, deviceOpen }) => ({ listOpen, deviceOpen }),
  }),
);

export const openPanel = (panel: Panel) => useUi.setState({ panel });

export function openPage(page: PageView) {
  useUi.setState({ panel: undefined, record: undefined });
  useAppStore.getState().setCurrentPage(page);
}

export function openWorkflow(id: string) {
  useAppStore.getState().setActiveInstance(id);
  openPage('main');
}

export function openSettings(section: string) {
  useAppStore.getState().setSettingsTargetSection(section);
  openPage('settings');
}

export function openRecord(instanceId: string, id: string) {
  openPage('history');
  useUi.setState({ record: { instanceId, id } });
}

export const ICON = { size: 16, strokeWidth: 1.7, 'aria-hidden': true } as const;
