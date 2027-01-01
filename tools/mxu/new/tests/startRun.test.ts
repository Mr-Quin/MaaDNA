import assert from 'node:assert/strict';
import { after, before, beforeEach, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { createServer, type ViteDevServer } from 'vite';
import type { RunHistoryRecord } from '../src/services/runHistoryService';
import type { RunRequest } from '../src/services/runRequestService';

const ADDRESS = 'https://ntfy.sh/secret';
const LOCKED = '检测到反作弊提示，任务已锁定。解除锁定后才能运行。';
const NOT_FOUND = '没有找到该工作流，可能已重命名或删除。';
const NO_WINDOW = '未检测到游戏，请先打开并登录';

let server: ViteDevServer;
let appStore: typeof import('../src/stores/appStore');
let run: typeof import('../src/maadna/run');
let updater: typeof import('../src/maadna/update');
let schedule: typeof import('../src/services/scheduleService');
let unmount: () => void;

let locked = false;
let submitted: Submitted | undefined;
let requests: Partial<RunRequest>[] = [];
let missed: RunHistoryRecord[] = [];
let notices: unknown[] = [];
type Submitted = { tasks: Record<string, unknown>[]; cleanup?: { entry: string } };
const callbacks = new Map<number, (event: unknown) => void>();
const listeners: [string, (event: unknown) => void][] = [];
const listened = (event: string) => listeners.some(([name]) => name === event);
const emit = (event: string, payload = {}) =>
  listeners.forEach(([name, listener]) => name === event && listener({ payload }));

const commands: Record<string, (args: never) => unknown> = {
  local_file_exists: ({ filename }: { filename: string }) =>
    locked && filename === 'config/anticheat_stop',
  take_run_requests: () => requests.splice(0),
  save_run_history: ({ record }: { record: RunHistoryRecord }) => void missed.push(record),
  send_notice: (notice) => void notices.push(notice),
  maa_find_win32_windows: () => [],
  maa_get_instance_state: () => ({ connected: true, resource_loaded: true }),
  maa_start_tasks: (run: Submitted) => {
    submitted = run;
    throw new Error('Agent 进程未能启动（exit code: 1）');
  },
  is_workstation_locked: () => false,
  get_data_dir: () => '.',
  get_config_snapshot: () => ({
    config: { version: '1.0', instances: [], settings: {} },
    revision: '1',
  }),
  is_elevated: () => true,
  'plugin:event|listen': ({ event, handler }: { event: string; handler: number }) => {
    listeners.push([event, callbacks.get(handler)!]);
    return handler;
  },
};

before(async () => {
  const items = new Map<string, string>();
  const storage = {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => items.set(key, value),
    removeItem: (key: string) => items.delete(key),
  };
  // Toolbar 用 headless 渲染时没有内容，所以不需要真的 DOM
  const page = Object.assign(new EventTarget(), { nodeType: 9, activeElement: null });
  const container = Object.assign(new EventTarget(), {
    nodeType: 1,
    tagName: 'DIV',
    namespaceURI: 'http://www.w3.org/1999/xhtml',
    ownerDocument: page,
  });
  const window = Object.assign(new EventTarget(), {
    location: new URL('http://fixture.invalid/'),
    document: page,
    localStorage: storage,
    sessionStorage: storage,
    HTMLIFrameElement: class {},
    __TAURI__: {},
    __TAURI_EVENT_PLUGIN_INTERNALS__: { unregisterListener() {} },
    __TAURI_INTERNALS__: {
      invoke: async (command: string, args: never) => commands[command]?.(args) ?? null,
      transformCallback: (callback: (event: unknown) => void) => {
        callbacks.set(callbacks.size + 1, callback);
        return callbacks.size;
      },
    },
  });
  for (const [name, value] of Object.entries({
    window: Object.assign(window, { self: window, top: window }),
    localStorage: storage,
    sessionStorage: storage,
  }))
    Object.defineProperty(globalThis, name, { configurable: true, value });

  server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)),
    configFile: false,
    optimizeDeps: { noDiscovery: true, include: [] },
    resolve: { alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) } },
    server: { middlewareMode: true, ws: false, watch: null },
    appType: 'custom',
  });
  const load = async <T>(path: string) => (await server.ssrLoadModule(path)) as T;
  await load('/src/i18n/index.ts');
  const config = await load<typeof import('../src/services/configService')>(
    '/src/services/configService.ts',
  );
  await config.loadConfig('.', 'MaaDNA');
  appStore = await load('/src/stores/appStore.ts');
  run = await load('/src/maadna/run.ts');
  updater = await load('/src/maadna/update.ts');
  schedule = await load('/src/services/scheduleService.ts');
  const { Toolbar } = await load<typeof import('../src/components/Toolbar')>(
    '/src/components/Toolbar.tsx',
  );
  const { useMaaCallbackLogger } = await load<typeof import('../src/utils/useMaaCallbackLogger')>(
    '/src/utils/useMaaCallbackLogger.ts',
  );
  appStore.useAppStore.setState({
    backendOS: 'windows',
    projectInterface: {
      interface_version: 2,
      name: 'MaaDNA',
      controller: [
        {
          name: 'Win32',
          type: 'Win32',
          win32: { class_regex: '^UnrealWindow$', window_regex: '二重螺旋' },
        },
      ],
      option: {
        UnlockMode: { type: 'select', cases: [{ name: '只列出计划' }, { name: '直接解锁' }] },
      },
      resource: [{ name: 'Official', path: ['./resource/base'] }],
      task: ['Farm', 'Theatre', 'Unlock', 'Claim'].map((name) => ({
        name,
        entry: `${name}Main`,
        ...(name === 'Unlock' && { option: ['UnlockMode'] }),
      })),
    },
    activeInstanceId: 'daily',
    configPersistenceReady: true,
    globalOptionValues: { Notice: { type: 'input', values: { address: ADDRESS } } },
  } as never);

  // sonner 载入时如果有 document，会往里面添加样式
  Object.defineProperty(globalThis, 'document', { configurable: true, value: page });
  const { createElement } = await import('react');
  const { createRoot } = await import('react-dom/client');
  const root = createRoot(container as never);
  const Window = () => {
    useMaaCallbackLogger();
    return createElement(Toolbar, { headless: true, showAddPanel: false, onToggleAddPanel() {} });
  };
  root.render(createElement(Window));
  unmount = () => root.unmount();
  await until(() => listened('run-request') && listened('maa-callback'));
});

