import assert from 'node:assert/strict';
import { after, afterEach, before, beforeEach, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { createServer, type ViteDevServer } from 'vite';
import type { InstanceRun, StepRun } from '../src/stores/types';
import type { SelectedTask, StepNeed } from '../src/types/interface';
import type { RunHistoryRecord, RunHistoryTask } from '../src/services/runHistoryService';

const originalWindow = globalThis.window;
const originalFetch = globalThis.fetch;
const originalStorage = ['localStorage', 'sessionStorage'].map(
  (name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)] as const,
);
let server: ViteDevServer;
let appStore: typeof import('../src/stores/appStore');
let steps: typeof import('../src/maadna/steps');
let workflows: typeof import('../src/maadna/workflows');
let progress: typeof import('../src/maadna/progress');
let block: typeof import('../src/maadna/block');
let estimate: typeof import('../src/maadna/estimate');
let run: typeof import('../src/maadna/run');
let filter: typeof import('../src/utils/taskRunFilter');
let sharing: typeof import('../src/utils/tabExportImport');
let sonner: typeof import('sonner');
let maa: typeof import('../src/services/maaService');

const select = (...names: string[]) => ({
  type: 'select',
  cases: names.map((name) => ({ name })),
  default_case: names[0],
});

const PROJECT = {
  name: 'Fixture',
  controller: [],
  resource: [],
  task: [
    { name: 'Letters', entry: 'Letters', label: '挑战委托密函', option: ['Rounds'] },
    { name: 'Farm', entry: 'Farm', label: '刷取魔之楔' },
    { name: 'LetterBuy', entry: 'LetterBuy', label: '购买密函', option: ['LetterBuyMode'] },
  ],
  option: {
    Rounds: select('五局', '不限局数'),
    LetterBuyMode: select('只列出计划', '直接购买'),
  },
  preset: [
    {
      name: 'Daily',
      label: '每日',
      task: [
        { name: 'Gone' },
        { name: 'Letters' },
        { name: 'Farm', needs: [{ step: '1', on: ['no_mission'] }, { step: '0' }] },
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
  steps = await load('/src/maadna/steps.ts');
  workflows = await load('/src/maadna/workflows.ts');
  progress = await load('/src/maadna/progress.ts');
  block = await load('/src/maadna/block.ts');
  estimate = await load('/src/maadna/estimate.ts');
  run = await load('/src/maadna/run.ts');
  filter = await load('/src/utils/taskRunFilter.ts');
  sharing = await load('/src/utils/tabExportImport.ts');
  maa = await load('/src/services/maaService.ts');
  sonner = await import('sonner');
});

after(async () => {
  await server?.close();
  globalThis.window = originalWindow;
  for (const [name, original] of originalStorage)
    if (original) Object.defineProperty(globalThis, name, original);
    else Reflect.deleteProperty(globalThis, name);
});

afterEach(() => {
  globalThis.fetch = originalFetch;
});

const store = () => appStore.useAppStore.getState();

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

const put = (...selectedTasks: SelectedTask[]) =>
  appStore.useAppStore.setState({
    instances: [{ id: 'flow', name: '工作流', selectedTasks, isRunning: false }],
  });
const flow = () => store().instances[0];

beforeEach(() => {
  appStore.useAppStore.setState({
    projectInterface: PROJECT,
    instances: [],
    recentlyClosed: [],
    instanceRun: {},
  } as never);
});

/** 提示中的「撤销」 */
function undoOf(change: () => void) {
  change();
  const { action } = sonner.toast.getToasts().at(-1) as { action: { onClick: () => void } };
  return action.onClick;
}

const CONDITION: StepNeed[] = [{ step: 'a', on: ['no_mission', 'no_letters'] }];
const PAIR = () => [step('a', 'Letters'), step('b', 'Farm', CONDITION)];

/** 条件要指向新的第一步，不能还是旧的 ID */
function assertFollows([first, second]: SelectedTask[]) {
  assert.notEqual(first.id, 'a');
  assert.deepEqual(second.needs, [{ ...CONDITION[0], step: first.id }]);
}

test('conditions survive saving and loading, and dangling ones are dropped', () => {
  put(...PAIR(), step('c', 'Farm', [{ step: 'gone' }]));
  const saved = structuredClone(appStore.captureConfigForDraft());
  assert.ok(saved);
  assert.deepEqual(saved.instances[0].tasks[1].needs, CONDITION);
  appStore.useAppStore.setState({ instances: [] });
  store().importConfig({ ...saved, settings: {} } as never);
  assert.deepEqual(
    flow().selectedTasks.map(({ needs }) => needs),
    [undefined, CONDITION, undefined],
  );
});

test('conditions follow the steps whenever their ids change', () => {
  put(...PAIR());
  workflows.copyWorkflow(flow());
  assertFollows(store().instances[1].selectedTasks);
  store().duplicateInstance('flow');
  assertFollows(store().instances[2].selectedTasks);

  store().removeInstance('flow');
  const reopened = store().reopenRecentlyClosed('flow');
  assertFollows(store().instances.find(({ id }) => id === reopened)!.selectedTasks);
});

test('an exported workflow carries its conditions', async () => {
  put(...PAIR());
  const text = await sharing.buildTabConfigExportText(flow(), 'Fixture');
  const { payload } = await sharing.importTabConfigFromText('Fixture', text);
  assert.deepEqual(payload.selectedTasks[1].needs, CONDITION);
});

test('preset conditions name tasks by index, counting the ones that no longer exist', () => {
  put();
  workflows.copyPresetSteps('flow', 'Daily');
  const [letters, farm] = flow().selectedTasks;
  assert.deepEqual(farm.needs, [{ step: letters.id, on: ['no_mission'] }]);
});

test('a changed condition counts as a change to the preset', () => {
  workflows.preparePresets();
  const daily = () => store().instances.find(({ origin }) => origin?.preset === 'Daily')!;
  assert.equal(workflows.isChanged(daily()), false);
  store().updateInstance(daily().id, {
    selectedTasks: daily().selectedTasks.map((task) => ({ ...task, needs: undefined })),
  });
  assert.equal(workflows.isChanged(daily()), true);
});

test('presets follow the program, except the ones that were changed', () => {
  const made = (preset: string) =>
    store().instances.find(({ origin }) => origin?.preset === preset)!;
  put(step('a', 'Letters'));
  store().updateInstance('flow', { name: '每日' });
  const own = structuredClone(flow());
  workflows.preparePresets();
  assert.deepEqual(flow(), own);
  assert.equal(made('Daily').name, '每日（预设）');
  assert.equal(workflows.findNamed('更新清单')?.origin?.lists, true);
  assert.equal(workflows.findNamed('更新全部清单'), undefined);

  const { id } = made('Daily');
  const updated = {
    ...PROJECT,
    group: [{ name: 'Lists', label: '清单' }],
    task: PROJECT.task.map((task) => (task.name === 'Farm' ? { ...task, group: ['Lists'] } : task)),
    preset: [{ ...PROJECT.preset[0], task: [{ name: 'LetterBuy' }] }],
  };
  appStore.useAppStore.setState({ projectInterface: updated } as never);
  workflows.preparePresets();
  const names = () => made('Daily').selectedTasks.map(({ taskName }) => taskName);
  assert.equal(made('Daily').id, id);
  assert.deepEqual(names(), ['LetterBuy']);
  const lists = workflows.findNamed('更新清单')!;
  assert.deepEqual(
    lists.selectedTasks.map(({ taskName }) => taskName),
    ['Farm'],
  );
  workflows.editSteps(id, (list) => list.map((task) => ({ ...task, enabled: false })));
  appStore.useAppStore.setState({ projectInterface: PROJECT } as never);
  workflows.preparePresets();
  assert.deepEqual(names(), ['LetterBuy']);
});

test('removing a step removes the conditions on it, copying keeps them', () => {
  put(...PAIR());
  workflows.copyStep('flow', 'b');
  assert.deepEqual(flow().selectedTasks[2].needs, CONDITION);
  workflows.removeStep('flow', 'a');
  assert.deepEqual(
    flow().selectedTasks.map(({ needs }) => needs),
    [undefined, undefined],
  );
});

test('undoing a removal restores conditions even after another step was edited', () => {
  const both = [CONDITION[0], { step: 'x', on: ['done'] }];
  put(step('a', 'Letters'), step('x'), step('b', 'Farm', both), step('c'));
  const undo = undoOf(() => workflows.removeStep('flow', 'a'));
  workflows.setNeeds('flow', 'c', [{ step: 'x', on: ['failed'] }]);
  undo();
  assert.deepEqual(
    flow().selectedTasks.map(({ needs }) => needs),
    [undefined, undefined, both, [{ step: 'x', on: ['failed'] }]],
  );
});

test('a full run includes disabled steps, which never wait', () => {
  const tasks = [
    step('a'),
    step('b', 'Farm', [{ step: 'c' }], { enabled: false }),
    step('c'),
    step('d', 'Farm', [{ step: 'a', on: ['done'] }, { step: 'gone' }]),
  ];
  const planned = filter.planTasksForRun(tasks);
  assert.deepEqual(
    planned.map(({ off }) => off),
    [false, true, false, false],
  );
  assert.deepEqual(filter.waitsOf(planned), [
    { after: null },
    { after: null },
    { after: 'b' },
    { needs: [{ step: 'a', on: ['done'] }], after: null },
  ]);
});

test('starting from a step keeps only the conditions inside the run', () => {
  const tasks = [
    step('a'),
    step('b', 'Farm', [{ step: 'a', on: ['failed'] }], { enabled: false }),
    step('c', 'Farm', undefined, { enabled: false }),
  ];
  const planned = filter.planTasksForRun(tasks, { startFromTaskId: 'b' });
  assert.deepEqual(
    planned.map(({ task, off }) => [task.id, off]),
    [
      ['b', false],
      ['c', true],
    ],
  );
  assert.deepEqual(filter.waitsOf(planned)[0], { after: null });
  assert.deepEqual(
    filter.filterTasksForRun(tasks, { singleTaskId: 'c' }).map(({ id }) => id),
    ['c'],
  );
});

test('steps that wait for each other are reported before the run', () => {
  assert.equal(steps.problem(PAIR()), undefined);
  assert.match(steps.problem([step('a', 'Farm', [{ step: 'a' }])])!, /不能是它自己/);
  // 第二步没有条件，按列表顺序等第一步
  const loop = [step('a', 'Letters', [{ step: 'b' }]), step('b')];
  assert.equal(steps.problem(loop), '「挑战委托密函」、「刷取魔之楔」互相等待，无法运行');
  assert.equal(steps.problem([loop[0], { ...loop[1], enabled: false }]), undefined);
  put(...loop);
  assert.match(block.unready(flow())!.text, /互相等待/);
});

test('conditions are described with the names of steps and results', () => {
  const [a, b] = PAIR();
  assert.equal(
    steps.needsText({ ...b, needs: [{ step: 'a', on: ['no_mission'] }] }, [a, b]),
    '仅当「挑战委托密函」的结果为「没有合适的委托」时运行',
  );
  assert.equal(
    steps.needsText({ ...b, needs: [{ step: 'a' }] }, [a, b]),
    '在「挑战委托密函」结束后运行',
  );
  assert.equal(steps.needsText(a, [a, b]), '');
  assert.match(steps.needsText(b, [a, step('x', 'Letters'), b]), /（第 1 个步骤）/);
});

const mode = (caseName: string) =>
  step('a', 'LetterBuy', undefined, {
    optionValues: { LetterBuyMode: { type: 'select', caseName } },
  });

test('conditions can be edited, and an empty list follows the list order again', () => {
  put(...PAIR());
  const needs = () => flow().selectedTasks[1].needs;
  workflows.setNeeds('flow', 'b', [{ step: 'a', on: [] }, { step: 'gone' }]);
  assert.deepEqual(needs(), [{ step: 'a' }]);
  workflows.setNeeds('flow', 'b', CONDITION);
  assert.deepEqual(needs(), CONDITION);
  workflows.setNeeds('flow', 'b', []);
  assert.equal(needs(), undefined);
});

test('only results the step can give are offered, and chosen ones stay', () => {
  const offered = (of: SelectedTask, chosen?: string[]) =>
    steps.choicesOf(of, chosen).map(([result]) => result);
  const own = ['no_mission', 'no_letters'];
  assert.deepEqual(offered(step('a', 'Letters')), ['done', ...own, 'failed', 'skipped', 'aborted']);
  assert.deepEqual(offered(step('a', '__MXU_LAUNCH__')), ['done', 'failed', 'skipped']);
  assert.ok(offered(step('a', 'Farm', CONDITION)).includes('blocked'));
  assert.ok(offered(mode('只列出计划')).includes('plan'));
  assert.ok(!offered(mode('直接购买')).includes('plan'));
  assert.deepEqual(offered(step('a', '__MXU_LAUNCH__'), ['stopped', 'old']).slice(-2), [
    'stopped',
    'old',
  ]);
});

test('a step that cannot run because of its condition is reported, and so are those after it', () => {
  const off = step('a', 'Letters', undefined, { enabled: false });
  const b = (on?: string[]) => step('b', 'Farm', [{ step: 'a', on }]);
  const c = (...on: string[]) => step('c', 'LetterBuy', [{ step: 'b', on }]);
  const said = (...list: SelectedTask[]) => steps.shutNeed(list.at(-1)!, list);
  assert.equal(said(off, b(['done'])), '「挑战委托密函」已关闭，此步骤不会运行');
  assert.equal(said(off, b(['done', 'skipped'])), '');
  assert.equal(said(off, b()), '');
  assert.equal(said(off, b(['done']), c('done')), '「刷取魔之楔」不会运行，此步骤也不会运行');
  assert.equal(said(off, b(['done']), c('blocked')), '');
  assert.equal(said(step('x', 'Farm', undefined, { enabled: false }), ...PAIR()), '');
  assert.equal(said(step('b', 'Farm', [{ step: 'c', on: ['done'] }]), c('done')), '');
});

test('namesakes are told apart by the numbers on their cards', () => {
  const list = [
    step('x', 'Farm', undefined, { enabled: false }),
    step('a', 'Letters'),
    step('b', 'Letters'),
    step('c', 'Letters', undefined, { enabled: false }),
  ];
  assert.deepEqual(
    list.map((one) => steps.calledIn(list, one)),
    [
      '刷取魔之楔',
      '挑战委托密函（第 1 个步骤）',
      '挑战委托密函（第 2 个步骤）',
      '挑战委托密函（已关闭）',
    ],
  );
});

test('steps that spend cannot be aborted', () => {
  assert.equal(steps.canAbort(mode('直接购买')), false);
  assert.equal(steps.canAbort(mode('只列出计划')), true);
  assert.equal(steps.canAbort(step('a', '__MXU_SLEEP__')), true);
  assert.equal(steps.canAbort(step('a', '__MXU_LAUNCH__')), false);
  assert.notEqual(steps.settingsOf(mode('直接购买')), steps.settingsOf(mode('只列出计划')));
  assert.equal(steps.settingsOf(mode('只列出计划')), steps.settingsOf(step('b', 'LetterBuy')));
});

const MINUTE = 60_000;
const NOW = Date.parse('2026-01-01T12:00:00Z');
const iso = (ms: number) => new Date(ms).toISOString();

const past = (minutes: number, more: Partial<RunHistoryTask> = {}): RunHistoryRecord => ({
  id: String(minutes),
  startedAt: iso(NOW),
  endedAt: iso(NOW),
  result: 'succeeded',
  logs: [],
  tasks: [
    {
      name: '',
      status: 'succeeded',
      stepId: 'a',
      taskName: 'Farm',
      settings: steps.settingsOf(step('a')),
      startedAt: iso(NOW),
      endedAt: iso(NOW + minutes * MINUTE),
      ...more,
    },
  ],
});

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

test('the usual time prefers runs with the same settings', () => {
  const records = [
    past(10),
    past(20, { stepId: 'other' }),
    past(90, { settings: 'different' }),
    past(1, { result: 'nothing' }),
    past(1, { status: 'aborted', result: 'aborted' }),
  ];
  assert.equal(estimate.usual(records, step('a')), 15 * MINUTE);
  assert.equal(estimate.usual([past(90, { settings: 'different' })], step('a')), 90 * MINUTE);
  // 只列出计划的次数再少，也比别的设置的用时可信
  const planned = [past(2, { result: 'plan' }), past(90, { settings: 'different' })];
  assert.equal(estimate.usual(planned, step('a')), 2 * MINUTE);
  assert.equal(estimate.usual(records, step('z', 'Letters')), undefined);
  assert.equal(estimate.usual([past(5, { startedAt: undefined })], step('a')), undefined);
  assert.equal(estimate.usual([], step('a', '__MXU_SLEEP__')), 5000);
});

test('nested progress gives a fraction of the whole step', () => {
  const part = (done: number, total: number | null) => ({ done, total, unit: '轮' });
  const of = (...parts: ReturnType<typeof part>[]) => estimate.fraction({ parts, until: null });
  assert.equal(of(part(0, 5), part(12, 20)), 0.12);
  assert.equal(of(part(1, 4), part(3, null)), 0.25);
  assert.equal(of(part(3, null), part(1, 2)), undefined);
  assert.equal(of(part(9, 5)), 1);
  assert.equal(estimate.fraction(null), undefined);
});

test('the remaining time is never negative and honours a wait', () => {
  const half = { parts: [{ done: 1, total: 2, unit: '局' }], until: null };
  const running = (more: Partial<StepRun> = {}) =>
    going('a', { status: 'running', began: NOW - 10 * MINUTE, ...more });
  const left = (more: Partial<StepRun>, usual?: number) =>
    estimate.remaining(running(more), usual, NOW);
  assert.equal(left({}), undefined);
  assert.equal(left({}, 30 * MINUTE), 20 * MINUTE);
  assert.equal(left({}, 5 * MINUTE), 0);
  assert.equal(left({ progress: half }), 10 * MINUTE);
  assert.equal(left({ progress: half }, 30 * MINUTE), 15 * MINUTE);
  assert.equal(left({ progress: { parts: [], until: NOW + MINUTE } }), MINUTE);
  assert.equal(left({ ended: NOW }), 0);
  assert.equal(estimate.remaining(going('a'), 7, NOW), 7);
});

test('the workflow estimate covers only the steps that will run', () => {
  const total = (selectedTasks: SelectedTask[], list: StepRun[], records = [past(10)]) =>
    estimate.runRemaining(
      { selectedTasks },
      { began: NOW, cleaning: false, aborting: null, steps: list } as InstanceRun,
      records,
      NOW,
    );
  const done = going('a', { status: 'succeeded', result: 'done', began: NOW, ended: NOW });
  const ruled = (result: string) => step('c', 'Farm', [{ step: 'a', on: [result] }]);
  assert.equal(total([step('a'), step('b')], [done, going('b')]), 10 * MINUTE);
  assert.equal(total([step('a'), ruled('failed')], [done, going('c')]), 0);
  assert.equal(total([step('a'), ruled('done')], [going('a'), going('c')]), 20 * MINUTE);
  assert.equal(total([step('a')], [going('a', { skip: true })]), 0);
  assert.equal(total([step('a')], [going('a')], []), undefined);
  const endless = step('a', 'Letters', undefined, {
    optionValues: { Rounds: { type: 'select', caseName: '不限局数' } },
  });
  assert.equal(total([endless], [going('a')]), undefined);
  assert.equal(estimate.runRemaining({ selectedTasks: [] }, undefined, [], NOW), undefined);
});

test('a wait until a time uses the clock of the gaming computer', () => {
  const wait = step('a', '__MXU_WAITUNTIL__', undefined, {
    optionValues: { Until: { type: 'input', values: { target_time: '21:00' } } },
  });
  const run = { began: NOW, cleaning: false, aborting: null, steps: [going('a')] } as InstanceRun;
  const { useAppStore } = appStore;
  const { backendUtcOffset } = useAppStore.getState();
  // NOW 在这个时区是 20:00
  useAppStore.setState({ backendUtcOffset: 8 * 60 });
  assert.equal(estimate.runRemaining({ selectedTasks: [wait] }, run, [], NOW), 60 * MINUTE);
  useAppStore.setState({ backendUtcOffset: 9 * 60 });
  assert.equal(estimate.runRemaining({ selectedTasks: [wait] }, run, [], NOW), 24 * 60 * MINUTE);
  useAppStore.setState({ backendUtcOffset });
});

test('the result text names aborted and skipped steps', () => {
  const record = past(1);
  assert.equal(progress.resultText(record).text, '全部完成');
  record.tasks.push({ name: '', status: 'aborted' }, { name: '', status: 'skipped' });
  assert.equal(progress.resultText(record).text, '已完成，中止 1 个步骤，跳过 1 个步骤');
  record.tasks = [{ name: '', status: 'blocked' }];
  assert.deepEqual(progress.resultText(record), { text: '1 个步骤不满足运行条件', tone: '' });
  record.tasks = past(1).tasks;
  // 没有运行过的步骤不能取到没有注明任务的日志
  record.logs.push({ id: '1', timestamp: iso(NOW), type: 'focus', message: '别的' } as never);
  record.tasks[0].stepId = 'x';
  assert.equal(progress.lastSaid(record, 'x'), '');
});

test('the position counts the steps of this run, not the disabled ones', () => {
  const disabled = step('b', 'Farm', undefined, { enabled: false });
  put(step('a', 'Letters'), disabled, step('c'), step('d'));
  const off = going('b', { status: 'skipped', off: true });
  const at = (...list: StepRun[]) => {
    const run = { began: NOW, cleaning: false, aborting: null, steps: list };
    const { steps, at } = progress.progressOf(flow(), run);
    return [steps.map((one) => one?.id), at];
  };
  const running = { status: 'running' } as const;
  const ended = { status: 'succeeded' } as const;
  assert.deepEqual(at(going('a', running), off, going('c')), [['a', 'c'], 0]);
  assert.deepEqual(at(going('a', ended), off, going('c'), going('d')), [['a', 'c', 'd'], 1]);
  assert.deepEqual(at(going('a', ended), off, going('c', ended)), [['a', 'c'], 1]);
  // 单独运行已关闭的步骤
  assert.deepEqual(at(going('b', running)), [['b'], 0]);
  assert.deepEqual(progress.progressOf(flow()), { steps: [], at: 0 });
});

test('step progress updates only the step it belongs to', () => {
  const steps = [going('a'), going('b')];
  appStore.useAppStore.setState({
    instanceRun: { flow: { began: NOW, cleaning: false, aborting: null, steps } },
  });
  const now = { parts: [{ done: 1, total: 5, unit: '局' }], until: null };
  store().setStepProgress('flow', 'b', now);
  store().setStepProgress('elsewhere', 'b', now);
  assert.deepEqual(
    store().instanceRun.flow.steps.map((s) => s.progress),
    [null, now],
  );
  assert.equal(store().instanceRun.elsewhere, undefined);
});

test('the web page skips and aborts over HTTP, and a late request changes nothing', async () => {
  const asked: [string, unknown][] = [];
  let done = true;
  globalThis.fetch = (async (url: string, init: RequestInit) => {
    asked.push([String(url), JSON.parse(String(init.body))]);
    return new Response(JSON.stringify({ done }), {
      headers: { 'content-type': 'application/json' },
    });
  }) as typeof fetch;
  const running = going('b', { status: 'running', began: NOW });
  appStore.useAppStore.setState({
    instanceRun: {
      flow: { began: NOW, cleaning: false, aborting: null, steps: [going('a'), running] },
    },
  });
  assert.equal(await run.skipStep('flow', 'a', true), true);
  assert.equal(await run.abortStep('flow', 'b'), true);
  assert.equal(store().instanceRun.flow.steps[0].skip, true);
  assert.equal(store().instanceRun.flow.aborting, 'b');
  done = false;
  assert.equal(await run.skipStep('flow', 'a', false), false);
  assert.equal(store().instanceRun.flow.steps[0].skip, true);
  assert.deepEqual(
    asked.map(([url, body]) => [url.replace(/^.*\/maa/, '/maa'), body]),
    [
      ['/maa/instances/flow/steps/a/skip', { skip: true }],
      ['/maa/instances/flow/steps/b/abort', {}],
      ['/maa/instances/flow/steps/a/skip', { skip: false }],
    ],
  );
});

test('the end of the previous run does not end a run that is starting', () => {
  const before = going('a', { status: 'succeeded', result: 'done', began: NOW, ended: NOW });
  const previous = {
    instances: {
      flow: {
        connected: true,
        resourceLoaded: true,
        taskerInited: true,
        isRunning: false,
        taskRunState: {
          statuses: { a: 'succeeded' },
          mappings: { 7: 'a' },
          pendingTaskIds: [],
          currentTaskIndex: 0,
          overallStatus: 'Succeeded',
          began: NOW,
          cleaning: false,
          aborting: null,
          steps: [before],
        },
      },
    },
    starting: [],
    cachedAdbDevices: [],
    cachedWin32Windows: [],
    cachedWlrootsSockets: [],
    cachedGamescopeInstances: [],
  } as never;
  put(step('a'));
  store().beginInstanceStarting('flow');
  appStore.useAppStore.setState({
    instanceRun: { flow: { began: null, cleaning: false, aborting: null, steps: [going('a')] } },
    instanceTaskRunStatus: { flow: { a: 'pending' } },
    instanceTaskStatus: { flow: 'Running' },
  });
  store().updateInstance('flow', { isRunning: true });
  const shown = () => [
    flow().isRunning,
    store().instanceRun.flow.steps[0].status,
    store().instanceTaskRunStatus.flow.a,
    store().instanceTaskStatus.flow,
  ];

  store().restoreBackendStates(previous);
  assert.deepEqual(shown(), [true, 'pending', 'pending', 'Running']);

  const waiting = store().instanceRun;
  store().clearTaskRunStatus('flow');
  store().restoreBackendStates(previous);
  assert.equal(flow().isRunning, false, 'a refused start');

  store().updateInstance('flow', { isRunning: true });
  appStore.useAppStore.setState({ instanceRun: { flow: { ...waiting.flow, began: NOW } } });
  store().restoreBackendStates(previous);
  assert.equal(flow().isRunning, false, 'a run that had already begun');

  store().endInstanceStarting('flow');
  store().restoreBackendStates(previous);
  assert.deepEqual(shown(), [false, 'succeeded', 'succeeded', 'Succeeded']);
});

test('the run state is read from the backend, and an old backend gives none', async () => {
  const state = (task_run_state: object) => ({
    connected: true,
    resource_loaded: true,
    tasker_inited: true,
    is_running: true,
    task_run_state,
  });
  const steps = [going('a', { status: 'running', began: NOW })];
  globalThis.fetch = (async () =>
    new Response(
      JSON.stringify({
        instances: {
          flow: state({ statuses: { a: 'running' }, mappings: { 7: 'a' }, began: NOW, steps }),
          old: state({ statuses: {} }),
        },
        starting: [],
        cached_adb_devices: [],
        cached_win32_windows: [],
        cached_wlroots_sockets: [],
        cached_gamescope_instances: [],
      }),
      { headers: { 'content-type': 'application/json' } },
    )) as typeof fetch;
  put(step('a'));
  store().restoreBackendStates((await maa.maaService.getAllStates())!);
  assert.deepEqual(store().instanceRun.flow, {
    began: NOW,
    cleaning: false,
    aborting: null,
    steps,
  });
  assert.deepEqual(store().instanceRun.old.steps, []);
  assert.equal(flow().isRunning, true);
});
