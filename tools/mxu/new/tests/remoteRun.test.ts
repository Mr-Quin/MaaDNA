import assert from 'node:assert/strict';
import { after, afterEach, before, beforeEach, mock, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { act, createElement } from 'react';
import { createRoot } from 'react-dom/client';
import { createServer, type ViteDevServer } from 'vite';
import type { StepRun } from '../src/stores/types';
import type { RunHistoryRecord, RunHistoryTask } from '../src/services/runHistoryService';

type Remote = typeof import('../src/maadna/remote');
type Link = ReturnType<Remote['useRemoteStore']['getState']>['link'];
type Machine = import('../src/maadna/remote').Machine;

const PAGE = 'http://127.0.0.1:12701';
const WINDOW = 'http://tauri.localhost';

let server: ViteDevServer;
let appStore: typeof import('../src/stores/appStore');
let remote: Remote;
/** 显示在另一台电脑的窗口里的网页 */
let inside: Remote;
let run: typeof import('../src/maadna/run');
let traces: typeof import('../src/maadna/traces');
let notice: typeof import('../src/maadna/notice');
let ui: typeof import('../src/maadna/ui');
let look: typeof import('../src/maadna/look');

const saved = new Map<string, string>();
const storage = {
  getItem: (key: string) => saved.get(key) ?? null,
  setItem: (key: string, value: string) => saved.set(key, value),
  removeItem: (key: string) => saved.delete(key),
};

/** 收到的消息和接收方要求的来源 */
class Frame {
  got: [unknown, string][] = [];
  postMessage = (message: unknown, origin: string) => void this.got.push([message, origin]);
}
let frame: Frame | undefined;
const parent = new Frame();

const page = Object.assign(new EventTarget(), {
  nodeType: 9,
  activeElement: null,
  querySelector: (what: string) =>
    what === '#remote' && frame ? { contentWindow: frame } : undefined,
});

const NOTHING: Link = { state: 'idle', name: '', text: '', url: '', times: 0, note: '' };

/** 后台的程序，行为与 src/remote/client.py 相同 */
const client = {
  machines: [] as Machine[],
  link: NOTHING,
  broken: false,
  problem: '',
  asked: [] as string[],
  answer(call: string, asked: { name?: string; machine?: Machine; old?: string }): unknown {
    if (call !== 'state') this.asked.push(`${call} ${asked.name ?? asked.machine?.name}`);
    if (this.broken) throw new Error('程序已退出');
    if (call === 'state') return structuredClone({ machines: this.machines, link: this.link });
    if (call === 'connect') {
      const text = '正在连接';
      this.link = { ...NOTHING, state: 'working', name: asked.name!, text };
    } else if (call === 'save') {
      if (this.problem) return { problem: this.problem, name: '' };
      const machine = asked.machine!;
      const name = machine.name || machine.host;
      const others = this.machines.filter((m) => m.name !== asked.old);
      this.machines = [...others, { ...machine, name }];
      return { problem: '', name };
    } else if (call === 'remove') {
      this.machines = this.machines.filter((m) => m.name !== asked.name);
    }
    return {};
  },
  close() {
    this.asked.push('close');
    this.link = NOTHING;
  },
};

let history: Record<string, RunHistoryRecord[]> = {};
let files: Record<string, string> = {};
let invoked: [string, unknown][] = [];
const of = (command: string) =>
  invoked.filter(([name]) => name === command).map(([, args]) => args);
let commands: Record<string, (args: never) => unknown> = {};
const COMMANDS: typeof commands = {
  remote_call: ({ call, asked }: { call: string; asked: object }) => client.answer(call, asked),
  remote_close: () => client.close(),
  get_data_dir: () => '.',
  // 后端按运行的先后给出，最早的在前
  get_run_history: ({ instanceId }: { instanceId: string }) =>
    [...(history[instanceId] ?? [])].reverse().map((record) => ({ ...record, logs: [] })),
  get_run_record: ({ instanceId, recordId }: { instanceId: string; recordId: string }) =>
    history[instanceId].find(({ id }) => id === recordId),
  read_local_file: ({ filename }: { filename: string }) => {
    if (!(filename in files)) throw new Error('找不到文件');
    return files[filename];
  },
};

const originals = ['window', 'document', 'localStorage', 'sessionStorage', 'DOMParser'].map(
  (name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)] as const,
);
const define = (name: string, value: unknown) =>
  Object.defineProperty(globalThis, name, { configurable: true, writable: true, value });

const tauri = {
  __TAURI__: {},
  __TAURI_INTERNALS__: {
    invoke: async (command: string, args: never) => {
      invoked.push([command, args]);
      return commands[command]?.(args) ?? null;
    },
  },
};

/** 改为普通的网页，返回后恢复成桌面端的窗口 */
async function onWebPage(act: () => unknown) {
  Reflect.deleteProperty(window, '__TAURI__');
  try {
    await act();
  } finally {
    Object.assign(window, tauri);
  }
}

before(async () => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });
  commands = COMMANDS;
  const view = Object.assign(new EventTarget(), {
    location: new URL('http://fixture.invalid/'),
    document: page,
    localStorage: storage,
    sessionStorage: storage,
    HTMLIFrameElement: class {},
    parent,
    ...tauri,
  });
  define('window', Object.assign(view, { self: view, top: view }));
  define('localStorage', storage);
  define('sessionStorage', storage);
  server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)),
    configFile: false,
    optimizeDeps: { noDiscovery: true, include: [] },
    resolve: { alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) } },
    server: { middlewareMode: true, ws: false, watch: null },
    appType: 'custom',
  });
  const load = async <T>(path: string) => (await server.ssrLoadModule(path)) as T;
  appStore = await load('/src/stores/appStore.ts');
  remote = await load('/src/maadna/remote.ts');
  run = await load('/src/maadna/run.ts');
  traces = await load('/src/maadna/traces.ts');
  notice = await load('/src/maadna/notice.ts');
  ui = await load('/src/maadna/ui.ts');
  look = await load('/src/maadna/look.ts');
  Object.assign(window, { top: {} });
  inside = await load('/src/maadna/remote.ts?inside');
  Object.assign(window, { top: window });
  define('document', page);
});

after(async () => {
  await server?.close();
  for (const [name, original] of originals)
    if (original) Object.defineProperty(globalThis, name, original);
    else Reflect.deleteProperty(globalThis, name);
});

let toasts: string[] = [];

