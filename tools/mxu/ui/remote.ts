import { invoke } from '@tauri-apps/api/core';
import { openUrl } from '@tauri-apps/plugin-opener';
import { toast } from 'sonner';
import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { isTauri } from '@/utils/paths';
import { loggers } from '@/utils/logger';
import { useAppStore } from '@/stores/appStore';
import { isReplacing } from './update';

export interface Machine {
  name: string;
  host: string;
  folder: string;
}

/** 含义见 src/remote/link.py 的 Link.fresh */
interface Link {
  state: 'idle' | 'working' | 'connected' | 'failed';
  name: string;
  text: string;
  url: string;
  times: number;
  note: string;
}

const IDLE: Link = { state: 'idle', name: '', text: '', url: '', times: 0, note: '' };

interface RemoteState {
  /** 要控制的电脑的名称，空的是本机 */
  target: string;
  machines: Machine[];
  link: Link;
  /** 正在显示管理远程电脑的对话框 */
  managing: boolean;
}

export const useRemoteStore = create<RemoteState>()(
  persist((): RemoteState => ({ target: '', machines: [], link: IDLE, managing: false }), {
    name: 'maadna-remote',
    partialize: ({ target }) => ({ target }),
  }),
);

const { getState: get, setState: set } = useRemoteStore;

const call = <T>(name: string, asked: object = {}) =>
  invoke<T>('remote_call', { call: name, asked });

/** 游戏只能在 Windows 上运行，在别的系统上只能控制别的电脑 */
export const cannotRunHere = (os: string) => os !== '' && os !== 'windows';

/** 远程控制时，这个网页显示在另一台电脑的 MaaDNA 窗口里 */
export const embedded = window.self !== window.top;

/** 是否显示远程电脑的界面。断线重连期间仍然显示，尚未连上和连接失败时显示本机的 */
export const useRemoteShown = () =>
  useRemoteStore(
    ({ target, link }) =>
      !!target && !!link.url && (link.state === 'connected' || link.state === 'working'),
  );

/** 本机的任务不能开始的原因，可以开始时是空的 */
export function startBlocked() {
  if (!isTauri()) return '';
  const { target, link } = get();
  if (!target)
    return cannotRunHere(useAppStore.getState().backendOS) ? '尚未选择运行游戏的电脑' : '';
  if (link.state === 'connected') return `正在控制「${target}」，请在窗口中操作`;
  return link.state === 'failed' ? `无法连接「${target}」` : `正在连接「${target}」`;
}

/** 在这台电脑上不能运行游戏，网页看的是打开它的那台 */
export const useCannotRunHere = () => cannotRunHere(useAppStore((s) => s.backendOS));

export function useStartBlocked() {
  useRemoteStore();
  useAppStore((s) => s.backendOS);
  return startBlocked();
}

// 连着的就是所选的电脑，也要重新连接
let again = false;

async function follow() {
  try {
    let got: Pick<RemoteState, 'machines' | 'link'>;
    for (;;) {
      got = await call('state');
      if (isReplacing()) return;
      const { target } = get();
      if (!target) {
        got.link = IDLE;
        await invoke('remote_close');
        break;
      }
      if (!got.machines.some((m) => m.name === target)) {
        set({ target: '' });
      } else if (got.link.name === target && !again) {
        break;
      } else {
        again = false;
        await call('connect', { name: target });
      }
    }
    const { machines, link } = get();
    if (JSON.stringify({ machines, link }) !== JSON.stringify(got)) set(got);
  } catch (e) {
    if (get().link.state === 'failed') return;
    loggers.ui.error('远程控制出错:', e);
    set({
      link: { ...IDLE, state: 'failed', text: '无法启动远程控制。请重新安装 MaaDNA。' },
    });
  }
}

let following: Promise<void> | undefined;

/** 读取连接状态。连着的不是所选的电脑时，改连所选的。同时只进行一次，否则会重复连接 */
export function refreshRemote() {
  // 后台的程序会占用正在替换的文件
  if (isReplacing()) return Promise.resolve();
  following ??= follow().finally(() => {
    following = undefined;
  });
  return following;
}

function connect(target: string) {
  again = true;
  set({ target, link: { ...IDLE, state: 'working', text: '正在连接' } });
  void refreshRemote();
}

