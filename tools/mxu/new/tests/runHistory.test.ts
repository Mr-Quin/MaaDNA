import assert from 'node:assert/strict';
import { after, before, beforeEach, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { createServer, type ViteDevServer } from 'vite';
import type { BackendTaskRunState, StepRun } from '../src/stores/types';
import type { RunHistoryRecord } from '../src/services/runHistoryService';

const originalWindow = globalThis.window;
const originalStorage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
let server: ViteDevServer;
let appStore: typeof import('../src/stores/appStore');
let history: typeof import('../src/services/runHistoryService');
let logger: typeof import('../src/utils/useMaaCallbackLogger');
let saved: RunHistoryRecord[] = [];
let backend: unknown;

before(async () => {
  const items = new Map<string, string>();
  const value = {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => items.set(key, value),
    removeItem: (key: string) => items.delete(key),
  };
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value });
  const page = Object.assign(new EventTarget(), {
    location: new URL('http://fixture.invalid/'),
    localStorage: value,
    __TAURI__: {},
    __TAURI_INTERNALS__: {
      invoke: async (
        command: string,
        args: { record: RunHistoryRecord; instanceId: string; recordId: string },
      ) => {
        if (command === 'get_run_record') return [args.instanceId, args.recordId];
        if (command === 'save_run_history') saved.push(structuredClone(args.record));
        if (command === 'maa_get_all_states') return backend;
      },
    },
  });
  globalThis.window = Object.assign(page, { self: page, top: page }) as never;
  server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)),
    configFile: false,
    optimizeDeps: { noDiscovery: true, include: [] },
    resolve: { alias: { '@': fileURLToPath(new URL('../src', import.meta.url)) } },
    server: { middlewareMode: true, ws: false, watch: null },
    appType: 'custom',
  });
  appStore = (await server.ssrLoadModule('/src/stores/appStore.ts')) as typeof appStore;
  history = (await server.ssrLoadModule('/src/services/runHistoryService.ts')) as typeof history;
  logger = (await server.ssrLoadModule('/src/utils/useMaaCallbackLogger.ts')) as typeof logger;
  history.initRunHistoryRecorder(appStore.useAppStore, (step) => ({
    name: `名称 ${step.id}`,
    settings: 'same',
  }));
});

after(async () => {
  await server?.close();
  globalThis.window = originalWindow;
  if (originalStorage) Object.defineProperty(globalThis, 'localStorage', originalStorage);
  else Reflect.deleteProperty(globalThis, 'localStorage');
});

const store = () => appStore.useAppStore.getState();

