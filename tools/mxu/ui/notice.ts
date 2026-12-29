import { invoke } from '@tauri-apps/api/core';
import { useAppStore } from '@/stores/appStore';
import { loggers } from '@/utils/logger';
import { isTauri } from '@/utils/paths';

/** 发到「设置 → 通知」中的地址。只用于 agent 自己发不出通知的时候 */
async function send(title: string, message: string) {
  const notice = useAppStore.getState().globalOptionValues.Notice;
  const address = notice?.type === 'input' ? notice.values.address?.trim() : '';
  if (!isTauri() || !address) return;
  try {
    await invoke('send_notice', { address, title, message });
  } catch (e) {
    loggers.ui.warn('发送通知失败:', e);
  }
}

export const NOT_FOUND = '没有找到该工作流，可能已重命名或删除。';

export const noticeMissed = (name: string, reason: string) =>
  send(`MaaDNA：「${name}」未能运行`, reason);

export function noticeBroken(id: string, reason: string) {
  const { name } = useAppStore.getState().instances.find((i) => i.id === id) ?? {};
  return send(`MaaDNA：「${name}」意外中断`, reason);
}
