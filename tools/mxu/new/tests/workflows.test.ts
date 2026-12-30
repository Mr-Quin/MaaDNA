import assert from 'node:assert/strict';
import { after, before, beforeEach, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { createServer, type ViteDevServer } from 'vite';
import type { RunHistoryRecord, RunHistoryTask } from '../src/services/runHistoryService';
import type { InstanceRun, StepRun } from '../src/stores/types';
import type { Instance, SelectedTask, StepNeed } from '../src/types/interface';

const originalWindow = globalThis.window;
const originalStorage = ['localStorage', 'sessionStorage'].map(
  (name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)] as const,
);
let server: ViteDevServer;
let appStore: typeof import('../src/stores/appStore');
let ui: typeof import('../src/maadna/ui');
let run: typeof import('../src/maadna/run');
let steps: typeof import('../src/maadna/steps');
let workflows: typeof import('../src/maadna/workflows');
let progress: typeof import('../src/maadna/progress');
let estimate: typeof import('../src/maadna/estimate');
let check: typeof import('../src/maadna/check');
let filter: typeof import('../src/utils/taskRunFilter');
let sharing: typeof import('../src/utils/tabExportImport');
let sonner: typeof import('sonner');

const task = (name: string, label: string, more: object = {}) => ({
  name,
  entry: name,
  label,
  ...more,
});

const PROJECT = {
  name: 'Fixture',
  controller: [],
  resource: [],
  group: [{ name: 'Lists', label: '清单' }],
  task: [
    task('Letters', '挑战委托密函', { option: ['Rounds'] }),
    task('Farm', '刷取魔之楔'),
    task('Claim', '领取奖励'),
    task('Owned', '更新持有数', { group: ['Lists'] }),
    task('Assist', '辅助操作'),
    task('LiftStop', '解除锁定'),
  ],
  option: {
    Rounds: {
      type: 'select',
      cases: [{ name: '五局' }, { name: '十局' }, { name: '不限局数' }],
      default_case: '五局',
    },
  },
  preset: [
    {
      name: 'Daily',
      label: '每日',
      task: [
        { name: 'Letters', option: { Rounds: '不限局数', Removed: '是' } },
        { name: 'Farm', enabled: false },
        { name: 'Claim', needs: [{ step: '0', on: ['done'] }] },
      ],
    },
    {
      name: 'Weekly',
      label: '每周',
      task: [
        { name: 'Farm' },
        { name: 'Letters' },
        { name: 'Letters' },
        { name: 'Claim', needs: [{ step: '1', on: ['done'] }] },
      ],
    },
  ],
};

before(async () => {
  const items = new Map<string, string>();
  const value = {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => items.set(key, value),
    removeItem: (key: string) => items.delete(key),
  };
  for (const [name] of originalStorage)
    Object.defineProperty(globalThis, name, { configurable: true, value });
  globalThis.window = Object.assign(new EventTarget(), {
    location: new URL('http://fixture.invalid/'),
    localStorage: value,
    sessionStorage: value,
  }) as never;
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
  ui = await load('/src/maadna/ui.ts');
  run = await load('/src/maadna/run.ts');
  steps = await load('/src/maadna/steps.ts');
  workflows = await load('/src/maadna/workflows.ts');
  progress = await load('/src/maadna/progress.ts');
  estimate = await load('/src/maadna/estimate.ts');
  check = await load('/src/maadna/check.ts');
  filter = await load('/src/utils/taskRunFilter.ts');
  sharing = await load('/src/utils/tabExportImport.ts');
  sonner = await import('sonner');
});

after(async () => {
  await server?.close();
  globalThis.window = originalWindow;
  for (const [name, original] of originalStorage)
    if (original) Object.defineProperty(globalThis, name, original);
    else Reflect.deleteProperty(globalThis, name);
});

const store = () => appStore.useAppStore.getState();
const setStore = (state: object) => appStore.useAppStore.setState(state as never);

const step = (
  id: string,
  taskName = 'Farm',
  needs?: StepNeed[],
  more: Partial<SelectedTask> = {},
): SelectedTask => ({
  id,
  taskName,
  enabled: true,
  optionValues: {},
  expanded: false,
  ...(needs && { needs }),
  ...more,
});

const workflow = (id: string, selectedTasks: SelectedTask[], more: Partial<Instance> = {}) => ({
  id,
  name: id,
  selectedTasks,
  isRunning: false,
  ...more,
});

const put = (...instances: Instance[]) => setStore({ instances });
const get = (id: string) => store().instances.find((one) => one.id === id)!;
const orderOf = (id: string) => get(id).selectedTasks.map((one) => one.id);
const presetOf = (name: string) => store().instances.find(({ origin }) => origin?.preset === name)!;
const ABC = () => [step('a'), step('b'), step('c')];

/** 正在运行、正在准备，以及其他设备刚让它开始 */
const BUSY = [
  () => store().updateInstance('flow', { isRunning: true }),
  () => setStore({ instanceStarting: { flow: 1 } }),
  () => setStore({ startingElsewhere: ['flow'] }),
];
function idle() {
  store().updateInstance('flow', { isRunning: false });
  setStore({ instanceStarting: {}, startingElsewhere: [] });
}

let seen = 0;
const toasts = () =>
  sonner.toast.getToasts().slice(seen) as { title: string; action?: { onClick: () => void } }[];