beforeEach(async () => {
  Object.assign(client, { machines: [], link: NOTHING, broken: false, problem: '', asked: [] });
  frame = undefined;
  parent.got = [];
  history = {};
  files = {};
  commands = { ...COMMANDS };
  toasts = [];
  const { toast } = await import('sonner');
  mock.method(toast, 'info', (text: string) => void toasts.push(text));
  mock.method(toast, 'error', (text: string) => void toasts.push(`错误：${text}`));
  remote.useRemoteStore.setState({ target: '', machines: [], link: NOTHING, managing: false });
  run.useRun.setState({ failed: undefined, records: {}, shown: {} });
  appStore.useAppStore.setState({
    backendOS: 'windows',
    instances: [],
    instanceRun: {},
    instanceLogs: {},
    globalOptionValues: {},
  });
  invoked = [];
});

let cleanups: (() => void)[] = [];
afterEach(() => {
  mock.timers.reset();
  mock.restoreAll();
  for (const cleanup of cleanups.splice(0)) cleanup();
});

/** 让已经得到结果的 Promise 都处理完 */
const settle = async () => {
  for (let i = 0; i < 30; i++) await Promise.resolve();
};

/** 在组件中使用一个 hook，读到的是最近一次渲染的值 */
async function using<T>(hook: () => T) {
  const container = Object.assign(new EventTarget(), {
    nodeType: 1,
    tagName: 'DIV',
    namespaceURI: 'http://www.w3.org/1999/xhtml',
    ownerDocument: page,
  });
  const root = createRoot(container as never);
  const seen: T[] = [];
  const Probe = ({ read }: { read: () => T }) => {
    seen.push(read());
    return null;
  };
  const show = (read: () => T) =>
    act(async () => {
      root.render(createElement(Probe, { read }));
      await settle();
    });
  await show(hook);
  cleanups.push(() => void act(() => root.unmount()));
  return { seen, now: () => seen[seen.length - 1], show };
}

const PC: Machine = { name: '台式机', host: 'me@desktop', folder: '' };
const LAPTOP: Machine = { name: '笔记本', host: 'me@laptop', folder: '' };
const linked = (more: Partial<Link> = {}): Link => ({
  ...NOTHING,
  state: 'connected',
  name: PC.name,
  url: `${PAGE}/?token=1`,
  times: 1,
  ...more,
});

/** 已经连上台式机 */
function connected(more: Partial<Link> = {}) {
  client.machines = [PC, LAPTOP];
  client.link = linked(more);
  remote.useRemoteStore.setState({
    target: PC.name,
    machines: [PC, LAPTOP],
    link: linked(more),
  });
}
const state = () => remote.useRemoteStore.getState();

test('without a remote computer, Start needs Windows', () => {
  for (const [os, reason] of [
    ['windows', ''],
    ['macos', '尚未选择运行游戏的电脑'],
    ['linux', '尚未选择运行游戏的电脑'],
    // 启动时还没有读到
    ['', ''],
  ]) {
    appStore.useAppStore.setState({ backendOS: os });
    assert.equal(remote.startBlocked(), reason, os);
  }
});

test('nothing starts here while another computer is chosen, and the reason follows the link', () => {
  for (const [now, reason] of [
    ['connected', '正在控制「台式机」，请在窗口中操作'],
    ['working', '正在连接「台式机」'],
    ['idle', '正在连接「台式机」'],
    ['failed', '无法连接「台式机」'],
  ] as const) {
    connected({ state: now });
    assert.equal(remote.startBlocked(), reason);
  }
});

test('a web page starts tasks on the computer that serves it, whatever this window has chosen', async () => {
  connected();
  await onWebPage(() => assert.equal(remote.startBlocked(), ''));
});

test('the reason on the page changes together with the link and the system', async () => {
  const reason = await using(remote.useStartBlocked);
  const cannot = await using(remote.useCannotRunHere);
  assert.deepEqual([reason.now(), cannot.now()], ['', false]);
  await act(async () => appStore.useAppStore.setState({ backendOS: 'macos' }));
  assert.deepEqual([reason.now(), cannot.now()], ['尚未选择运行游戏的电脑', true]);
  await act(async () => connected({ state: 'working' }));
  assert.equal(reason.now(), '正在连接「台式机」');
  await act(async () => remote.useRemoteStore.setState({ link: linked() }));
  assert.equal(reason.now(), '正在控制「台式机」，请在窗口中操作');
});

test('the remote page stays while the connection is restored, and goes when it fails', async () => {
  const shown = await using(remote.useRemoteShown);
  const after = async (target: string, link: Link) => {
    await act(async () => remote.useRemoteStore.setState({ target, link }));
    return shown.now();
  };
  assert.equal(await after('', NOTHING), false);
  assert.equal(await after(PC.name, linked({ state: 'working', url: '' })), false);
  assert.equal(await after(PC.name, linked()), true);
  assert.equal(await after(PC.name, linked({ state: 'working' })), true);
  assert.equal(await after(PC.name, linked({ state: 'failed' })), false);
  assert.equal(await after('', linked()), false);
});

test('choosing a computer connects to it and shows how that goes', async () => {
  client.machines = [PC, LAPTOP];
  remote.selectTarget(PC.name);
  assert.equal(state().target, PC.name);
  assert.equal(state().link.state, 'working');
  await remote.refreshRemote();
  assert.deepEqual(client.asked, ['connect 台式机']);
  assert.deepEqual(state().machines, [PC, LAPTOP]);

  client.link = linked();
  await remote.refreshRemote();
  assert.deepEqual(state().link, linked());
  assert.deepEqual(client.asked, ['connect 台式机']);
});

test('choosing the connected computer again leaves the connection alone', async () => {
  connected();
  remote.selectTarget(PC.name);
  await remote.refreshRemote();
  assert.deepEqual(client.asked, []);
  assert.deepEqual(state().link, linked());
});

test('choosing a computer whose connection failed connects once more', async () => {
  connected({ state: 'failed', url: '', text: '连接失败' });
  await remote.refreshRemote();
  assert.deepEqual(client.asked, [], 'a failed link waits for the player');
  remote.selectTarget(PC.name);
  await remote.refreshRemote();
  assert.deepEqual(client.asked, ['connect 台式机']);
  assert.equal(state().link.state, 'working');
});