/** 选择要控制的电脑。已经连着时不变，连接失败时重新连接 */
export function selectTarget(target: string) {
  if (!target) {
    set({ target, link: IDLE });
    void refreshRemote();
  } else if (target !== get().target || get().link.state === 'failed') {
    connect(target);
  }
}

/** 返回要告诉用户的问题，没有问题时是空的 */
export async function saveMachine(machine: Machine, old: string) {
  const selected = old !== '' && old === get().target;
  try {
    const { problem, name } = await call<{ problem: string; name: string }>('save', {
      machine,
      old,
    });
    // 地址可能也改了，要用新的重新连接
    if (!problem && selected) connect(name);
    return problem;
  } finally {
    // 没有选择远程电脑时，它会结束后台的程序，否则更新时文件被占用
    await refreshRemote();
  }
}

export async function removeMachine(name: string) {
  try {
    await call('remove', { name });
  } finally {
    await refreshRemote();
  }
}

/** 外面的窗口和里面的网页之间的消息 */
type Message =
  | { maadna: 'stop' }
  | { maadna: 'stopping' }
  | { maadna: 'idle' }
  | { maadna: 'open'; url: string };

const WINDOWS = ['tauri://localhost', 'http://tauri.localhost', 'https://tauri.localhost'];

/** 网页还没有打开时收不到消息，所以要重复发送，直到它回应 */
let stopping: ReturnType<typeof setInterval> | undefined;
let answered: Message['maadna'] | undefined;

/** 停止快捷键由外面的窗口收到，要转给正在控制的电脑 */
export function stopRemote() {
  const { target, link } = get();
  if (!target) return;
  if (link.state !== 'connected') {
    toast.error(`${startBlocked()}，未能发送停止请求`);
    return;
  }
  if (stopping) return;
  answered = undefined;
  const until = Date.now() + 10_000;
  const settle = () => {
    clearInterval(stopping);
    stopping = undefined;
    if (answered === 'stopping') toast.info(`正在停止「${target}」上的任务`);
    else if (answered === 'idle') toast.info(`「${target}」上没有正在运行的任务`);
    else toast.error(`未能向「${target}」发送停止请求，请在那台电脑上停止任务`);
  };
  const send = () => {
    if (answered === 'stopping' || Date.now() > until - (answered ? 7_000 : 0)) return settle();
    const { link: now } = get();
    const page = document.querySelector<HTMLIFrameElement>('#remote')?.contentWindow;
    const message: Message = { maadna: 'stop' };
    if (now.url) page?.postMessage(message, new URL(now.url).origin);
  };
  stopping = setInterval(send, 300);
  send();
}

/** 里面的网页不能自己打开浏览器，把点击的链接交给外面的窗口 */
export function openOutside(url: string) {
  const message: Message = { maadna: 'open', url };
  window.parent.postMessage(message, '*');
}

function listenInside() {
  const receive = ({ source, origin, data }: MessageEvent<Message>) => {
    if (source !== window.parent || !WINDOWS.includes(origin)) return;
    if (data?.maadna !== 'stop') return;
    const stop = new CustomEvent('mxu-stop-tasks', { cancelable: true });
    // 任务的状态可能还没有读入，外面的窗口会再问几次
    const answer: Message = { maadna: document.dispatchEvent(stop) ? 'idle' : 'stopping' };
    window.parent.postMessage(answer, origin);
  };
  const click = (e: MouseEvent) => {
    const link = (e.target as Element).closest?.<HTMLAnchorElement>('a[target=_blank]');
    if (!link) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    openOutside(link.href);
  };
  window.addEventListener('message', receive);
  window.addEventListener('click', click, { capture: true });
  return () => {
    window.removeEventListener('message', receive);
    window.removeEventListener('click', click, { capture: true });
  };
}

function listenOutside() {
  const receive = ({ source, origin, data }: MessageEvent<Message>) => {
    const { url } = get().link;
    const page = document.querySelector<HTMLIFrameElement>('#remote')?.contentWindow;
    if (!url || !page || source !== page || origin !== new URL(url).origin) return;
    if (data?.maadna === 'stopping' || data?.maadna === 'idle') answered = data.maadna;
    if (data?.maadna === 'open' && /^https?:/.test(data.url)) void openUrl(data.url);
  };
  window.addEventListener('message', receive);
  return () => window.removeEventListener('message', receive);
}

export const listenAcross = () =>
  isTauri() ? listenOutside() : embedded ? listenInside() : undefined;