const said = () => toasts().map(({ title }) => title);
const undo = () =>
  toasts()
    .findLast(({ action }) => action)!
    .action!.onClick();

beforeEach(() => {
  setStore({
    projectInterface: PROJECT,
    instances: [],
    activeInstanceId: null,
    recentlyClosed: [],
    instanceRun: {},
    instanceStarting: {},
    startingElsewhere: [],
    autoStartInstanceId: undefined,
    autoRunOnLaunch: false,
    autoStartRemovedInstanceName: undefined,
    currentPage: 'main',
  });
  ui.useUi.setState({ panel: undefined, listOpen: false, naming: undefined, record: undefined });
  run.useRun.setState({ shown: {}, failed: undefined });
  seen = sonner.toast.getToasts().length;
});

test('a step moves to the gap it was dropped in, counted before it was picked up', () => {
  const moved = (id: string, gap: number) => {
    put(workflow('flow', ABC()));
    workflows.moveStep('flow', id, gap);
    return orderOf('flow').join('');
  };
  assert.equal(moved('a', 2), 'bac');
  assert.equal(moved('a', 3), 'bca');
  assert.equal(moved('c', 0), 'cab');
  assert.equal(moved('c', 1), 'acb');
  assert.equal(moved('b', 0), 'bac');
  assert.equal(moved('b', 3), 'acb');
});

test('dropping a step where it was, or outside the list, changes nothing and offers no undo', () => {
  put(workflow('flow', ABC()));
  const before = store().instances;
  for (const gap of [1, 2, -1, 4]) workflows.moveStep('flow', 'b', gap);
  for (const gap of [0, 1, -1]) workflows.moveStep('flow', 'a', gap);
  workflows.moveStep('flow', 'gone', 1);
  assert.equal(store().instances, before);
  assert.deepEqual(said(), []);
});

test('undoing a move puts the step back and keeps what was changed since', () => {
  put(workflow('flow', ABC()));
  workflows.moveStep('flow', 'a', 3);
  workflows.toggleStep('flow', 'b');
  undo();
  assert.deepEqual(orderOf('flow'), ['a', 'b', 'c']);
  assert.equal(get('flow').selectedTasks[1].enabled, false);

  workflows.moveStep('flow', 'c', 0);
  workflows.removeStep('flow', 'c');
  const [move] = toasts().slice(-2);
  move.action!.onClick();
  assert.deepEqual(orderOf('flow'), ['a', 'b']);
});

test('switching a step off leaves the others alone, and switching it again brings it back', () => {
  put(workflow('flow', ABC()));
  const enabled = () => get('flow').selectedTasks.map((one) => one.enabled);
  workflows.toggleStep('flow', 'b');
  assert.deepEqual(enabled(), [true, false, true]);
  workflows.toggleStep('flow', 'b');
  assert.deepEqual(enabled(), [true, true, true]);
});

test('removing a step closes its panel, and undo brings it back once', () => {
  put(workflow('flow', ABC()));
  ui.openPanel({ kind: 'step', id: 'b' });
  workflows.removeStep('flow', 'b');
  assert.deepEqual(orderOf('flow'), ['a', 'c']);
  assert.equal(ui.useUi.getState().panel, undefined);
  undo();
  undo();
  assert.deepEqual(orderOf('flow'), ['a', 'b', 'c']);
});

test('removing a step that is already gone removes nothing else', () => {
  put(workflow('flow', ABC()));
  workflows.removeStep('flow', 'gone');
  assert.deepEqual(orderOf('flow'), ['a', 'b', 'c']);
  assert.deepEqual(said(), []);
});

test('undoing a removal does not overwrite a condition that was set since', () => {
  const on = (id: string): StepNeed[] => [{ step: id, on: ['done'] }];
  put(workflow('flow', [step('a'), step('b'), step('c', 'Farm', on('a'))]));
  workflows.removeStep('flow', 'a');
  workflows.setNeeds('flow', 'c', on('b'));
  undo();
  assert.deepEqual(orderOf('flow'), ['a', 'b', 'c']);
  assert.deepEqual(get('flow').selectedTasks[2].needs, on('b'));
});

test('undo waits until the workflow is idle, however it was started', () => {
  for (const start of BUSY) {
    put(workflow('flow', ABC()));
    workflows.removeStep('flow', 'b');
    start();
    undo();
    assert.deepEqual(orderOf('flow'), ['a', 'c']);
    assert.equal(said().at(-1), '运行中不能修改步骤');
    idle();
    undo();
    assert.deepEqual(orderOf('flow'), ['a', 'b', 'c']);
  }
});

test('undo after the workflow itself was deleted does nothing', () => {
  put(workflow('flow', ABC()), workflow('other', []));
  workflows.removeStep('flow', 'b');
  store().removeInstance('flow');
  undo();
  assert.deepEqual(
    store().instances.map(({ id }) => id),
    ['other'],
  );
});

test('steps are added at the chosen place, and the next one goes after them', () => {
  put(workflow('flow', ABC()));
  workflows.addSteps('flow', 1, ['Letters', 'Claim']);
  assert.deepEqual(
    get('flow').selectedTasks.map(({ taskName }) => taskName),
    ['Farm', 'Letters', 'Claim', 'Farm', 'Farm'],
  );
  assert.deepEqual(ui.useUi.getState().panel, { kind: 'add', at: 3 });
});