test('a computer chosen while another one is being connected wins', async () => {
  client.machines = [PC, LAPTOP];
  let release = () => {};
  commands.remote_call = async ({ call, asked }: { call: string; asked: { name?: string } }) => {
    const said = client.answer(call, asked);
    if (call === 'connect' && asked.name === PC.name)
      await new Promise<void>((done) => (release = done));
    return said;
  };
  remote.selectTarget(PC.name);
  await settle();
  remote.selectTarget(LAPTOP.name);
  release();
  await remote.refreshRemote();
  assert.deepEqual(client.asked, ['connect 台式机', 'connect 笔记本']);
  assert.equal(state().link.name, LAPTOP.name);
});

test('reading the state twice at the same time connects only once', async () => {
  client.machines = [PC];
  remote.useRemoteStore.setState({ target: PC.name });
  await Promise.all([remote.refreshRemote(), remote.refreshRemote()]);
  assert.deepEqual(client.asked, ['connect 台式机']);
});

test('returning to this computer disconnects and closes the background program', async () => {
  connected();
  remote.selectTarget('');
  assert.deepEqual(state().link, NOTHING);
  await remote.refreshRemote();
  assert.deepEqual(client.asked, ['close']);
  assert.equal(state().target, '');
  assert.deepEqual(state().link, NOTHING);
});

test('a chosen computer that is no longer in the list gives way to this one', async () => {
  client.machines = [LAPTOP];
  remote.useRemoteStore.setState({ target: PC.name });
  await remote.refreshRemote();
  assert.equal(state().target, '');
  assert.deepEqual(client.asked, ['close']);
});

test('a background program that does not answer shows as failed, and connects once it answers', async () => {
  client.machines = [PC];
  client.broken = true;
  remote.selectTarget(PC.name);
  await remote.refreshRemote();
  assert.equal(state().link.state, 'failed');
  assert.equal(state().link.text, '无法启动远程控制。请重新安装 MaaDNA。');
  assert.equal(state().target, PC.name);
  await remote.refreshRemote();
  assert.equal(state().link.state, 'failed');

  client.broken = false;
  await remote.refreshRemote();
  assert.deepEqual(client.asked, ['connect 台式机']);
  assert.equal(state().link.state, 'working');
});

test('a lost background program does not hide why the connection had failed', async () => {
  connected({ state: 'failed', url: '', text: '密钥不正确' });
  client.broken = true;
  await remote.refreshRemote();
  assert.equal(state().link.text, '密钥不正确');
});

test('saving the computer in use connects again with its new name and address', async () => {
  connected();
  const moved = { ...PC, name: '新电脑', host: 'me@new' };
  assert.equal(await remote.saveMachine(moved, PC.name), '');
  assert.deepEqual(client.asked, ['save 新电脑', 'connect 新电脑']);
  assert.equal(state().target, '新电脑');
  assert.deepEqual(state().machines, [LAPTOP, moved]);
});

test('a new address under the same name also connects again', async () => {
  connected();
  await remote.saveMachine({ ...PC, host: 'me@new' }, PC.name);
  assert.deepEqual(client.asked, ['save 台式机', 'connect 台式机']);
});

test('saving a computer that is not in use neither connects nor selects it', async () => {
  connected();
  await remote.saveMachine({ ...LAPTOP, host: 'me@new' }, LAPTOP.name);
  assert.deepEqual(client.asked, ['save 笔记本']);
  assert.equal(state().target, PC.name);
  assert.equal(state().machines.find(({ name }) => name === LAPTOP.name)?.host, 'me@new');
});

test('adding a computer while controlling this one stays here and closes the background program', async () => {
  assert.equal(await remote.saveMachine(PC, ''), '');
  assert.equal(state().target, '');
  assert.deepEqual(state().machines, [PC]);
  assert.deepEqual(client.asked, ['save 台式机', 'close']);
});

test('a computer that cannot be saved tells the player why and keeps the connection', async () => {
  connected();
  client.problem = '已有同名的电脑。';
  assert.equal(await remote.saveMachine({ ...PC, name: LAPTOP.name }, PC.name), client.problem);
  assert.deepEqual(client.asked, ['save 笔记本']);
  assert.deepEqual(state().link, linked());
});

test('removing the computer in use returns to this one', async () => {
  connected();
  await remote.removeMachine(PC.name);
  assert.deepEqual(client.asked, ['remove 台式机', 'close']);
  assert.equal(state().target, '');
  assert.deepEqual(state().machines, [LAPTOP]);
});

test('the next launch remembers which computer to control, not its old connection', () => {
  connected();
  assert.deepEqual(JSON.parse(saved.get('maadna-remote')!).state, { target: PC.name });
});

test('reloading the window keeps the computer and its connection', async () => {
  connected();
  // 后台的程序和保存的设置都还在，只有界面重新载入
  const reloaded = (await server.ssrLoadModule('/src/maadna/remote.ts?reloaded')) as Remote;
  assert.equal(reloaded.useRemoteStore.getState().target, PC.name);
  await reloaded.refreshRemote();
  assert.deepEqual(client.asked, []);
  assert.deepEqual(reloaded.useRemoteStore.getState().link, linked());
});

/** 按下停止快捷键，之后 wait 让时间过去 */
function pressStop() {
  const wait = (ms: number) => mock.timers.tick(ms);
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: 1_000_000 });
  cleanups.push(remote.listenAcross()!);
  remote.stopRemote();
  return wait;
}
const say = (data: unknown, source: unknown = frame, origin = PAGE) =>
  window.dispatchEvent(Object.assign(new Event('message'), { data, source, origin }));
const STOP = [{ maadna: 'stop' }, PAGE];

test('the stop key does nothing when this computer is controlled and nothing runs', () => {
  const wait = pressStop();
  wait(20_000);
  assert.deepEqual(toasts, []);
});

test('the stop key says so when the remote computer cannot be reached', () => {
  connected({ state: 'working' });
  frame = new Frame();
  const wait = pressStop();
  wait(20_000);
  assert.deepEqual(frame.got, []);
  assert.deepEqual(toasts, ['错误：正在连接「台式机」，未能发送停止请求']);
});

test('the stop key is passed on, only to the page of the remote computer, until it answers', () => {
  connected();
  frame = new Frame();
  const wait = pressStop();
  assert.deepEqual(frame.got, [STOP]);
  wait(1000);
  assert.ok(frame.got.length > 1);
  assert.ok(frame.got.every(([, origin]) => origin === PAGE));
  assert.deepEqual(toasts, []);

  say({ maadna: 'stopping' });
  wait(1000);
  assert.deepEqual(toasts, ['正在停止「台式机」上的任务']);
  const sent = frame.got.length;
  wait(20_000);
  assert.equal(frame.got.length, sent);
  assert.equal(toasts.length, 1);
});