after(async () => {
  unmount?.();
  await server?.close();
});

async function until(done: () => boolean) {
  for (const end = Date.now() + 5000; !done(); await new Promise((r) => setTimeout(r, 5)))
    assert.ok(Date.now() < end, 'timed out');
}

const daily = () => appStore.useAppStore.getState().instances[0];

beforeEach(() => {
  locked = false;
  missed = [];
  notices = [];
  submitted = undefined;
  appStore.useAppStore.setState({
    isAutoStartMode: false,
    instanceLogs: {},
    instanceConnectionStatus: {},
    instances: [
      {
        id: 'daily',
        name: '日常',
        isRunning: false,
        selectedTasks: [
          { id: 'farm', taskName: 'Farm', enabled: true, optionValues: {}, expanded: false },
        ],
      },
    ],
  });
});

async function runOnSchedule() {
  const now = Date.now();
  const times = [now, now + 60_000].map((at) => new Date(at).toTimeString().slice(0, 5));
  const policy = { id: 'p', name: '每天', enabled: true, weekdays: [0, 1, 2, 3, 4, 5, 6], times };
  appStore.useAppStore.setState({ instances: [{ ...daily(), schedulePolicies: [policy] }] });
  localStorage.removeItem('mxu_schedule_triggeredSlots');
  await schedule.scheduleService.check();
}

const autostart = () =>
  new Promise((onSettled) =>
    document.dispatchEvent(
      new CustomEvent('mxu-start-tasks', { detail: { source: 'autostart', onSettled } }),
    ),
  );

const notice = (reason: string, title = 'MaaDNA：「日常」未能运行') => ({
  address: ADDRESS,
  title,
  message: reason,
});
const reasons = () => missed.map(({ logs }) => logs[0].message);

test('the anti-cheat lock refuses a scheduled run and tells the player', async () => {
  locked = true;
  await runOnSchedule();
  assert.ok(!submitted);
  assert.deepEqual(reasons(), [LOCKED]);
  assert.deepEqual(notices, [notice(LOCKED)]);
});

test('a scheduled run without a game window leaves a record and tells the player', async () => {
  await runOnSchedule();
  assert.ok(!submitted);
  assert.deepEqual(reasons(), [NO_WINDOW]);
  assert.deepEqual(notices, [notice(NO_WINDOW)]);
});

test('nothing starts while a new version is being installed', async () => {
  updater.useUpdate.setState({ stage: 'installing' });
  await runOnSchedule();
  updater.useUpdate.setState({ stage: undefined });
  assert.ok(!submitted);
  assert.deepEqual(reasons(), ['正在安装更新，未运行「日常」。']);
  // 发送通知的程序会占用正在替换的文件
  assert.deepEqual(notices, []);
});

async function connect() {
  appStore.useAppStore.getState().setInstanceConnectionStatus('daily', 'Connected');
  await until(() => appStore.useAppStore.getState().instanceConnectionStatus.daily === 'Connected');
  await new Promise((resolve) => setTimeout(resolve));
}

test('a scheduled run whose agent does not connect tells the player', async () => {
  await connect();
  await runOnSchedule();
  assert.ok(submitted);
  assert.deepEqual(notices, [notice('Agent 进程未能启动（exit code: 1）')]);
});

