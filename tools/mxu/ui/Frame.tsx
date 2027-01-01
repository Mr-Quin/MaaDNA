import { useEffect, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import clsx from 'clsx';
import { ChevronDown, Copy, Minus, Settings2, Square, Unplug, X } from 'lucide-react';
import { ContextMenu, useContextMenu, type MenuItem } from '@/components/ContextMenu';
import icon from '../../src-tauri/icons/icon.png';
import { useAppStore } from '@/stores/appStore';
import { isTauri } from '@/utils/paths';
import {
  cannotRunHere,
  embedded,
  listenAcross,
  refreshRemote,
  selectTarget,
  useRemoteShown,
  useRemoteStore,
} from './remote';
import { RemoteDialog } from './RemoteDialog';
import { ICON } from './ui';
import { UpdateButton, UpdateDialog } from './UpdateDialog';
import './ui.css';

const system = isTauri() ? (/Mac|Windows/.exec(navigator.userAgent)?.[0] ?? '') : '';

function ComputerPicker() {
  const { target, machines, link } = useRemoteStore();
  const os = useAppStore((s) => s.backendOS);
  const { state: menu, showAt, hide } = useContextMenu();
  const button = useRef<HTMLButtonElement>(null);
  const remoteOnly = cannotRunHere(os);

  // 启动时先知道所选的，后读到已添加的
  const names = machines.length || !target ? machines.map((m) => m.name) : [target];
  const open = () => {
    const box = button.current?.getBoundingClientRect();
    if (!box) return;
    const items: MenuItem[] = names.map((name) => ({
      id: `computer:${name}`,
      label: name,
      checked: name === target,
      onClick: () => selectTarget(name),
    }));
    items.unshift({
      id: 'here',
      label: '本机',
      shortcut: remoteOnly ? '仅支持 Windows' : undefined,
      disabled: remoteOnly,
      checked: !target && !remoteOnly,
      onClick: () => selectTarget(''),
    });
    items.push({ id: 'divider', label: '', divider: true });
    if (remoteOnly && target)
      items.push({
        id: 'leave',
        label: `断开「${target}」`,
        icon: Unplug,
        onClick: () => selectTarget(''),
      });
    items.push({
      id: 'manage',
      label: names.length ? '管理远程电脑' : '添加远程电脑',
      icon: Settings2,
      onClick: () => useRemoteStore.setState({ managing: true }),
    });
    showAt({ x: box.right - 200, y: box.bottom + 4 }, items);
  };

  let dot = remoteOnly ? '' : 'ok';
  if (target) dot = { idle: 'warn', working: 'warn', connected: 'ok', failed: 'bad' }[link.state];
  return (
    <>
      <button
        ref={button}
        id="computer-picker"
        type="button"
        className="pick"
        title="运行游戏的电脑"
        aria-haspopup="menu"
        aria-expanded={menu.isOpen}
        onClick={open}
      >
        <i className={clsx('dot', dot)} />
        <span className="cut">{target || (remoteOnly ? '选择电脑' : '本机')}</span>
        <ChevronDown {...ICON} size={14} />
      </button>
      {menu.isOpen && (
        <>
          {/* 点在远程电脑的网页上时，这个窗口收不到，要先盖住它 */}
          {createPortal(<div className="veil" onMouseDown={hide} />, document.body)}
          <ContextMenu items={menu.items} position={menu.position} onClose={hide} />
        </>
      )}
    </>
  );
}

function WindowButtons() {
  const [maximized, setMaximized] = useState(false);
  useEffect(() => {
    const window = import('@tauri-apps/api/window').then((api) => api.getCurrentWindow());
    const read = async () => setMaximized(await (await window).isMaximized());
    void read();
    const listening = window.then((w) => w.onResized(read));
    return () => void listening.then((stop) => stop());
  }, []);
  const act = async (what: 'minimize' | 'toggleMaximize' | 'close') => {
    const { getCurrentWindow } = await import('@tauri-apps/api/window');
    await getCurrentWindow()[what]();
  };
  const size = maximized ? '还原' : '最大化';
  return (
    <span className="win">
      <button type="button" title="最小化" aria-label="最小化" onClick={() => act('minimize')}>
        <Minus {...ICON} />
      </button>
      <button type="button" title={size} aria-label={size} onClick={() => act('toggleMaximize')}>
        {maximized ? <Copy {...ICON} size={13} /> : <Square {...ICON} size={12} />}
      </button>
      <button type="button" title="关闭" aria-label="关闭" onClick={() => act('close')}>
        <X {...ICON} />
      </button>
    </span>
  );
}

/** 连接的进度和问题 */
function RemoteNotice({ shown, opening }: { shown: boolean; opening: boolean }) {
  const { target, link } = useRemoteStore();
  const text = link.text || link.note || (opening ? '正在打开远程电脑的界面' : '');
  if (!target || (shown && !text)) return null;
  const failed = link.state === 'failed';
  return (
    <div className="notice">
      <span role="status" className={clsx('grow', failed && 'bad')}>
        {text}
        {!shown && (
          <span className="dim">
            {text && ' '}下面是本机的工作流，在这里修改不会同步到「{target}」。
          </span>
        )}
      </span>
      {failed && (
        <button type="button" className="link" onClick={() => selectTarget(target)}>
          重新连接
        </button>
      )}
      {(failed || opening || link.state === 'working') && (
        <button type="button" className="link" onClick={() => selectTarget('')}>
          取消
        </button>
      )}
    </div>
  );
}

/** 标题栏，下面是本机的界面，或者远程电脑的网页界面 */
export function Frame({ children, toaster }: { children: ReactNode; toaster: ReactNode }) {
  const { target, link, managing } = useRemoteStore();
  const shown = useRemoteShown();
  // 重新连接后网页要重新加载
  const [opened, setOpened] = useState(0);

  useEffect(() => {
    if (!isTauri()) return;
    void refreshRemote();
    if (!target) return;
    const timer = setInterval(() => void refreshRemote(), 1000);
    return () => clearInterval(timer);
  }, [target]);

  useEffect(() => {
    if (!shown) setOpened(0);
  }, [shown]);
  useEffect(listenAcross, []);

  return (
    <div className="dna">
      {!embedded && (
        <header className={clsx('bar', system)} data-tauri-drag-region>
          <img src={icon} alt="" width={20} height={20} data-tauri-drag-region />
          <span className="s grow" data-tauri-drag-region>
            MaaDNA
          </span>
          <UpdateButton />
          {isTauri() && <ComputerPicker />}
          {system === 'Windows' && <WindowButtons />}
        </header>
      )}
      {isTauri() && <RemoteNotice shown={shown} opening={shown && opened !== link.times} />}
      <div className="fill" hidden={shown}>
        {children}
      </div>
      {shown && (
        <iframe
          key={link.times}
          id="remote"
          aria-label={`「${target}」的界面`}
          src={link.url}
          allow="clipboard-write"
          inert={link.state !== 'connected'}
          onLoad={() => setOpened(link.times)}
          className={clsx('fill', link.state !== 'connected' && 'faded')}
        />
      )}
      {managing && <RemoteDialog />}
      <UpdateDialog />
      {toaster}
    </div>
  );
}