test('a remote page that opens a moment later still gets the stop key', () => {
  connected();
  const wait = pressStop();
  wait(2000);
  frame = new Frame();
  wait(1000);
  assert.deepEqual(frame.got[0], STOP);
  say({ maadna: 'stopping' });
  wait(1000);
  assert.deepEqual(toasts, ['正在停止「台式机」上的任务']);
});

test('a page that has not read its tasks yet is asked again before nothing is said to run', () => {
  for (const [then, text] of [
    ['idle', '「台式机」上没有正在运行的任务'],
    ['stopping', '正在停止「台式机」上的任务'],
  ]) {
    toasts = [];
    connected();
    frame = new Frame();
    const wait = pressStop();
    say({ maadna: 'idle' });
    wait(2000);
    assert.deepEqual(toasts, []);
    say({ maadna: then });
    wait(2000);
    assert.deepEqual(toasts, [text]);
    mock.timers.reset();
    cleanups.pop()!();
  }
});

test('a remote page that never answers sends the player to that computer', () => {
  connected();
  frame = new Frame();
  const wait = pressStop();
  wait(9000);
  assert.deepEqual(toasts, []);
  wait(2000);
  assert.deepEqual(toasts, ['错误：未能向「台式机」发送停止请求，请在那台电脑上停止任务']);
});

test('a connection lost while stopping sends the player to that computer', () => {
  connected();
  frame = new Frame();
  const wait = pressStop();
  connected({ state: 'failed', url: '' });
  wait(11_000);
  assert.deepEqual(frame.got, [STOP]);
  assert.deepEqual(toasts, ['错误：未能向「台式机」发送停止请求，请在那台电脑上停止任务']);
});

test('pressing the stop key twice asks once, and a later press asks again', () => {
  connected();
  frame = new Frame();
  const wait = pressStop();
  remote.stopRemote();
  assert.equal(frame.got.length, 1);
  say({ maadna: 'stopping' });
  wait(1000);
  assert.equal(toasts.length, 1);

  frame.got = [];
  remote.stopRemote();
  assert.deepEqual(frame.got, [STOP]);
  wait(1000);
  // 上一次的回答不能算作这一次的
  assert.equal(toasts.length, 1);
  say({ maadna: 'stopping' });
  wait(1000);
  assert.equal(toasts.length, 2);
});

test('only the page of the remote computer can answer', () => {
  connected();
  frame = new Frame();
  const wait = pressStop();
  say({ maadna: 'stopping' }, new Frame());
  say({ maadna: 'stopping' }, frame, 'http://elsewhere.invalid');
  say(null);
  say('stopping');
  say({ maadna: 'other' });
  wait(1000);
  assert.deepEqual(toasts, []);
  say({ maadna: 'stopping' });
  wait(1000);
  assert.equal(toasts.length, 1);
});

test('the window opens only web addresses, and only for the remote page', async () => {
  connected();
  frame = new Frame();
  const leave = remote.listenAcross()!;
  const opened = () => of('plugin:opener|open_url').map((args) => (args as { url: string }).url);
  const site = 'https://github.com/Mr-Quin/MaaDNA';
  say({ maadna: 'open', url: 'file:///C:/Windows/System32/calc.exe' });
  say({ maadna: 'open', url: 'javascript:alert(1)' });
  say({ maadna: 'open', url: site }, new Frame());
  say({ maadna: 'open', url: site }, frame, 'http://elsewhere.invalid');
  say({ maadna: 'idle', url: site });
  await settle();
  assert.deepEqual(opened(), []);
  say({ maadna: 'open', url: site });
  await settle();
  assert.deepEqual(opened(), [site]);

  remote.useRemoteStore.setState({ target: '', link: NOTHING });
  say({ maadna: 'open', url: site });
  connected();
  leave();
  say({ maadna: 'open', url: site });
  await settle();
  assert.deepEqual(opened(), [site]);
});

/** 模拟显示在远程控制窗口里的网页 */
async function embeddedPage(act: () => void) {
  await onWebPage(() => {
    const leave = inside.listenAcross()!;
    try {
      act();
    } finally {
      leave();
    }
  });
}

test('the embedded page stops its tasks when the window asks, and says whether any ran', async () => {
  let running = true;
  let asked = 0;
  // Toolbar 有任务要停止时会调用 preventDefault
  const toolbar = (e: Event) => {
    asked++;
    if (running) e.preventDefault();
  };
  document.addEventListener('mxu-stop-tasks', toolbar);
  cleanups.push(() => document.removeEventListener('mxu-stop-tasks', toolbar));
  await embeddedPage(() => {
    say({ maadna: 'stop' }, parent, WINDOW);
    running = false;
    say({ maadna: 'stop' }, parent, 'tauri://localhost');
    assert.deepEqual(parent.got, [
      [{ maadna: 'stopping' }, WINDOW],
      [{ maadna: 'idle' }, 'tauri://localhost'],
    ]);

    say({ maadna: 'stop' }, parent, 'http://elsewhere.invalid');
    say({ maadna: 'stop' }, new Frame(), WINDOW);
    say({ maadna: 'idle' }, parent, WINDOW);
    say(null, parent, WINDOW);
    assert.equal(asked, 2);
  });
  say({ maadna: 'stop' }, parent, WINDOW);
  assert.equal(asked, 2);
  assert.equal(parent.got.length, 2);
});

test('links in the embedded page are opened by the window outside', async () => {
  const link = { href: 'https://github.com/Mr-Quin/MaaDNA' };
  const click = (target: object) => {
    const event = new Event('click', { cancelable: true });
    Object.defineProperty(event, 'target', { value: target });
    window.dispatchEvent(event);
    return event.defaultPrevented;
  };
  const inLink = { closest: (what: string) => (what === 'a[target=_blank]' ? link : null) };
  let reached = 0;
  const others = () => reached++;
  await embeddedPage(() => {
    window.addEventListener('click', others);
    assert.equal(click({ closest: () => null }), false);
    // 点击的可能是整个页面，它没有 closest
    assert.equal(click({}), false);
    assert.deepEqual([parent.got.length, reached], [0, 2]);

    assert.equal(click(inLink), true);
    assert.deepEqual(parent.got, [[{ maadna: 'open', url: link.href }, '*']]);
    assert.equal(reached, 2, 'the page must not open it as well');
  });
  assert.equal(click(inLink), false);
  window.removeEventListener('click', others);
  assert.equal(parent.got.length, 1);
});