test('a preset copied into an empty workflow keeps its settings, and the next step goes last', () => {
  put(workflow('flow', []));
  workflows.copyPresetSteps('flow', 'Daily');
  const [letters, farm, claim] = get('flow').selectedTasks;
  assert.deepEqual(letters.optionValues, { Rounds: { type: 'select', caseName: '不限局数' } });
  assert.deepEqual(
    [letters, farm, claim].map(({ enabled }) => enabled),
    [true, false, true],
  );
  assert.deepEqual(claim.needs, [{ step: letters.id, on: ['done'] }]);
  assert.deepEqual(ui.useUi.getState().panel, { kind: 'add', at: 3 });
});

test('a copied step comes right after the original and is opened for editing', () => {
  const rounds = { Rounds: { type: 'select' as const, caseName: '不限局数' } };
  const letters = step('b', 'Letters', undefined, { optionValues: rounds });
  put(workflow('flow', [step('a'), letters, step('c')]));
  workflows.copyStep('flow', 'b');
  const copy = get('flow').selectedTasks[2];
  assert.deepEqual(orderOf('flow'), ['a', 'b', copy.id, 'c']);
  assert.deepEqual(copy, { ...letters, id: copy.id });
  assert.notEqual(copy.id, 'b');
  assert.deepEqual(ui.useUi.getState().panel, { kind: 'step', id: copy.id });
});

test('editing the steps hides the result of the last run of that workflow only', () => {
  put(workflow('flow', ABC()), workflow('other', ABC()));
  run.useRun.setState({
    shown: { flow: 'r1', other: 'r2' },
    failed: { id: 'flow', text: '未找到游戏窗口' },
  });
  workflows.toggleStep('flow', 'a');
  const { shown, failed } = run.useRun.getState();
  assert.deepEqual([shown.flow, shown.other, failed], [undefined, 'r2', undefined]);
});

test('a program added before the run is started unless it is already open', () => {
  put(workflow('flow', []));
  workflows.addProgram('flow');
  const [{ enabled, skipIfRunning, useCmd }] = get('flow').preActions!;
  assert.deepEqual([enabled, skipIfRunning, useCmd], [true, true, false]);
});

test('a new workflow gets a free name and is opened for naming and adding steps', () => {
  store().setCurrentPage('settings');
  for (let i = 0; i < 3; i++) workflows.createWorkflow();
  assert.deepEqual(
    store().instances.map(({ name }) => name),
    ['未命名工作流', '未命名工作流 2', '未命名工作流 3'],
  );
  const { id } = store().instances[2];
  assert.equal(store().activeInstanceId, id);
  assert.equal(store().currentPage, 'main');
  const { panel, naming, listOpen } = ui.useUi.getState();
  assert.deepEqual([panel, naming, listOpen], [{ kind: 'add', at: 0 }, id, true]);
});

test('a copied preset is a workflow of the player, without the schedule', () => {
  workflows.preparePresets();
  const daily = presetOf('Daily');
  const action = { id: 'p', enabled: true, program: 'a.exe', args: '', waitForExit: false };
  const schedule = { id: 's', enabled: true };
  store().updateInstance(daily.id, {
    preActions: [{ ...action, skipIfRunning: true, useCmd: false }],
    schedulePolicies: [schedule] as never,
  });
  workflows.copyWorkflow(get(daily.id));
  const copy = store().instances.at(-1)!;
  assert.equal(copy.name, '每日 2');
  assert.equal(copy.origin, undefined);
  assert.equal(copy.schedulePolicies, undefined);
  assert.deepEqual(copy.preActions, get(daily.id).preActions);
  assert.equal(store().activeInstanceId, copy.id);
  const { naming, listOpen } = ui.useUi.getState();
  assert.deepEqual([naming, listOpen], [copy.id, true]);
});

test('deleting a workflow opens another one, never the hidden tools', () => {
  put(
    workflow('工具', [], { origin: { tools: true } }),
    workflow('更新清单', [], { origin: { lists: true } }),
    workflow('flow', ABC()),
    workflow('other', []),
  );
  workflows.removeWorkflow(get('flow'));
  assert.equal(store().activeInstanceId, 'other');
});

test('undoing the deletion of a workflow restores its place, its steps and the start at launch', () => {
  put(workflow('first', []), workflow('flow', ABC()), workflow('last', []));
  setStore({ autoStartInstanceId: 'flow', autoRunOnLaunch: true });
  const before = store().instances;
  workflows.removeWorkflow(get('flow'));
  assert.equal(store().autoStartInstanceId, undefined);
  undo();
  assert.deepEqual(store().instances, before);
  assert.deepEqual(store().recentlyClosed, []);
  assert.equal(store().activeInstanceId, 'flow');
  assert.equal(store().autoStartInstanceId, 'flow');
  assert.equal(store().autoRunOnLaunch, true);
  assert.equal(store().autoStartRemovedInstanceName, undefined);
});

test('undoing a deletion does not change which other workflow starts at launch', () => {
  put(workflow('flow', []), workflow('other', []));
  setStore({ autoStartInstanceId: 'other', autoRunOnLaunch: true });
  workflows.removeWorkflow(get('flow'));
  undo();
  assert.equal(store().autoStartInstanceId, 'other');
});