const step = (id: string, more: Partial<StepRun> = {}): StepRun => ({
  id,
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

let began = 0;

beforeEach(() => {
  saved = [];
  appStore.useAppStore.setState({
    instanceRun: {},
    maaTaskIdMapping: {},
    instances: [
      {
        id: 'flow',
        name: '工作流',
        isRunning: false,
        selectedTasks: ['a', 'b', 'c'].map((id) => ({
          id,
          taskName: 'Farm',
          enabled: true,
          optionValues: {},
          expanded: false,
        })),
      },
    ],
  });
  store().updateInstance('flow', { isRunning: true });
  began = Date.now();
});

function receive(isRunning: boolean, steps: StepRun[], more: Partial<BackendTaskRunState> = {}) {
  const taskRunState: BackendTaskRunState = {
    statuses: {},
    mappings: {},
    pendingTaskIds: [],
    currentTaskIndex: 0,
    overallStatus: null,
    began,
    cleaning: false,
    aborting: null,
    steps,
    ...more,
  };
  store().restoreBackendStates({
    instances: {
      flow: { connected: true, resourceLoaded: true, taskerInited: true, isRunning, taskRunState },
    },
    starting: [],
    cachedAdbDevices: [],
    cachedWin32Windows: [],
    cachedWlrootsSockets: [],
    cachedGamescopeInstances: [],
  });
}

const over = (id: string, result: string, status: StepRun['status'] = 'succeeded') =>
  step(id, { status, result, began, ended: began + 5000 });

test('a record lists every step with its result and times', () => {
  receive(
    false,
    [
      over('a', 'no_mission'),
      step('b', { status: 'blocked', result: 'blocked', ended: began + 5000 }),
      step('c', { status: 'skipped', result: 'skipped', ended: began, off: true }),
    ],
    { mappings: { 7: 'a' } },
  );
  const [record] = saved;
  assert.equal(record.result, 'succeeded');
  assert.equal(record.tasks.length, 2);
  assert.deepEqual(record.tasks[0], {
    maaTaskId: 7,
    name: '名称 a',
    settings: 'same',
    status: 'succeeded',
    stepId: 'a',
    taskName: 'Farm',
    startedAt: new Date(began).toISOString(),
    endedAt: new Date(began + 5000).toISOString(),
    result: 'no_mission',
  });
  assert.equal(record.tasks[1].status, 'blocked');
  assert.equal(record.tasks[1].maaTaskId, undefined);
});

test('aborted and skipped steps do not make a run fail, a failed one does', () => {
  receive(false, [
    over('a', 'aborted', 'aborted'),
    step('b', { status: 'skipped', result: 'skipped' }),
  ]);
  assert.equal(saved[0].result, 'succeeded');
  store().updateInstance('flow', { isRunning: true });
  receive(false, [over('a', 'failed', 'failed'), over('b', 'done')], { began: Date.now() });
  assert.equal(saved[1].result, 'failed');
});

test('a stopped run is stopped, including the steps that never began', () => {
  history.markRunStopRequested('flow');
  receive(true, [step('a', { status: 'running', began }), step('b')], { mappings: { 7: 'a' } });
  store().updateInstance('flow', { isRunning: false });
  const [record] = saved;
  assert.equal(record.result, 'stopped');
  assert.deepEqual(
    record.tasks.map(({ status, result }) => [status, result]),
    [
      ['cancelled', 'stopped'],
      ['pending', 'stopped'],
    ],
  );
});

test('a stop by the agent is a stop too', () => {
  receive(false, [
    over('a', 'stopped', 'cancelled'),
    step('b', { status: 'cancelled', result: 'stopped' }),
  ]);
  assert.equal(saved[0].result, 'stopped');
});

test('the steps of the previous run are not recorded again', () => {
  receive(true, [over('a', 'done')], { began: began - 60_000 });
  store().updateInstance('flow', { isRunning: false });
  assert.equal(saved[0].result, 'failed');
  assert.deepEqual(saved[0].tasks, []);
});

test('a record written before the run ends does not count unfinished steps as failed', () => {
  receive(true, [over('a', 'done'), step('b', { status: 'running', began }), step('c')]);
  history.flushRunHistory('flow');
  assert.equal(saved[0].result, 'succeeded');
  assert.deepEqual(
    saved[0].tasks.map(({ status }) => status),
    ['succeeded', 'running', 'pending'],
  );
  receive(false, [over('a', 'done'), over('b', 'failed', 'failed'), over('c', 'done')]);
  assert.equal(saved[1].id, saved[0].id);
  assert.equal(saved[1].result, 'failed');
});

test('steps that share an entry are told apart by task id, and an abort by its result', async () => {
  const [a, b, c] = store().instances[0].selectedTasks;
  store().updateInstance('flow', {
    selectedTasks: [{ ...a, customName: '第一次' }, { ...b, customName: '第二次' }, c],
  });
  receive(true, [step('a', { status: 'running', began }), step('b')], { mappings: { 7: 'a' } });
  backend = {
    instances: {
      flow: {
        task_run_state: {
          mappings: { 7: 'a', 8: 'b' },
          steps: [over('a', 'aborted', 'aborted'), step('b', { status: 'running', began })],
        },
      },
    },
  };
  assert.deepEqual(await logger.loadStep('flow', 7, 'Farm'), { name: '第一次' });
  assert.deepEqual(await logger.loadStep('flow', 8, 'Farm'), { name: '第二次', result: null });
  assert.deepEqual(await logger.loadStep('flow', 7, 'Farm', true), {
    name: '第一次',
    result: 'aborted',
  });
  store().updateInstance('flow', { isRunning: false });
});

test('one full record is read from the window and over HTTP', async () => {
  assert.deepEqual(await history.loadRunRecord('flow', '1-a'), ['flow', '1-a']);

  const originalFetch = globalThis.fetch;
  const { __TAURI__: tauri } = globalThis.window as never as { __TAURI__: object };
  Reflect.deleteProperty(globalThis.window, '__TAURI__');
  globalThis.fetch = (async (url: string) => new Response(JSON.stringify(url))) as typeof fetch;
  try {
    assert.equal(await history.loadRunRecord('flow', '1/a'), '/api/history/flow/1%2Fa');
    globalThis.fetch = (async () => new Response('', { status: 404 })) as typeof fetch;
    await assert.rejects(history.loadRunRecord('flow', '1-a'));
  } finally {
    globalThis.fetch = originalFetch;
    Object.assign(globalThis.window, { __TAURI__: tauri });
  }
});