test('a page in an ordinary browser tab listens to nobody', () =>
  onWebPage(() => assert.equal(remote.listenAcross(), undefined)));

const iso = (ms: number) => new Date(ms).toISOString();
const NOW = Date.parse('2026-01-02T03:04:05Z');

const record = (id: string, more: Partial<RunHistoryRecord> = {}): RunHistoryRecord => ({
  id,
  startedAt: iso(NOW),
  endedAt: iso(NOW + 60_000),
  result: 'succeeded',
  tasks: [],
  logs: [],
  ...more,
});

const stepRun = (more: Partial<StepRun> = {}): StepRun => ({
  id: 'a',
  status: 'pending',
  result: null,
  began: null,
  ended: null,
  skip: false,
  abortable: true,
  off: false,
  progress: null,
  ...more,
});

const instance = (id: string, isRunning = false, origin = {}) => ({
  id,
  name: id,
  isRunning,
  origin,
  selectedTasks: [],
});
const setRunning = (id: string, isRunning: boolean) =>
  appStore.useAppStore.getState().updateInstance(id, { isRunning });
const recordSaved = (instanceId: string) =>
  window.dispatchEvent(
    new CustomEvent('mxu-run-history-updated', { detail: { instanceId } }) as Event,
  );
const shown = () => run.useRun.getState().shown;

test('a window that just opened is neither starting nor stopping, and shows no dialog', () => {
  const { starting, stopping, waiting, failed } = run.useRun.getInitialState();
  assert.deepEqual([starting, stopping, waiting, failed], [false, false, null, undefined]);
  assert.equal(remote.useRemoteStore.getInitialState().managing, false);
});

/** 每日和周常两个工作流，都有上一次的记录 */
function watch() {
  mock.timers.enable({ apis: ['setTimeout'] });
  history = { daily: [record('daily-1')], weekly: [record('weekly-1')] };
  cleanups.push(run.watchRuns());
  appStore.useAppStore.setState({ instances: [instance('daily'), instance('weekly')] });
}

test('the result of a run is shown on its steps as soon as its record is saved', async () => {
  watch();
  setRunning('daily', true);
  setRunning('daily', false);
  assert.equal(shown().daily, undefined);
  history.daily.unshift(record('daily-2'));
  recordSaved('daily');
  await settle();
  assert.equal(shown().daily, 'daily-2');
  assert.equal(shown().weekly, undefined);
  assert.deepEqual(
    run.useRun.getState().records.daily.map(({ id }) => id),
    ['daily-2', 'daily-1'],
  );
});

test('the result is still shown when another workflow starts right after', async () => {
  watch();
  setRunning('daily', true);
  setRunning('daily', false);
  setRunning('weekly', true);
  history.daily.unshift(record('daily-2'));
  recordSaved('daily');
  await settle();
  assert.deepEqual(shown(), { daily: 'daily-2', weekly: undefined });
});

test('a first run whose record could not be saved shows no result', async () => {
  watch();
  history = {};
  setRunning('daily', true);
  setRunning('daily', false);
  mock.timers.tick(3000);
  await settle();
  assert.equal(shown().daily, undefined);
});

test('a web page, which is not told about the record, shows the result a little later', async () => {
  watch();
  setRunning('daily', true);
  setRunning('daily', false);
  history.daily.unshift(record('daily-2'));
  await settle();
  assert.equal(shown().daily, undefined);
  mock.timers.tick(3000);
  await settle();
  assert.equal(shown().daily, 'daily-2');
});

test('the result of the run before is never shown as the new one', async () => {
  watch();
  setRunning('daily', true);
  await settle();
  setRunning('daily', false);
  await settle();
  mock.timers.tick(1500);
  await settle();
  assert.equal(shown().daily, undefined);
  history.daily.unshift(record('daily-2'));
  mock.timers.tick(1500);
  await settle();
  assert.equal(shown().daily, 'daily-2');
});

test('a result that the player closed does not come back', async () => {
  watch();
  setRunning('daily', true);
  setRunning('daily', false);
  history.daily.unshift(record('daily-2'));
  recordSaved('daily');
  await settle();
  assert.equal(shown().daily, 'daily-2');
  run.hideResult('daily');
  mock.timers.tick(3000);
  recordSaved('daily');
  await settle();
  assert.equal(shown().daily, undefined);
});

test('starting again hides the last result and the last reason for not starting', async () => {
  watch();
  run.useRun.setState({
    shown: { daily: 'daily-1', weekly: 'weekly-1' },
    failed: { id: 'daily', text: '未搜索到任何窗口' },
  });
  setRunning('daily', true);
  assert.deepEqual(shown(), { daily: undefined, weekly: 'weekly-1' });
  assert.equal(run.useRun.getState().failed, undefined);

  // 刚结束就再次运行，上一次的记录这时才保存好
  setRunning('daily', false);
  setRunning('daily', true);
  recordSaved('daily');
  mock.timers.tick(3000);
  await settle();
  assert.equal(shown().daily, undefined);
});

test('a workflow that starts keeps the reason another one did not', () => {
  watch();
  const failed = { id: 'weekly', text: '未搜索到任何窗口' };
  run.useRun.setState({ failed });
  setRunning('daily', true);
  assert.deepEqual(run.useRun.getState().failed, failed);
});

test('results of earlier runs are not shown when the window opens or a workflow is edited', async () => {
  watch();
  appStore.useAppStore.getState().updateInstance('daily', { name: '新名称' });
  mock.timers.tick(3000);
  recordSaved('daily');
  await settle();
  assert.deepEqual(shown(), {});
  assert.equal(run.useRun.getState().records.daily.length, 1);
});

test('records that cannot be read leave the others as they are', async () => {
  history = { daily: [record('daily-1')] };
  await run.loadRecords('daily');
  commands.get_run_history = () => {
    throw new Error('文件已损坏');
  };
  assert.deepEqual(await run.loadRecords('weekly'), []);
  assert.deepEqual(Object.keys(run.useRun.getState().records), ['daily']);
});

const log = (message: string, more = {}) => ({
  id: message,
  timestamp: iso(NOW),
  type: 'info' as const,
  message,
  ...more,
});