test('a deleted workflow can be reopened from the menu, and undo then adds no second one', () => {
  put(workflow('flow', ABC()), workflow('other', []), workflow('third', []));
  workflows.removeWorkflow(get('flow'));
  workflows.removeWorkflow(get('other'));
  store().setCurrentPage('settings');
  workflows.reopenWorkflow('flow');
  const names = () => store().instances.map(({ name }) => name);
  assert.deepEqual(names(), ['third', 'flow']);
  assert.equal(store().activeInstanceId, store().instances[1].id);
  assert.equal(store().currentPage, 'main');
  toasts()[0].action!.onClick();
  assert.deepEqual(names(), ['third', 'flow']);

  // 已经在其他设备上恢复了
  store().setActiveInstance('third');
  workflows.reopenWorkflow('flow');
  assert.deepEqual(names(), ['third', 'flow']);
  assert.equal(store().activeInstanceId, 'third');
});

test('the first launch lists every preset and opens the first of them', () => {
  workflows.preparePresets();
  const shown = store().instances.filter(workflows.isWorkflow);
  assert.deepEqual(shown.map(workflows.labelOf), ['每日', '每周']);
  assert.equal(store().activeInstanceId, shown[0].id);
});

test('the open workflow stays open at launch, but the hidden update of the lists does not', () => {
  put(workflow('first', []), workflow('flow', ABC()));
  store().setActiveInstance('flow');
  workflows.preparePresets();
  assert.equal(store().activeInstanceId, 'flow');
  store().setActiveInstance(workflows.findNamed('更新清单')!.id);
  workflows.preparePresets();
  assert.equal(store().activeInstanceId, 'first');
});

test('launching again adds and changes nothing', () => {
  workflows.preparePresets();
  const before = store().instances;
  workflows.preparePresets();
  assert.equal(store().instances, before);
});

test('a preset takes the plain name once no own workflow uses it', () => {
  put(workflow('flow', ABC(), { name: '每日' }));
  workflows.preparePresets();
  assert.equal(presetOf('Daily').name, '每日（预设）');
  // 列表中已经有「预设」标签
  assert.equal(workflows.labelOf(presetOf('Daily')), '每日');
  assert.equal(workflows.findNamed('每日')?.id, 'flow');
  store().updateInstance('flow', { name: '自己的' });
  workflows.preparePresets();
  assert.equal(presetOf('Daily').name, '每日');
  assert.equal(workflows.labelOf(get('flow')), '自己的');
});

test('a preset that the program no longer has becomes an own workflow', () => {
  workflows.preparePresets();
  const { id, selectedTasks } = presetOf('Weekly');
  setStore({ projectInterface: { ...PROJECT, preset: [PROJECT.preset[0]] } });
  workflows.preparePresets();
  assert.equal(get(id).origin, undefined);
  assert.equal(get(id).name, '每周');
  assert.deepEqual(get(id).selectedTasks, selectedTasks);
  assert.ok(presetOf('Daily'));
});

test('a new version changes a preset and the lists only while they are not running', () => {
  workflows.preparePresets();
  const daily = presetOf('Daily').id;
  const lists = workflows.findNamed('更新清单')!.id;
  const names = (id: string) => get(id).selectedTasks.map(({ taskName }) => taskName);
  setStore({
    projectInterface: {
      ...PROJECT,
      task: PROJECT.task.map((one) => (one.name === 'Claim' ? { ...one, group: ['Lists'] } : one)),
      preset: [{ name: 'Daily', label: '每天', task: [{ name: 'Claim' }] }],
    },
    instanceStarting: { [daily]: 1, [lists]: 1 },
  });
  workflows.preparePresets();
  assert.deepEqual(names(daily), ['Letters', 'Farm', 'Claim']);
  assert.equal(get(daily).name, '每日');
  assert.deepEqual(names(lists), ['Owned']);
  setStore({ instanceStarting: {} });
  workflows.preparePresets();
  assert.deepEqual(names(daily), ['Claim']);
  assert.equal(get(daily).name, '每天');
  assert.deepEqual(names(lists), ['Claim', 'Owned']);
});

test('a task that the new version dropped leaves the preset without counting as a change', () => {
  workflows.preparePresets();
  const { id } = presetOf('Daily');
  const [first, , last] = PROJECT.preset[0].task;
  setStore({
    projectInterface: {
      ...PROJECT,
      task: PROJECT.task.filter(({ name }) => name !== 'Farm'),
      preset: [{ ...PROJECT.preset[0], task: [first, last] }],
    },
  });
  assert.equal(workflows.isChanged(get(id)), false);
  workflows.preparePresets();
  assert.deepEqual(
    get(id).selectedTasks.map(({ taskName }) => taskName),
    ['Letters', 'Claim'],
  );
});

test('deleting a step that the new version drops too is no change any more', () => {
  workflows.preparePresets();
  const { id, selectedTasks } = presetOf('Daily');
  workflows.removeStep(id, selectedTasks[0].id);
  assert.equal(workflows.isChanged(get(id)), true);
  setStore({
    projectInterface: { ...PROJECT, task: PROJECT.task.filter(({ name }) => name !== 'Letters') },
  });
  assert.equal(workflows.isChanged(get(id)), false);
});