test('the runner learns which steps can be aborted and which leave the player in a mission', async () => {
  const start = async (...names: string[]) => {
    const selectedTasks = names.map((taskName) => ({
      id: taskName,
      taskName,
      enabled: true,
      optionValues:
        taskName === 'Unlock'
          ? { UnlockMode: { type: 'select' as const, caseName: '直接解锁' } }
          : {},
      expanded: false,
    }));
    appStore.useAppStore.setState({ instances: [{ ...daily(), selectedTasks }] });
    submitted = undefined;
    await run.engine.start(daily());
    return submitted as Submitted | undefined;
  };
  await connect();
  const sent = await start('Theatre', 'Farm', 'Unlock');
  assert.deepEqual(
    sent?.tasks.map(({ entry, abortable, leaves, strands }) => [entry, abortable, leaves, strands]),
    [
      ['TheatreMain', true, true, true],
      ['FarmMain', true, true, false],
      ['UnlockMain', false, false, false],
    ],
  );
  assert.equal(sent?.cleanup?.entry, 'AbortCleanup');
  assert.equal((await start('Claim'))?.cleanup, null);
});

test('a scheduled run that comes while the workflow still runs tells the player', async () => {
  appStore.useAppStore.setState({ instances: [{ ...daily(), isRunning: true }] });
  await runOnSchedule();
  assert.equal(notices.length, 1);
  assert.match(reasons()[0], /「日常」仍在运行，未再次运行。$/);
  assert.deepEqual(notices, [notice(reasons()[0])]);
});

test('only --autostart tells the player, not a start they are watching', async () => {
  await run.engine.start(daily());
  await autostart();
  assert.deepEqual(reasons(), [NO_WINDOW, NO_WINDOW]);
  assert.deepEqual(notices, []);

  appStore.useAppStore.setState({ isAutoStartMode: true });
  await autostart();
  assert.deepEqual(notices, [notice(NO_WINDOW)]);
});

test('--autostart while MaaDNA is open tells the player, a start from the web page does not', async () => {
  for (const [request, expected] of [
    [{ instanceId: 'daily', instanceName: '' }, []],
    [{ instanceId: '', instanceName: '日常' }, [notice(NO_WINDOW)]],
  ] as const) {
    missed = [];
    requests = [{ id: 1, stop: false, ...request }];
    emit('run-request');
    await until(() => missed.length > 0);
    await new Promise((resolve) => setTimeout(resolve));
    assert.deepEqual(notices, expected);
  }
});

test('--autostart while MaaDNA is open says why nothing was started', async () => {
  const ask = async (instanceName: string) => {
    notices = [];
    requests = [{ id: 1, stop: false, instanceId: '', instanceName }];
    emit('run-request');
    await until(() => notices.length > 0);
  };
  await ask('周常');
  assert.deepEqual(notices, [notice(NOT_FOUND, 'MaaDNA：「周常」未能运行')]);
  assert.deepEqual(reasons(), []);

  appStore.useAppStore.setState({ instances: [{ ...daily(), isRunning: true }] });
  await ask('日常');
  assert.deepEqual(notices, [notice('任务已在运行，未再次启动。')]);
  assert.deepEqual(reasons(), ['任务已在运行，未再次启动。']);
});

test('nothing is sent without an address', async () => {
  const { globalOptionValues } = appStore.useAppStore.getState();
  appStore.useAppStore.setState({ globalOptionValues: {} });
  await runOnSchedule();
  appStore.useAppStore.setState({ globalOptionValues });
  assert.deepEqual(reasons(), [NO_WINDOW]);
  assert.deepEqual(notices, []);
});

test('an agent that exits during a run is reported', async () => {
  emit('maa-callback', {
    instance_id: 'daily',
    message: 'MXU.Agent.Exited',
    details: JSON.stringify({ agent_index: 0, exit_status: 'exit code: 0xc0000005' }),
  });
  await until(() => notices.length > 0);
  const [{ title, message }] = notices as { title: string; message: string }[];
  assert.equal(title, 'MaaDNA：「日常」意外中断');
  assert.match(message, /^Agent 进程意外退出（exit code: 0xc0000005）/);
});

test('what a built-in step warns about is written in the log', async () => {
  emit('maa-callback', {
    instance_id: 'daily',
    message: 'MXU.Step.Warning',
    details: JSON.stringify({ task_id: 7, text: '程序未能启动：找不到文件' }),
  });
  const logs = () => appStore.useAppStore.getState().instanceLogs.daily ?? [];
  await until(() => logs().length > 0);
  const [{ type, message, taskId }] = logs();
  assert.deepEqual(
    { type, message, taskId },
    { type: 'warning', message: '程序未能启动：找不到文件', taskId: 7 },
  );
});