test('an opened record gets its log, and never the log of the one opened before', async () => {
  const [one, two] = ['1', '2'].map((id) => record(id, { logs: [log(`第 ${id} 次`)] }));
  history = { daily: [two, one] };
  await run.loadRecords('daily');
  const answers = new Map<string, (record: RunHistoryRecord) => void>();
  commands.get_run_record = ({ recordId }: { recordId: string }) =>
    new Promise((done) => answers.set(recordId, done));
  const open = (id: string) => () => run.useFullRecord('daily', id);
  const answer = (full: RunHistoryRecord) =>
    act(async () => {
      answers.get(full.id)!(full);
      await settle();
    });

  const opened = await using(open('1'));
  assert.deepEqual([opened.now()?.id, opened.now()?.logs], ['1', []]);
  await opened.show(open('2'));
  await answer(two);
  assert.deepEqual(opened.now(), two);
  await answer(one);
  assert.deepEqual(opened.now(), two);

  await opened.show(open('1'));
  assert.deepEqual([opened.now()?.id, opened.now()?.logs], ['1', []]);
  answers.clear();
  await opened.show(open(''));
  assert.equal(opened.now(), undefined);
  assert.equal(answers.size, 0, 'nothing is read while no record is open');
});

test('a record written before the run ended is read again when the run ends', async () => {
  const early = record('1', { logs: [log('开始')] });
  history = { daily: [early] };
  await run.loadRecords('daily');
  const opened = await using(() => run.useFullRecord('daily', '1'));
  assert.deepEqual(opened.now(), early);
  const final = record('1', { endedAt: iso(NOW + 90_000), logs: [log('开始'), log('结束')] });
  history = { daily: [final] };
  await act(async () => {
    await run.loadRecords('daily');
    await settle();
  });
  assert.deepEqual(opened.now(), final);
});

test('an open record whose log cannot be read still shows its steps', async () => {
  history = { daily: [record('1', { tasks: [{ name: '领取奖励', status: 'succeeded' }] })] };
  await run.loadRecords('daily');
  commands.get_run_record = () => {
    throw new Error('找不到文件');
  };
  const opened = await using(() => run.useFullRecord('daily', '1'));
  assert.equal(opened.now()?.tasks[0].name, '领取奖励');
});

test('the steps of a workflow are found by their id', async () => {
  const steps = [stepRun(), stepRun({ id: 'b', status: 'running' })];
  appStore.useAppStore.setState({
    instanceRun: { daily: { began: NOW, cleaning: false, aborting: null, steps } },
  });
  const runs = await using(() => run.useStepRuns('daily'));
  assert.deepEqual(runs.now(), { a: steps[0], b: steps[1] });
  const none = await using(() => run.useStepRuns('weekly'));
  assert.deepEqual(none.now(), {});
});

test('a workflow that could not start is recorded, a tool or a list is not', () => {
  appStore.useAppStore.setState({
    instances: [
      instance('tools', false, { tools: true }),
      instance('daily'),
      instance('lists', false, { lists: true }),
    ],
  });
  for (const id of ['tools', 'lists', 'daily']) {
    run.missRun(id, '未搜索到任何窗口');
    assert.deepEqual(run.useRun.getState().failed, { id, text: '未搜索到任何窗口' });
  }
  const missed = of('save_run_history') as { instanceId: string; record: RunHistoryRecord }[];
  assert.deepEqual(
    missed.map(({ instanceId, record }) => [instanceId, record.logs[0].message]),
    [['daily', '未搜索到任何窗口']],
  );
});

test('the reason for not starting is the last error, past the warnings after it', () => {
  const why = (...logs: [string, string][]) => {
    appStore.useAppStore.setState({
      instanceLogs: { daily: logs.map(([type, message]) => ({ type, message })) as never },
    });
    return run.whyFailed('daily');
  };
  assert.equal(
    why(['error', '旧的'], ['error', '未搜索到任何窗口'], ['warning', '已尝试 3 次']),
    '未检测到游戏，请先打开并登录',
  );
  assert.equal(why(['error', '任务已在运行']), '任务已在运行');
  assert.equal(why(['info', '开始'], ['warning', '仍在运行']), '仍在运行');
  // 上一次启动的错误在别的消息之前，不是这一次的原因
  assert.equal(why(['error', '旧的'], ['info', '开始']), '启动失败');
  assert.equal(why(), '启动失败');
});

test('a step that fails to skip or abort tells the player and changes nothing', async () => {
  const going = () => appStore.useAppStore.getState().instanceRun.daily;
  const steps = [stepRun({ id: 'x', status: 'running', began: NOW }), stepRun()];
  const before = { began: NOW, cleaning: false, aborting: null, steps };
  appStore.useAppStore.setState({ instanceRun: { daily: before } });
  commands.maa_skip_step = commands.maa_abort_step = () => {
    throw new Error('没有回应');
  };
  assert.equal(await run.skipStep('daily', 'a', true), false);
  assert.equal(await run.abortStep('daily', 'x'), false);
  assert.deepEqual(toasts, ['错误：操作失败，请重试', '错误：操作失败，请重试']);

  toasts = [];
  commands.maa_skip_step = commands.maa_abort_step = () => false;
  assert.equal(await run.skipStep('daily', 'a', true), false);
  assert.equal(await run.abortStep('daily', 'x'), false);
  assert.deepEqual(toasts, ['步骤已开始或已结束，无法更改', '步骤已结束或正在停止，无法中止']);
  assert.deepEqual(going(), before);

  // 等待回应时步骤已经结束，不能再显示「正在中止」
  commands.maa_abort_step = () => true;
  assert.equal(await run.abortStep('daily', 'a'), true);
  assert.equal(going().aborting, null);
  assert.equal(await run.abortStep('daily', 'x'), true);
  assert.equal(going().aborting, 'x');
});

test('skipping a step marks only that step, and does no harm when the run is already gone', async () => {
  const steps = [stepRun(), stepRun({ id: 'b' })];
  appStore.useAppStore.setState({
    instanceRun: { daily: { began: NOW, cleaning: false, aborting: null, steps } },
  });
  commands.maa_skip_step = () => true;
  const skipped = () =>
    appStore.useAppStore.getState().instanceRun.daily.steps.map(({ skip }) => skip);
  await run.skipStep('daily', 'b', true);
  assert.deepEqual(skipped(), [false, true]);
  await run.skipStep('daily', 'b', false);
  assert.deepEqual(skipped(), [false, false]);

  appStore.useAppStore.setState({ instanceRun: {} });
  assert.equal(await run.skipStep('daily', 'b', true), true);
  assert.deepEqual(toasts, []);
});