test('a preset counts as changed exactly when it would run or look different', () => {
  workflows.preparePresets();
  const { id, selectedTasks: shipped } = presetOf('Daily');
  const changed = (at: number, more: Partial<SelectedTask>) => {
    const selectedTasks = shipped.map((one, i) => (i === at ? { ...one, ...more } : one));
    store().updateInstance(id, { selectedTasks });
    return workflows.isChanged(get(id));
  };
  const rounds = (caseName: string) => ({ Rounds: { type: 'select' as const, caseName } });
  assert.equal(changed(0, {}), false);
  assert.equal(changed(0, { optionValues: rounds('不限局数') }), false);
  assert.equal(changed(0, { optionValues: rounds('五局') }), true);
  assert.equal(changed(0, { optionValues: rounds('十局') }), true);
  // 旧版本留下的选项没有作用
  const old = { Old: { type: 'switch' as const, value: true } };
  assert.equal(changed(0, { optionValues: { ...rounds('不限局数'), ...old } }), false);
  assert.equal(changed(1, { enabled: true }), true);
  assert.equal(changed(1, { customName: '刷楔子' }), true);
  assert.equal(changed(1, { expanded: true }), false);
  assert.equal(changed(2, { needs: [{ step: shipped[0].id, on: ['failed'] }] }), true);
  assert.equal(changed(2, { needs: [{ step: shipped[1].id, on: ['done'] }] }), true);
  workflows.editSteps(id, () => [...shipped].reverse());
  assert.equal(workflows.isChanged(get(id)), true);
  assert.equal(workflows.isChanged(workflow('own', ABC())), false);
});

test('a condition moved to a namesake counts as a change to the preset', () => {
  workflows.preparePresets();
  const { id, selectedTasks } = presetOf('Weekly');
  const needs = (...list: StepNeed[]) => {
    workflows.setNeeds(id, selectedTasks[3].id, list);
    return workflows.isChanged(get(id));
  };
  assert.equal(needs({ step: selectedTasks[2].id, on: ['done'] }), true);
  assert.equal(needs({ step: selectedTasks[1].id, on: ['done'] }), false);
});

test('restoring a preset brings its steps back, and undo returns to the changed ones', () => {
  workflows.preparePresets();
  const { id } = presetOf('Daily');
  workflows.editSteps(id, (list) => list.slice(1));
  const own = get(id).selectedTasks;
  ui.openPanel({ kind: 'step', id: own[0].id });
  run.useRun.setState({ shown: { [id]: 'r1' } });

  workflows.restorePreset(get(id));
  assert.deepEqual(
    get(id).selectedTasks.map(({ taskName }) => taskName),
    ['Letters', 'Farm', 'Claim'],
  );
  assert.equal(workflows.isChanged(get(id)), false);
  assert.equal(ui.useUi.getState().panel, undefined);
  assert.equal(run.useRun.getState().shown[id], undefined);

  store().updateInstance(id, { isRunning: true });
  undo();
  assert.equal(workflows.isChanged(get(id)), false);
  store().updateInstance(id, { isRunning: false });
  undo();
  assert.deepEqual(get(id).selectedTasks, own);
  assert.equal(workflows.isChanged(get(id)), true);
});

test('restoring does nothing to a workflow that is not a preset', () => {
  put(workflow('flow', ABC()));
  workflows.restorePreset(get('flow'));
  assert.deepEqual(orderOf('flow'), ['a', 'b', 'c']);
  assert.deepEqual(said(), []);
});

test('each tool has one step in a hidden workflow and starts only on its own', () => {
  put(workflow('flow', []));
  const assist = workflows.toolStep('Assist');
  const lift = workflows.toolStep('LiftStop');
  assert.deepEqual(workflows.toolStep('Assist'), assist);
  assert.equal(lift.id, assist.id);
  assert.equal(store().instances.length, 2);
  const tools = get(assist.id);
  assert.deepEqual(
    tools.selectedTasks.map(({ id, taskName }) => [id, taskName]),
    [
      [assist.step.id, 'Assist'],
      [lift.step.id, 'LiftStop'],
    ],
  );
  assert.equal(workflows.isWorkflow(tools), false);
  assert.equal(workflows.findNamed(tools.name), undefined);
  assert.deepEqual(filter.filterTasksForRun(tools.selectedTasks), []);
  assert.deepEqual(filter.filterTasksForRun(tools.selectedTasks, { singleTaskId: lift.step.id }), [
    lift.step,
  ]);
});

/** 选择这个文件导入。没有内容时是取消了选择 */
async function choose(text?: string) {
  const files = text === undefined ? [] : [new Blob([text])];
  const input = { files, click: () => input.onchange(), onchange: () => {} };
  globalThis.document = { createElement: () => input } as never;
  try {
    await workflows.importWorkflow();
  } finally {
    Reflect.deleteProperty(globalThis, 'document');
  }
}

test('an imported workflow is opened under a free name and keeps the state of its steps', async () => {
  const shared = workflow('flow', [
    step('a', 'Letters'),
    step('b', 'Farm', [{ step: 'a', on: ['done'] }], { enabled: false, customName: '刷楔子' }),
    step('c', 'FromTheFuture'),
  ]);
  put(shared);
  store().setCurrentPage('settings');
  await choose(await sharing.buildTabConfigExportText(shared, 'Fixture'));
  const got = store().instances[1];
  assert.equal(got.name, 'flow 2');
  assert.equal(store().activeInstanceId, got.id);
  assert.equal(store().currentPage, 'main');
  assert.equal(ui.useUi.getState().listOpen, true);
  const [first, second] = got.selectedTasks;
  assert.equal(got.selectedTasks.length, 2);
  assert.deepEqual([first.enabled, second.enabled, second.customName], [true, false, '刷楔子']);
  assert.deepEqual(second.needs, [{ step: first.id, on: ['done'] }]);
  assert.deepEqual(said(), ['有 1 个步骤无法识别，没有导入']);
});

test('closing the file dialog imports nothing and reports no error', async () => {
  await choose();
  assert.deepEqual([store().instances, said()], [[], []]);
});

test('a file that cannot be imported says why and adds nothing', async () => {
  const flow = workflow('flow', ABC());
  const good = await sharing.buildTabConfigExportText(flow, 'Fixture');
  const other = await sharing.buildTabConfigExportText(flow, 'Other');
  const reasons: [string, string][] = [
    ['买菜清单', '文件中没有工作流'],
    [good.replace(/[^/]+$/, '%%'), '文件中没有工作流'],
    [good.replace('/v1/flow/', '/v1/%E4%/'), '文件中没有工作流'],
    [other, '这是其他程序的配置'],
    [good.replace('/v1/', '/v2/'), '文件由更新的版本导出，请先更新 MaaDNA'],
  ];
  for (const [text] of reasons) await choose(text);
  assert.deepEqual(
    said(),
    reasons.map(([, reason]) => `无法导入工作流：${reason}`),
  );
  assert.deepEqual(store().instances, []);
});

const MINUTE = 60_000;
const NOW = Date.parse('2026-01-01T12:00:00Z');
const iso = (ms: number) => new Date(ms).toISOString();

const record = (
  tasks: Partial<RunHistoryTask>[],
  more: Partial<RunHistoryRecord> = {},
): RunHistoryRecord => ({
  id: 'r',
  startedAt: iso(NOW),
  endedAt: iso(NOW),
  result: 'succeeded',
  logs: [],
  tasks: tasks.map((one) => ({ name: '', status: 'succeeded', ...one })),
  ...more,
});

/** 步骤 a 用了这么多分钟的一次运行 */
const past = (minutes: number, more: Partial<RunHistoryTask> = {}) =>
  record([
    {
      stepId: 'a',
      taskName: 'Farm',
      settings: steps.settingsOf(step('a')),
      startedAt: iso(NOW),
      endedAt: iso(NOW + minutes * MINUTE),
      ...more,
    },
  ]);