/** 只认识 agent/steps.py 会写的几种标签 */
class PageParser {
  parseFromString(text: string) {
    const element = (tag: string, attributes: string, content: string) => {
      const read = (name: string) =>
        new RegExp(`\\b${name}="([^"]*)"`).exec(attributes)?.[1] ?? null;
      const self = {
        tagName: tag.toUpperCase(),
        className: read('class') ?? '',
        getAttribute: read,
        get textContent() {
          return content
            .replace(/<[^>]*>/g, '')
            .replace(/&lt;/g, '<')
            .replace(/&gt;/g, '>')
            .replace(/&amp;/g, '&');
        },
        querySelector(wanted: string) {
          const found = new RegExp(`<${wanted}\\b([^>]*)>(?:([^<]*)</${wanted}>)?`).exec(content);
          if (!found) return null;
          const child = element(wanted, found[1], found[2] ?? '');
          return Object.assign(child, {
            remove: () => (content = content.replace(found[0], '')),
          });
        },
      };
      return self;
    };
    const body = {
      querySelectorAll: () =>
        [...text.matchAll(/<(p|figure)\b([^>]*)>(.*?)<\/\1>/gs)].map(([, tag, attributes, inner]) =>
          element(tag, attributes, inner),
        ),
    };
    return { body };
  }
}

const HEAD = '<!doctype html><meta charset="utf-8"><title>领取奖励</title><h1>领取奖励</h1>\n';
const written = (text: string, at = 1_767_323_045.5, kind = '') =>
  `<p class="${kind}"><time datetime="${at.toFixed(3)}">11:04:05</time>${text}</p>\n`;
const pictured = (file: string) => `<figure><img loading="lazy" src="${file}"></figure>\n`;

async function traced(text: string) {
  define('DOMParser', PageParser);
  files['traces/20260102-领取奖励/trace.html'] = HEAD + text;
  return traces.loadTrace('20260102-领取奖励');
}

test('a trace shows what the step did, when, and the picture taken then', async () => {
  const at = 1_767_323_045.5;
  assert.deepEqual(
    await traced(
      written('打开菜单', at) +
        pictured('0001.jpg') +
        written('点击「领取」&lt;1&gt;', at + 2) +
        written('任务未完成', at + 3, 'bad'),
    ),
    [
      {
        at: new Date(1_767_323_045_500),
        text: '打开菜单',
        bad: false,
        picture: 'traces/20260102-领取奖励/0001.jpg',
      },
      { at: new Date(1_767_323_047_500), text: '点击「领取」<1>', bad: false },
      { at: new Date(1_767_323_048_500), text: '任务未完成', bad: true },
    ],
  );
});

test('developer lines in a trace are shown only by their picture', async () => {
  const lines = await traced(
    written('score=0.81', undefined, 'log') +
      pictured('0001.jpg') +
      written('score=0.82', undefined, 'log'),
  );
  assert.deepEqual(
    lines?.map(({ text, picture }) => [text, picture]),
    [['', 'traces/20260102-领取奖励/0001.jpg']],
  );
});

test('a trace never makes the window read a file outside its own folder', async () => {
  const lines = await traced(
    pictured('0001.jpg') +
      written('打开菜单') +
      pictured('../../config/mxu.json') +
      pictured('https://elsewhere.invalid/1.jpg') +
      pictured('../0001.jpg') +
      '<figure>没有图片</figure>',
  );
  assert.deepEqual(
    lines?.map(({ text, picture }) => [text, picture]),
    [['打开菜单', undefined]],
  );
});

test('a line without a time has none, rather than 1970', async () => {
  const lines = await traced('<p class="">打开菜单</p><p class=""><time>11:04</time>关闭菜单</p>');
  assert.deepEqual(
    lines?.map(({ at, text }) => [at, text]),
    [
      [undefined, '打开菜单'],
      [undefined, '关闭菜单'],
    ],
  );
});

test('a missing or damaged trace leaves the rest of the record readable', async () => {
  assert.equal(await traces.loadTrace('已清理'), undefined);
  assert.deepEqual(await traces.loadIndex(), []);
  files['traces/index.json'] = '[{"folder": "20260102';
  assert.deepEqual(await traces.loadIndex(), []);
  const index = [{ folder: '20260102-领取奖励', task: 7, began: NOW / 1000 }];
  files['traces/index.json'] = JSON.stringify(index);
  assert.deepEqual(await traces.loadIndex(), index);
});

test('a step finds its own trace although task numbers start over with the window', () => {
  const began = NOW / 1000;
  const index = [
    { folder: '昨天', task: 7, began: began - 86_400 },
    { folder: '另一步', task: 8, began: began + 10 },
    { folder: '这一步', task: 7, began: began + 20 },
    { folder: '明天', task: 7, began: began + 86_400 },
  ];
  const task = (maaTaskId?: number): RunHistoryTask => ({
    name: '',
    status: 'succeeded',
    maaTaskId,
  });
  assert.equal(traces.folderOf(index, record('1'), task(7)), '这一步');
  assert.equal(traces.folderOf(index, record('1'), task(8)), '另一步');
  assert.equal(traces.folderOf(index, record('1'), task(9)), undefined);
  assert.equal(traces.folderOf(index, record('1'), task()), undefined);
  // 图片还没有保存完，或记录的时间差了一点
  for (const [at, found] of [
    [began - 1, true],
    [began + 61, true],
    [began - 10, false],
    [began + 80, false],
  ] as const)
    assert.equal(
      traces.folderOf([{ folder: '边上', task: 7, began: at }], record('1'), task(7)),
      found ? '边上' : undefined,
    );
});

test('with a trace, the log adds only the warnings and errors that the trace lacks', () => {
  const logs = [
    log('打开菜单', { type: 'focus', taskId: 7 }),
    log('<b>体力不足</b>\n\n详细内容', { type: 'warning', taskId: 7 }),
    log('任务失败', { type: 'error', taskId: 7 }),
    log('Traceback', { type: 'agent', taskId: 7 }),
    log('<img src="1.jpg">', { type: 'error', taskId: 7 }),
    log('别的步骤', { type: 'error', taskId: 8 }),
    log('正在连接'),
  ];
  const texts = (wanted: (id?: number) => boolean, has?: boolean) =>
    traces.logLines(record('1', { logs }), wanted, has).map(({ text, bad }) => [text, bad]);
  const step = (id?: number) => id === 7;
  const problems = [
    ['体力不足', false],
    ['任务失败', true],
    ['Traceback', false],
  ];
  assert.deepEqual(texts(step, true), problems);
  assert.deepEqual(texts(step, false), [['打开菜单', false], ...problems]);
  assert.deepEqual(
    texts((id) => id === undefined),
    [['正在连接', false]],
  );
  const [line] = traces.logLines(record('1', { logs }), step);
  assert.deepEqual(line.at, new Date(NOW));
});

test('lines of the trace and the log are put in the order they happened', () => {
  const line = (text: string, seconds: number) => ({ text, at: new Date(NOW + seconds * 1000) });
  const lines = [line('一', 0), line('四', 3), line('二', 1), line('三', 2)];
  assert.deepEqual(
    traces.inOrder(lines).map(({ text }) => text),
    ['一', '二', '三', '四'],
  );
  assert.equal(lines[1].text, '四', 'the lines kept by the page must not move');
});

test('a broken run is reported by the name of its workflow, and only by the window', async () => {
  const sent = () => of('send_notice');
  const values = { address: ' https://ntfy.sh/secret ' };
  appStore.useAppStore.setState({
    instances: [instance('daily'), { ...instance('weekly'), name: '周常' }],
    globalOptionValues: { Notice: { type: 'input', values } },
  } as never);
  await onWebPage(() => notice.noticeBroken('weekly', 'Agent 进程意外退出'));
  assert.deepEqual(sent(), []);
  await notice.noticeBroken('weekly', 'Agent 进程意外退出');
  const expected = {
    address: 'https://ntfy.sh/secret',
    title: 'MaaDNA：「周常」意外中断',
    message: 'Agent 进程意外退出',
  };
  assert.deepEqual(sent(), [expected]);

  appStore.useAppStore.setState({
    globalOptionValues: { Notice: { type: 'input', values: { address: '  ' } } },
  });
  await notice.noticeBroken('weekly', 'Agent 进程意外退出');
  assert.equal(sent().length, 1);
});

test('a notice that cannot be sent does not break what comes after it', async () => {
  appStore.useAppStore.setState({
    globalOptionValues: { Notice: { type: 'input', values: { address: 'https://ntfy.sh/a' } } },
  });
  commands.send_notice = () => {
    throw new Error('没有网络');
  };
  await notice.noticeMissed('日常', '未搜索到任何窗口');
  assert.equal(of('send_notice').length, 1);
});

test('going to another page closes the side panel and the opened record', () => {
  const currentPage = () => appStore.useAppStore.getState().currentPage;
  const { panel, record: opened } = { panel: 'panel', record: 'record' } as const;
  const both = () => [ui.useUi.getState()[panel], ui.useUi.getState()[opened]];
  const open = () => {
    ui.openRecord('daily', '1');
    ui.openPanel({ kind: 'start' });
  };
  open();
  assert.equal(currentPage(), 'history');
  assert.deepEqual(both(), [{ kind: 'start' }, { instanceId: 'daily', id: '1' }]);
  ui.openPage('schedule');
  assert.equal(currentPage(), 'schedule');
  assert.deepEqual(both(), [undefined, undefined]);

  open();
  appStore.useAppStore.setState({ instances: [instance('daily'), instance('weekly')] });
  ui.openWorkflow('weekly');
  assert.equal(currentPage(), 'main');
  assert.equal(appStore.useAppStore.getState().activeInstanceId, 'weekly');
  assert.deepEqual(both(), [undefined, undefined]);

  open();
  ui.openRecord('weekly', '2');
  assert.deepEqual(both(), [undefined, { instanceId: 'weekly', id: '2' }]);

  ui.openSettings('update');
  assert.equal(currentPage(), 'settings');
  assert.equal(appStore.useAppStore.getState().settingsTargetSection, 'update');
});

test('the sidebar list starts open and stays as the player left it, the panel does not', () => {
  assert.equal(ui.useUi.getState().listOpen, true);
  assert.equal(ui.useUi.getState().deviceOpen, true);
  ui.openPanel({ kind: 'start' });
  ui.useUi.setState({ listOpen: false });
  assert.deepEqual(JSON.parse(saved.get('maadna-ui')!).state, {
    listOpen: false,
    deviceOpen: true,
  });
});

test('a card follows the current run, and otherwise the record that is shown', () => {
  const past = (status: RunHistoryTask['status']): RunHistoryTask => ({ name: '', status });
  assert.equal(look.lookOf(undefined, undefined), undefined);
  assert.equal(look.lookOf(stepRun({ status: 'running' }), past('failed')), 'running');
  assert.equal(look.lookOf(stepRun(), undefined), 'waiting');
  // 已关闭的步骤也有结果，但卡片和没有运行时一样
  assert.equal(look.lookOf(stepRun({ status: 'skipped', off: true }), undefined), undefined);
  assert.equal(look.lookOf(stepRun({ status: 'skipped' }), undefined), 'passed');
  assert.equal(look.lookOf(undefined, past('succeeded')), 'done');
  assert.equal(look.lookOf(undefined, past('failed')), 'failed');
  // 停止时还没有开始的步骤不会再等待
  assert.equal(look.lookOf(undefined, past('pending')), 'passed');
});

test('only a step that had begun is said to have been stopped', () => {
  const said = (startedAt?: string, result = 'stopped') => {
    const task: RunHistoryTask = { name: '', status: 'cancelled', result, startedAt };
    return look.resultLabel('Letters', look.pastResult(task), 'passed');
  };
  assert.equal(said(iso(NOW)), '已停止');
  assert.equal(said(), '未运行');
  assert.equal(said(iso(NOW), 'no_mission'), '没有合适的委托');
  assert.equal(said(undefined, 'blocked'), '不满足运行条件');
});

test('a record without results still says how its steps ended', () => {
  assert.equal(look.resultLabel('Letters', undefined, 'failed'), '失败');
  assert.equal(look.resultLabel('Letters', '没有见过的结果', 'done'), '已完成');
});

test('progress is read from the outer count to the inner one', () => {
  const said = (...parts: [number, number | null, string][]) =>
    look.progressText({
      parts: parts.map(([done, total, unit]) => ({ done, total, unit })),
    } as StepRun['progress']);
  assert.equal(said([1, 5, '局'], [12, 20, '轮']), '已完成 1/5 局，本局 12/20 轮');
  // 不限局数时没有总数
  assert.equal(said([3, null, '局'], [0, 20, '轮']), '已完成 3 局，本局 0/20 轮');
  assert.equal(said(), '');
  assert.equal(look.progressText(null), '');
});