const going = (id: string, more: Partial<StepRun> = {}): StepRun => ({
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

const left = (
  selectedTasks: SelectedTask[],
  list: StepRun[],
  records: RunHistoryRecord[] = [past(10)],
) => {
  const run: InstanceRun = { began: NOW, cleaning: false, aborting: null, steps: list };
  const ms = estimate.runRemaining({ selectedTasks }, run, records, NOW);
  return ms === undefined ? undefined : ms / MINUTE;
};
const over = (id: string, result: string, status: StepRun['status'] = 'succeeded') =>
  going(id, { status, result, began: NOW - MINUTE, ended: NOW });

test('the usual time follows the latest runs, not those from before an update', () => {
  const minutes = (...list: number[]) =>
    estimate.usual(
      list.map((one) => past(one)),
      step('a'),
    )! / MINUTE;
  assert.equal(minutes(30, 10, 20), 20);
  assert.equal(minutes(...Array(10).fill(10), ...Array(30).fill(60)), 10);
});

test('a record without its times does not spoil the usual time', () => {
  const cut = [past(1, { endedAt: undefined }), past(1, { startedAt: undefined })];
  assert.equal(estimate.usual([...cut, past(10)], step('a')), 10 * MINUTE);
});

test('a run that failed or was aborted says nothing about the usual time', () => {
  for (const result of ['failed', 'aborted'] as const)
    assert.equal(estimate.usual([past(2, { status: result, result })], step('a')), undefined);
});

test('a step that only lists its plan takes as long as the same plan in another step', () => {
  const plan = past(2, { stepId: 'b', result: 'plan' });
  assert.equal(estimate.usual([past(40, { settings: 'different' }), plan], step('a')), 2 * MINUTE);
});

test('a job that only ever found nothing to do is as quick as those runs', () => {
  const records = [past(1, { result: 'nothing' }), past(30, { stepId: 'b' })];
  records[1].tasks[0].settings = 'different';
  assert.equal(estimate.usual(records, step('a')), MINUTE);
});

test('a step that has never run takes as long as a full run of the same job', () => {
  const others = [
    past(1, { stepId: 'b', result: 'nothing' }),
    past(30, { stepId: 'b', result: 'done' }),
  ];
  assert.equal(estimate.usual(others, step('a')), 30 * MINUTE);
});

test('the time of another job says nothing, even when its settings look the same', () => {
  const records = [past(50, { stepId: 'b', taskName: 'Claim' }), past(10)];
  assert.equal(estimate.usual(records, step('a')), 10 * MINUTE);
  const plan = past(2, { stepId: 'b', taskName: 'Claim', result: 'plan' });
  assert.equal(estimate.usual([plan, past(30, { settings: 'different' })], step('a')), 30 * MINUTE);
});

test('waiting takes the time that was set, and a clock wait has no usual time', () => {
  const wait = (taskName: string, values: Record<string, string>) =>
    step('a', taskName, undefined, { optionValues: { Wait: { type: 'input', values } } });
  const records = [past(10, { taskName: '__MXU_SLEEP__' }), past(10)];
  assert.equal(estimate.usual(records, wait('__MXU_SLEEP__', { sleep_time: '90' })), 90_000);
  assert.equal(
    estimate.usual(records, wait('__MXU_WAITUNTIL__', { target_time: '08:00' })),
    undefined,
  );
});

test('a step that will be skipped or is over takes no more time, whatever its progress says', () => {
  const parts = [{ done: 1, total: 4, unit: '轮' }];
  const running = { status: 'running', began: NOW - MINUTE, progress: { parts, until: null } };
  const ms = (more: Partial<StepRun>) =>
    estimate.remaining(going('a', { ...running, ...more } as Partial<StepRun>), 5 * MINUTE, NOW);
  // 按进度还要 3 分钟，按以前的用时还要 4 分钟
  assert.equal(ms({}), 3.75 * MINUTE);
  assert.deepEqual([ms({ skip: true }), ms({ off: true }), ms({ ended: NOW })], [0, 0, 0]);
});

test('a clock of the gaming computer that is ahead does not lengthen a step', () => {
  const ahead = going('a', { status: 'running', began: NOW + 5 * MINUTE });
  assert.equal(estimate.remaining(ahead, 10 * MINUTE, NOW), 10 * MINUTE);
});

test('a wait inside a step counts only until it is over', () => {
  const waiting = (until: number) => {
    const run = { status: 'running', began: NOW - 4 * MINUTE, progress: { parts: [], until } };
    return estimate.remaining(going('a', run as Partial<StepRun>), 10 * MINUTE, NOW);
  };
  assert.equal(waiting(NOW + 20 * MINUTE), 20 * MINUTE);
  assert.equal(waiting(NOW + MINUTE), 6 * MINUTE);
  assert.equal(waiting(NOW - MINUTE), 6 * MINUTE);
});

test('the remaining time counts a step whose condition was met by what the job reported', () => {
  const tasks = [step('a', 'Letters'), step('b', 'Farm', [{ step: 'a', on: ['no_mission'] }])];
  assert.equal(left(tasks, [over('a', 'no_mission'), going('b')]), 10);
  assert.equal(left(tasks, [over('a', 'done'), going('b')]), 0);
});

test('the remaining time follows conditions on steps that are off or skipped', () => {
  const after = (...on: string[]) => [step('a'), step('b', 'Farm', [{ step: 'a', on }])];
  for (const passed of [{ off: true }, { skip: true }]) {
    assert.equal(left(after('skipped'), [going('a', passed), going('b')]), 10);
    assert.equal(left(after('done'), [going('a', passed), going('b')]), 0);
  }
});

test('a step after one that will not run is left out of the remaining time too', () => {
  const tasks = [
    step('a', 'Letters'),
    step('b', 'Farm', [{ step: 'a', on: ['failed'] }]),
    step('c', 'Farm', [{ step: 'b', on: ['done'] }]),
    step('d', 'Farm', [{ step: 'b', on: ['blocked'] }]),
  ];
  assert.equal(left(tasks, [over('a', 'done'), going('b'), going('c'), going('d')]), 10);
});

test('a condition without results, or on a step outside this run, does not keep a step out', () => {
  assert.equal(
    left([step('a'), step('b', 'Farm', [{ step: 'a' }])], [over('a', 'failed'), going('b')]),
    10,
  );
  const alone = [step('a'), step('b', 'Farm', [{ step: 'a', on: ['failed'] }])];
  assert.equal(left(alone, [going('b')]), 10);
});

test('steps that are over, switched off or not in this run add no time', () => {
  // 没有用时记录的步骤，只要还算在内，总时间就不知道
  const tasks = [step('a'), step('x', 'Claim'), step('y', 'Claim'), step('z', 'Claim')];
  const list = [going('a'), over('x', 'failed', 'failed'), going('y', { off: true })];
  assert.equal(left(tasks, list), 10);
});

test('a step without a limit hides the remaining time only until it is over', () => {
  const endless = step('a', 'Letters', undefined, {
    optionValues: { Rounds: { type: 'select', caseName: '不限局数' } },
  });
  const running = going('a', { status: 'running', began: NOW });
  assert.equal(left([endless, step('b')], [running, going('b')]), undefined);
  assert.equal(left([endless, step('b')], [over('a', 'done'), going('b')]), 10);
});

test('a wait until a time starts after the steps before it', () => {
  const until = (target_time: string) =>
    step('w', '__MXU_WAITUNTIL__', undefined, {
      optionValues: { Until: { type: 'input', values: { target_time } } },
    });
  const { backendUtcOffset } = store();
  setStore({ backendUtcOffset: 0 });
  try {
    // 现在是 12:00，前一步还要 10 分钟
    const total = (time: string) => left([step('a'), until(time)], [going('a'), going('w')]);
    assert.equal(total('12:30'), 30);
    assert.equal(total('12:05'), 24 * 60 + 5);
    // 已经等到了，不是再等一天
    const began = going('w', { status: 'running', began: NOW - 60 * MINUTE });
    assert.equal(left([until('12:00')], [began]), 0);
    assert.equal(left([until('12:20')], [began]), 20);
    // 运行游戏的电脑上已经是第二天的 01:00
    setStore({ backendUtcOffset: 13 * 60 });
    assert.equal(left([until('08:00')], [going('w')]), 7 * 60);
  } finally {
    setStore({ backendUtcOffset });
  }
});

test('only a step that ran to its end has a last run', () => {
  const state = (status: RunHistoryTask['status']) =>
    progress.stateOf(step('a'), record([{ stepId: 'b' }, { stepId: 'a', status }]));
  assert.equal(state('succeeded'), 'done');
  assert.equal(state('failed'), 'failed');
  for (const status of ['aborted', 'skipped', 'blocked', 'pending', 'cancelled'] as const)
    assert.equal(state(status), undefined);
  assert.equal(progress.stateOf(step('a'), undefined), undefined);
  assert.equal(progress.stateOf(step('a'), record([{ stepId: 'b' }])), undefined);
});

test('the history tells a stop, a failure and a run that never began apart', () => {
  const said = (result: RunHistoryRecord['result'], ...statuses: RunHistoryTask['status'][]) =>
    progress.resultText(
      record(
        statuses.map((status) => ({ status })),
        { result },
      ),
    );
  assert.deepEqual(said('failed'), { text: '没有开始运行', tone: 'bad' });
  assert.deepEqual(said('failed', 'succeeded', 'pending', 'pending'), {
    text: '运行中断，2 个步骤未完成',
    tone: 'bad',
  });
  assert.deepEqual(said('failed', 'failed', 'succeeded', 'failed'), {
    text: '2 个步骤失败',
    tone: 'bad',
  });
  assert.deepEqual(said('stopped', 'failed', 'cancelled'), { text: '已停止', tone: '' });
  assert.deepEqual(said('succeeded', 'succeeded', 'blocked'), {
    text: '已完成，1 个步骤不满足运行条件',
    tone: 'ok',
  });
});

test('the reason of a failed step comes from its own log, newest first', () => {
  const log = (type: string, message: string, taskId = 7) => ({ type, message, taskId });
  const reason = (...logs: object[]) =>
    progress.reasonOf(
      record([{ stepId: 'a', maaTaskId: 7, status: 'failed' }], { logs: logs as never }),
      'a',
    );
  const error = log('error', '任务失败: 刷取魔之楔');
  assert.deepEqual(
    reason(log('warning', '找不到入口'), log('focus', '<b>背包已满</b>\n请清理'), error),
    {
      text: '背包已满',
      pictured: false,
    },
  );
  assert.equal(reason(log('focus', '别的步骤', 8), log('info', '开始'), error).text, error.message);
  assert.equal(reason().text, '');
});

test('the first check shows its own latest result, not that of another tool', () => {
  const tools = workflow('tools', [step('a', 'Assist'), step('c', 'Check')]);
  const ran = (id: string, stepId: string, status: RunHistoryTask['status'], logs: object[] = []) =>
    record([{ stepId, status, maaTaskId: 7 }], { id, logs: logs as never });
  const why = [{ type: 'focus', message: '游戏窗口的宽高比不是 16:9', taskId: 7 }];
  const now = (...records: RunHistoryRecord[]) =>
    check.checkOf(tools, undefined, undefined, check.latestCheck(tools, records));

  assert.deepEqual(now(), { done: false });
  assert.deepEqual(now(ran('2', 'a', 'failed'), ran('1', 'c', 'succeeded')), { done: true });
  assert.deepEqual(now(ran('2', 'c', 'failed', why), ran('1', 'c', 'succeeded')), {
    problem: '游戏窗口的宽高比不是 16:9',
  });
  assert.deepEqual(now(ran('2', 'c', 'failed')), { problem: '检查未通过，请重试' });
  assert.deepEqual(now(ran('2', 'c', 'cancelled'), ran('1', 'c', 'succeeded')), { done: false });
  assert.deepEqual(check.checkOf(undefined, undefined, undefined, undefined), {});
});

test('a check that is running or could not start says so instead of the last result', () => {
  const tools = workflow('tools', [step('a', 'Assist'), step('c', 'Check')]);
  const passed = record([{ stepId: 'c' }]);
  const run = (id: string): InstanceRun => ({
    began: NOW,
    cleaning: false,
    aborting: null,
    steps: [going(id, { status: 'running' })],
  });
  const busy = { ...tools, isRunning: true };
  assert.deepEqual(check.checkOf(busy, run('c'), undefined, passed), { running: true });
  assert.deepEqual(check.checkOf(busy, run('a'), undefined, passed), { running: false });
  assert.deepEqual(check.checkOf(busy, undefined, undefined, passed), { running: true });
  const failed = (id: string) =>
    check.checkOf(tools, undefined, { id, text: '未找到窗口' }, passed);
  assert.deepEqual(failed('tools'), { problem: '未能开始检查：未找到窗口' });
  assert.deepEqual(failed('flow'), { done: true });
});
