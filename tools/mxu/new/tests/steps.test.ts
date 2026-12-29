import assert from 'node:assert/strict';
import { after, afterEach, before, beforeEach, mock, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { act, createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer, type ViteDevServer } from 'vite';
import type { InstanceRun, StepRun } from '../src/stores/types';
import type { Instance, OptionValue, SchedulePolicy, SelectedTask } from '../src/types/interface';

let server: ViteDevServer;
let appStore: typeof import('../src/stores/appStore');
let steps: typeof import('../src/maadna/steps');
let block: typeof import('../src/maadna/block');
let time: typeof import('../src/maadna/time');
let ui: typeof import('../src/maadna/ui');
let remote: typeof import('../src/maadna/remote');
let workflow: typeof import('../src/maadna/Workflow');
let addPanel: typeof import('../src/maadna/AddPanel');
let stepPanel: typeof import('../src/maadna/StepPanel');
let createRoot: typeof import('react-dom/client').createRoot;

const originalFetch = globalThis.fetch;
const timezone = process.env.TZ;

const select = (label: string, names: string[], more: Record<string, object> = {}) => ({
  type: 'select',
  label,
  cases: names.map((name) => ({ name, ...more[name] })),
  default_case: names[0],
});
const checkbox = (label: string, labels: Record<string, string>, ticked: string[]) => ({
  type: 'checkbox',
  label,
  cases: Object.entries(labels).map(([name, label]) => ({ name, label })),
  default_case: ticked,
});
const input = (label: string, ...inputs: object[]) => ({ type: 'input', label, inputs });

/** 与 assets/tasks 中的写法一致，只留下测试用到的 */
const PROJECT = {
  name: 'Fixture',
  controller: [
    {
      name: 'Win32',
      type: 'Win32',
      win32: { class_regex: '^UnrealWindow$', window_regex: '二重螺旋' },
    },
  ],
  resource: [],
  group: [
    { name: 'Mission', label: '挑战关卡' },
    { name: 'Daily', label: '日常和养成' },
    { name: 'Lists', label: '更新清单' },
    { name: 'Tools', label: '工具' },
    { name: 'Empty', label: '没有步骤的分组' },
  ],
  task: [
    {
      name: 'Letters',
      label: '挑战委托密函',
      group: ['Mission'],
      description: '按设置挑战委托密函。\n\n技能在「设置 → 战斗」中配置。',
      option: ['LettersUse', 'LettersCount', 'LettersNone'],
    },
    { name: 'Farm', label: '刷取魔之楔', group: ['Mission'], option: ['FarmTarget'] },
    { name: 'Goal', label: '获取角色和武器', group: ['Mission'], option: ['GoalMode'] },
    { name: 'MoonHunter', label: '挑战狩月人之阶', group: ['Mission'], option: ['RunLimit'] },
    {
      name: 'Nightbook',
      label: '挑战夜航手册',
      group: ['Mission'],
      option: ['NightbookLevel', 'NightbookCount', 'RunLimit'],
    },
    { name: 'Commission', label: '挑战扼守或探险委托', group: ['Mission'] },
    { name: 'Theatre', label: '挑战沉浸式戏剧', group: ['Mission'] },
    { name: 'Fishing', label: '自动钓鱼', group: ['Daily'] },
    { name: 'Claim', label: '领取奖励', group: ['Daily'], option: ['ClaimPages'] },
    {
      name: 'LetterBuy',
      label: '购买密函',
      group: ['Daily'],
      option: ['LetterBuyMode', 'LetterBuyLimits'],
    },
    { name: 'ForgeMake', label: '铸造武器', group: ['Daily'], option: ['ForgeMakeMode'] },
    { name: 'Unlock', label: '解锁', group: ['Daily'], option: ['UnlockKinds', 'UnlockMode'] },
    { name: 'Roster', label: '更新角色和武器清单', group: ['Lists'] },
    { name: 'Assist', label: '实时辅助', group: ['Tools'] },
  ].map((task) => ({ entry: task.name, ...task })),
  option: {
    LettersUse: select('使用密函', ['游戏内顺序', '指定名称优先', '仅使用指定名称'], {
      指定名称优先: { option: ['LettersNames'] },
      仅使用指定名称: { label: '仅指定名称', option: ['LettersNames'] },
    }),
    LettersNames: input('指定的密函', { name: 'names', label: '名称', default: '', verify: '\\S' }),
    LettersCount: input(
      '挑战次数',
      { name: 'rounds', label: '每局轮次', default: '10', verify: '^[1-9][0-9]?$' },
      { name: 'runs', label: '最多局数', default: '5', verify: '^[1-9][0-9]{0,2}$' },
    ),
    LettersNone: select('无合适委托时', ['结束任务', '等到下次刷新', '一直等待']),
    FarmTarget: select('目标', ['自动选择', '指定名称'], { 指定名称: { option: ['FarmNames'] } }),
    FarmNames: input('指定名称', { name: 'names', label: '名称', default: '', verify: '\\S' }),
    GoalMode: select('执行方式', ['只列出计划', '直接执行']),
    RunLimit: select('局数', ['指定局数', '不限局数'], {
      指定局数: { label: '指定', option: ['RunCount'] },
      不限局数: { label: '不限' },
    }),
    RunCount: input('指定', { name: 'runs', label: '局数', default: '1' }),
    NightbookLevel: select('等级', ['Lv.65', 'Lv.70']),
    NightbookCount: input('挑战次数', { name: 'row', label: '关卡序号', default: '1' }),
    ClaimPages: checkbox(
      '范围',
      {
        ClaimTraining: '历练',
        ClaimGuild: '协会',
        ClaimPoems: '吟游诗集',
        ClaimRenown: '声名',
        ClaimForge: '铸造',
      },
      ['ClaimTraining', 'ClaimRenown'],
    ),
    LetterBuyMode: select('执行方式', ['只列出计划', '直接购买']),
    LetterBuyLimits: input('购买上限', {
      name: 'stock',
      label: '每种补到（张）',
      default: '20',
      verify: '^[1-9][0-9]?$',
    }),
    ForgeMakeMode: select('执行方式', ['只列出计划', '直接铸造']),
    UnlockKinds: checkbox('范围', { 追忆: '追忆', 溯源: '溯源' }, ['追忆', '溯源']),
    UnlockMode: select('执行方式', ['只列出计划', '直接解锁']),
  },
};

/** 只用来运行 useEffect，画面都用服务端渲染检查 */
const page = Object.assign(new EventTarget(), {
  nodeType: 9,
  activeElement: null,
  hidden: false,
  getElementById: (_id: string): unknown => null,
});

before(async () => {
  const items = new Map<string, string>();
  const storage = {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => items.set(key, value),
    removeItem: (key: string) => items.delete(key),
  };
  const window = Object.assign(new EventTarget(), {
    location: new URL('http://fixture.invalid/'),
    localStorage: storage,
    sessionStorage: storage,
    matchMedia: () => ({ matches: true }),
    HTMLIFrameElement: class {},
  });
  for (const [name, value] of Object.entries({
    window: Object.assign(window, { self: window, top: window }),
    localStorage: storage,
    sessionStorage: storage,
    IS_REACT_ACT_ENVIRONMENT: true,
  }))
    Object.defineProperty(globalThis, name, { configurable: true, writable: true, value });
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
  appStore = await load('/src/stores/appStore.ts');
  steps = await load('/src/maadna/steps.ts');
  block = await load('/src/maadna/block.ts');
  time = await load('/src/maadna/time.ts');
  ui = await load('/src/maadna/ui.ts');
  remote = await load('/src/maadna/remote.ts');
  workflow = await load('/src/maadna/Workflow.tsx');
  addPanel = await load('/src/maadna/AddPanel.tsx');
  stepPanel = await load('/src/maadna/StepPanel.tsx');
  // 有的模块载入时如果有 document，会往里面添加样式
  Object.defineProperty(globalThis, 'document', { configurable: true, value: page });
  ({ createRoot } = await import('react-dom/client'));
});

after(async () => {
  await server?.close();
});

type Store<T> = { setState(state: Partial<T>): void; getInitialState(): T };

/** 服务端渲染时，组件读到的是 store 的初始状态 */
function set<T>(store: Store<T>, state: Partial<T>) {
  store.setState(state);
  Object.assign(store.getInitialState() as object, state);
}
type App = ReturnType<typeof appStore.useAppStore.getState>;
const app = (state: object) => set(appStore.useAppStore as Store<App>, state as Partial<App>);

const LINK = { state: 'idle', name: '', text: '', url: '', times: 0, note: '' } as const;

beforeEach(() => {
  process.env.TZ = 'Asia/Shanghai';
  app({
    projectInterface: PROJECT,
    backendOS: 'windows',
    instances: [],
    instanceRun: {},
    instanceStarting: {},
    startingElsewhere: [],
    globalOptionValues: {},
    clockOffset: 0,
    activeInstanceId: 'flow',
    currentPage: 'main',
  });
  set(block.useLatch, { locked: false });
  set(block.useGame, { open: undefined });
  set(remote.useRemoteStore, { target: '', machines: [], link: LINK });
  set(ui.useUi, { panel: undefined });
});

afterEach(async () => {
  await unmountAll();
  mock.timers.reset();
  globalThis.fetch = originalFetch;
  page.hidden = false;
  for (const name of ['__TAURI__', '__TAURI_INTERNALS__'])
    Reflect.deleteProperty(globalThis.window, name);
  if (timezone === undefined) delete process.env.TZ;
  else process.env.TZ = timezone;
});

const pick = (caseName: string): OptionValue => ({ type: 'select', caseName });
const tick = (...caseNames: string[]): OptionValue => ({ type: 'checkbox', caseNames });
const type = (values: Record<string, string>): OptionValue => ({ type: 'input', values });
const flip = (value: boolean): OptionValue => ({ type: 'switch', value });

const step = (
  taskName: string,
  optionValues: Record<string, OptionValue> = {},
  more: Partial<SelectedTask> = {},
): SelectedTask => ({
  id: taskName,
  taskName,
  enabled: true,
  optionValues,
  expanded: false,
  ...more,
});

const flow = (selectedTasks: SelectedTask[], more: Partial<Instance> = {}): Instance => ({
  id: 'flow',
  name: '日常',
  isRunning: false,
  selectedTasks,
  ...more,
});

const plainText = (html: string) => html.replace(/<[^>]+>/g, '');

/** 工作流页面上玩家看到的内容 */
function show(instance: Instance) {
  app({ instances: [instance] });
  const html = renderToStaticMarkup(createElement(workflow.WorkflowPage, { instance })).replace(
    /<svg.*?<\/svg>/g,
    '',
  );
  const found = (pattern: RegExp) => plainText(pattern.exec(html)?.[1] ?? '').trim();
  const cards = html
    .split('data-step=')
    .slice(1)
    .map((card) => ({
      text: plainText(card),
      costs: plainText(/<span class="tag warn">(.*?)<\/span>/.exec(card)?.[1] ?? ''),
      warning: plainText(/<p class="s warn">(.*?)<\/p>/.exec(card)?.[1] ?? ''),
      settings: [...card.matchAll(/<dt>(.*?)<\/dt><dd class="(.*?)">(.*?)<\/dd>/g)].map(
        ([, name, tone, value]) => `${name}：${value}${tone === 'warn' ? '（要处理）' : ''}`,
      ),
    }));
  return {
    canStart: !/class="go" disabled/.test(html),
    status: found(/<p class="s dim" role="status">(.*?)<\/p>/),
    running: found(/<p class="s" role="status">.*?<\/p><p class="s dim">(.*?)<\/p>/),
    costs: found(/<p class="s warn">本次运行会消耗：(.*?)<\/p>/),
    schedule: found(/<button type="button" class="link s">(.*?)<\/button>/),
    game: found(/<span class="dim">游戏<\/span><span class="cut">(.*?)<\/span>/),
    cards,
  };
}
const card = (one: SelectedTask) => show(flow([one])).cards[0];

/** 读取一个 hook 现在的结果 */
function read<T>(hook: () => T): T {
  let got: T;
  renderToStaticMarkup(
    createElement(() => {
      got = hook();
      return null;
    }),
  );
  return got!;
}

const mounted: (() => Promise<void>)[] = [];
const unmountAll = async () => {
  for (const unmount of mounted.splice(0)) await unmount();
};

/** 让 hook 真的运行，包括它的定时器。测试结束时自动卸载 */
async function mount(hook: () => void) {
  const container = Object.assign(new EventTarget(), {
    nodeType: 1,
    tagName: 'DIV',
    namespaceURI: 'http://www.w3.org/1999/xhtml',
    ownerDocument: page,
  });
  const root = createRoot(container as never);
  const Hook = () => {
    hook();
    return null;
  };
  await act(async () => root.render(createElement(Hook)));
  mounted.push(() => act(async () => root.unmount()));
}

/** 等请求的结果写进 store */
const settle = () =>
  act(async () => {
    for (let i = 0; i < 5; i++) await new Promise((done) => setImmediate(done));
  });

const pass = async (ms: number) => {
  await act(async () => mock.timers.tick(ms));
  await settle();
};

// 消耗什么

test('every step that spends says what it takes, and a plan takes nothing', () => {
  const spent = (...args: Parameters<typeof step>) => show(flow([step(...args)])).costs;
  assert.equal(spent('Letters'), '密函');
  assert.equal(spent('MoonHunter'), '门票');
  assert.equal(spent('Fishing'), '鱼饵');
  assert.equal(spent('Farm'), '');
  for (const [taskName, option, real, costs] of [
    ['LetterBuy', 'LetterBuyMode', '直接购买', '线索'],
    ['ForgeMake', 'ForgeMakeMode', '直接铸造', '材料、设计稿、铜币'],
    ['Unlock', 'UnlockMode', '直接解锁', '思绪片段'],
    ['Goal', 'GoalMode', '直接执行', '线索、密函、材料、设计稿、铜币、思绪片段'],
  ]) {
    assert.equal(spent(taskName, { [option]: pick(real) }), costs, taskName);
    assert.equal(spent(taskName, { [option]: pick('只列出计划') }), '', taskName);
    assert.equal(spent(taskName), '', `${taskName} 默认只列出计划`);
  }
});

test('claiming rewards takes items only when 声名 is ticked', () => {
  const costs = (...pages: string[]) => card(step('Claim', { ClaimPages: tick(...pages) })).costs;
  assert.equal(costs('ClaimTraining', 'ClaimRenown'), '消耗惠赠物品');
  assert.equal(costs('ClaimTraining'), '');
  assert.equal(card(step('Claim')).costs, '消耗惠赠物品', '默认勾选');
});

test('the workflow lists each cost once and leaves out the steps that are off', () => {
  const shown = show(
    flow([
      step('Letters'),
      step('Goal', { GoalMode: pick('直接执行') }),
      step('Fishing', {}, { enabled: false }),
    ]),
  );
  assert.equal(shown.costs, '密函、线索、材料、设计稿、铜币、思绪片段');
  assert.deepEqual(
    shown.cards.map(({ costs }) => costs),
    ['消耗密函', '消耗线索等', ''],
  );
});

test('the chosen 委托手册 is a cost of the steps that can use it', () => {
  const costs = (taskName: string, Manual?: OptionValue) => {
    app({ globalOptionValues: Manual ? { Manual } : {} });
    return show(flow([step(taskName)])).costs;
  };
  for (const taskName of ['Farm', 'Nightbook', 'Commission'])
    assert.equal(costs(taskName, pick('800%')), '委托手册', taskName);
  assert.equal(costs('Letters', pick('800%')), '密函、委托手册');
  assert.equal(costs('Fishing', pick('800%')), '鱼饵');
  assert.equal(costs('Theatre', pick('800%')), '');
  assert.equal(costs('Goal', pick('800%')), '');
  assert.equal(costs('Farm', pick('不使用')), '');
  assert.equal(costs('Farm'), '');
});

test('a step that is spending cannot be aborted, one that only lists its plan can', () => {
  for (const [taskName, option, real] of [
    ['ForgeMake', 'ForgeMakeMode', '直接铸造'],
    ['Unlock', 'UnlockMode', '直接解锁'],
    ['Goal', 'GoalMode', '直接执行'],
  ]) {
    assert.equal(steps.canAbort(step(taskName, { [option]: pick(real) })), false, taskName);
    assert.equal(steps.canAbort(step(taskName)), true, taskName);
  }
  assert.equal(steps.canAbort(step('Farm')), true, '从不花费的步骤');
});

// 添加步骤和步骤面板

/** 「添加步骤」面板中的按钮，按分组 */
function offered(at: number) {
  const html = renderToStaticMarkup(
    createElement(addPanel.AddPanel, { instance: flow([step('Farm')]), at }),
  );
  return [...html.matchAll(/<h3>(.*?)<\/h3>(.*?)<\/section>/g)].map(([, name, list]) => ({
    name,
    jobs: [
      ...list.matchAll(/aria-disabled="(\w+)" aria-description="(.*?)"[^>]*>(.*?)<\/button>/g),
    ].map(([, refused, about, label]) => ({ label, about, refused: refused === 'true' })),
  }));
}

test('steps are offered by group, without the tools and without empty groups', () => {
  const groups = offered(1);
  assert.deepEqual(
    groups.map(({ name }) => name),
    ['挑战关卡', '日常和养成', '更新清单', '等待和系统操作'],
  );
  assert.ok(!groups.flatMap(({ jobs }) => jobs).some(({ label }) => label === '实时辅助'));
  assert.deepEqual(
    groups[2].jobs.map(({ label }) => label),
    ['更新角色和武器清单'],
  );
});

test('steps that start from a screen the player opens can only be added first', () => {
  const refused = (at: number) =>
    offered(at)
      .flatMap(({ jobs }) => jobs)
      .filter((job) => job.refused)
      .map(({ label, about }) => [label, about.startsWith('只能作为第一步。')]);
  assert.deepEqual(refused(1), [
    ['挑战狩月人之阶', true],
    ['挑战沉浸式戏剧', true],
    ['自动钓鱼', true],
  ]);
  assert.deepEqual(refused(0), []);
});

test('such a step warns on its card once another step runs before it', () => {
  const warnings = (...list: SelectedTask[]) => show(flow(list)).cards.map((one) => one.warning);
  const misplaced = '此步骤需要提前进入指定界面，请移到第一步';
  assert.deepEqual(warnings(step('Farm'), step('Fishing')), ['', misplaced]);
  assert.deepEqual(warnings(step('Farm', {}, { enabled: false }), step('Fishing')), ['', '']);
});

test('a step to add is described by its first paragraph and by what its defaults take', () => {
  const about = Object.fromEntries(
    offered(1).flatMap(({ jobs }) => jobs.map((job) => [job.label, job.about])),
  );
  assert.equal(about['挑战委托密函'], '按设置挑战委托密函。会消耗密函。');
  assert.equal(about['购买密函'], '');
  assert.equal(about['运行程序'], '运行指定的程序或脚本。');
});

test('a new step is on and starts with the defaults, including the nested ones', () => {
  const added = steps.newStep('MoonHunter');
  assert.equal(added.enabled, true);
  assert.deepEqual(added.optionValues, {
    RunLimit: pick('指定局数'),
    RunCount: type({ runs: '1' }),
  });
});

test('steps with fights link to the combat settings, and say which 委托手册 they use', () => {
  const panel = (taskName: string, Manual?: OptionValue) => {
    app({ globalOptionValues: Manual ? { Manual } : {} });
    const one = step(taskName);
    const instance = flow([one]);
    return plainText(
      renderToStaticMarkup(
        createElement(stepPanel.StepPanel, { instance, step: one, locked: false }),
      ),
    );
  };
  for (const taskName of ['Letters', 'Farm', 'Goal', 'Nightbook', 'Commission']) {
    assert.match(panel(taskName, pick('800%')), /战斗设置.*委托手册：800%。/, taskName);
    assert.match(panel(taskName, pick('不使用')), /委托手册：不使用。/, taskName);
  }
  for (const taskName of ['Theatre', 'MoonHunter']) {
    assert.match(panel(taskName, pick('800%')), /战斗设置/, taskName);
    assert.doesNotMatch(panel(taskName, pick('800%')), /委托手册/, taskName);
  }
  assert.doesNotMatch(panel('Fishing'), /战斗设置/);
});

// 卡片上的设置

test('a card shows amounts with their unit, and one chosen name beside its option', () => {
  assert.deepEqual(card(step('LetterBuy')).settings, ['执行方式：只列出计划', '每种补到：20 张']);
  assert.deepEqual(card(step('MoonHunter')).settings, ['局数：1']);
  const farm = { FarmTarget: pick('指定名称'), FarmNames: type({ names: ' 海妖、羽蛇 ' }) };
  assert.deepEqual(card(step('Farm', farm)).settings, ['目标：海妖、羽蛇']);
  const letters = { LettersUse: pick('仅使用指定名称'), LettersNames: type({ names: '海妖' }) };
  assert.equal(card(step('Letters', letters)).settings[0], '使用密函：仅指定名称 海妖');
});

test('a setting below the amounts appears on the card only after it was changed', () => {
  const settings = (LettersNone?: OptionValue) =>
    card(step('Letters', LettersNone && { LettersNone })).settings;
  const usual = ['使用密函：游戏内顺序', '每局轮次：10', '最多局数：5'];
  assert.deepEqual(settings(), usual);
  assert.deepEqual(settings(pick('结束任务')), usual);
  assert.deepEqual(settings(pick('等到下次刷新')), [...usual, '无合适委托时：等到下次刷新']);
});

test('the number of runs stays on the card, although it is chosen in a list', () => {
  assert.deepEqual(card(step('Nightbook')).settings, ['等级：Lv.65', '关卡序号：1', '局数：1']);
  const endless = card(step('Nightbook', { RunLimit: pick('不限局数') }));
  assert.equal(endless.settings.at(-1), '局数：不限');
});

test('ticked items are named up to three, then counted, and none asks for a choice', () => {
  const pages = ['ClaimTraining', 'ClaimGuild', 'ClaimPoems', 'ClaimRenown', 'ClaimForge'];
  const settings = (count: number) =>
    card(step('Claim', { ClaimPages: tick(...pages.slice(0, count).reverse()) })).settings;
  assert.deepEqual(settings(3), ['范围：历练、协会、吟游诗集']);
  assert.deepEqual(settings(4), ['范围：4 项']);
  assert.deepEqual(settings(5), ['范围：全部']);
  assert.deepEqual(settings(0), ['范围：未选择（要处理）']);
});

test('the built-in steps show their settings in Chinese, and only the switches that are on', () => {
  const launch = {
    __MXU_LAUNCH_OPTION__: type({ program: 'D:\\Tools\\Launcher\\start.exe', args: ' -quiet ' }),
    __MXU_LAUNCH_WAIT_OPTION__: flip(true),
    __MXU_LAUNCH_SKIP_OPTION__: flip(false),
  };
  assert.deepEqual(card(step('__MXU_LAUNCH__', launch)).settings, [
    '程序：start.exe',
    '参数：-quiet',
    '等待程序退出：开启',
  ]);
  assert.deepEqual(card(step('__MXU_LAUNCH__')).settings, ['程序：未填写（要处理）']);
  assert.deepEqual(card(step('__MXU_POWER__')).settings, ['操作：关机']);
  assert.deepEqual(card(step('__MXU_KILLPROC__')).settings, ['关闭 MaaDNA：开启']);
  const game = {
    __MXU_KILLPROC_SELF_OPTION__: flip(false),
    __MXU_KILLPROC_NAME_OPTION__: type({ process_name: 'game.exe' }),
  };
  assert.deepEqual(card(step('__MXU_KILLPROC__', game)).settings, ['程序名称：game.exe']);
});

test('a card never shows the key in an address or a password', () => {
  const url = 'https://push.example.com/send?key=TOPSECRET#TOPSECRET';
  const shown = card(step('__MXU_WEBHOOK__', { __MXU_WEBHOOK_OPTION__: type({ url }) }));
  assert.deepEqual(shown.settings, ['网址：push.example.com']);
  assert.doesNotMatch(shown.text, /TOPSECRET/);

  const notice = input(
    '通知',
    { name: 'address', label: '地址', password: true },
    { name: 'title', label: '标题', default: '完成' },
  );
  app({
    projectInterface: {
      ...PROJECT,
      task: [{ name: 'Farm', entry: 'Farm', label: '刷取', option: ['Notice'] }],
      option: { Notice: notice },
    },
  });
  const secret = card(step('Farm', { Notice: type({ address: 'TOPSECRET', title: '好了' }) }));
  assert.doesNotMatch(secret.text, /TOPSECRET/);
  assert.ok(secret.settings.includes('标题：好了'));
});

test('a card without settings gives the first paragraph of the description instead', () => {
  const description = '读取持有的角色和武器。\n\n约需 5 分钟。';
  const task = [{ name: 'Roster', entry: 'Roster', label: '更新清单', description }];
  app({ projectInterface: { ...PROJECT, task } });
  const { text } = card(step('Roster'));
  assert.match(text, /读取持有的角色和武器。/);
  assert.doesNotMatch(text, /约需/);
});

test('a step that may never end warns, but only while that choice is in use', () => {
  const warning = (one: SelectedTask) => card(one).warning;
  const endless = '此步骤可能一直运行，后面的步骤可能不会运行';
  assert.equal(warning(step('MoonHunter', { RunLimit: pick('不限局数') })), endless);
  assert.equal(warning(step('Letters', { LettersNone: pick('一直等待') })), endless);
  assert.equal(warning(step('MoonHunter')), '');
  assert.equal(warning(step('Farm', { RunLimit: pick('不限局数') })), '');
});

// 设置的摘要，用来找设置相同的运行记录来估计用时

test('the order in which settings were saved or defined does not make them different', () => {
  const claim = (...pages: string[]) =>
    steps.settingsOf(step('Claim', { ClaimPages: tick(...pages) }));
  assert.equal(claim('ClaimGuild', 'ClaimForge'), claim('ClaimForge', 'ClaimGuild'));
  assert.notEqual(claim('ClaimGuild', 'ClaimForge'), claim('ClaimGuild'));

  const letters = step('Letters', { LettersCount: type({ runs: '7', rounds: '3' }) });
  const before = steps.settingsOf(letters);
  const task = PROJECT.task.map((one) =>
    one.name === 'Letters'
      ? { ...one, option: ['LettersNone', 'LettersCount', 'LettersUse'] }
      : one,
  );
  app({ projectInterface: { ...PROJECT, task } });
  assert.equal(steps.settingsOf(letters), before);
});

test('settings saved before an input existed count as its default', () => {
  const runs = (values: Record<string, string>) =>
    steps.settingsOf(step('Letters', { LettersCount: type(values) }));
  assert.equal(runs({ rounds: '10' }), runs({ rounds: '10', runs: '5' }));
  assert.notEqual(runs({ rounds: '10' }), runs({ rounds: '10', runs: '6' }));
  assert.notEqual(runs({ rounds: '10', runs: '1' }), runs({ rounds: '1', runs: '10' }));
});

// 能不能开始

test('a workflow with nothing to run cannot start, and offers to add a step at its end', () => {
  const instance = flow([step('Farm', {}, { enabled: false })]);
  const shown = show(instance);
  assert.equal(shown.canStart, false);
  assert.match(shown.status, /^没有已开启的步骤/);
  block.unready(instance)!.action!.onClick();
  assert.deepEqual(ui.useUi.getState().panel, { kind: 'add', at: 1 });
  assert.equal(show(flow([step('Farm')])).canStart, true);
});

test('a setting that is missing or malformed stops the start and leads to that step', () => {
  const why = (...args: Parameters<typeof step>) => {
    const { canStart, status } = show(flow([step('Fishing'), step(...args)]));
    assert.equal(canStart, !status.includes('未设置'));
    return /的「(.*?)」未设置或格式不正确/.exec(status)?.[1] ?? '';
  };
  const count = (rounds: string, runs = '5') =>
    why('Letters', { LettersCount: type({ rounds, runs }) });
  assert.deepEqual(
    ['1', '99'].map((rounds) => count(rounds)),
    ['', ''],
  );
  for (const rounds of ['', '0', '05', '100', '3 ']) assert.equal(count(rounds), '每局轮次');
  assert.equal(count('10', '0'), '最多局数');
  assert.equal(why('Claim', { ClaimPages: tick() }), '范围');
  assert.equal(why('Farm', { FarmTarget: pick('指定名称') }), '名称');
  // 没有选中的选项里面的内容不影响运行
  assert.equal(why('Farm', { FarmTarget: pick('自动选择'), FarmNames: type({ names: '' }) }), '');
  // 旧版本保存的步骤没有后来加的输入
  assert.equal(why('Letters', { LettersCount: type({ rounds: '10' }) }), '');
  assert.equal(why('__MXU_WEBHOOK__', { __MXU_WEBHOOK_OPTION__: type({ url: '  ' }) }), '网址');
  assert.equal(why('__MXU_LAUNCH__', { __MXU_LAUNCH_OPTION__: type({ program: 'a.exe' }) }), '');

  const wrong = step('Farm', { FarmTarget: pick('指定名称') });
  assert.match(show(flow([wrong])).status, /^「刷取魔之楔」的「名称」未设置或格式不正确/);
  block.unready(flow([step('Fishing'), wrong]))!.action!.onClick();
  assert.deepEqual(ui.useUi.getState().panel, { kind: 'step', id: 'Farm' });
  assert.equal(show(flow([step('Fishing'), { ...wrong, enabled: false }])).canStart, true);
});

test('steps that wait for each other lead to one whose condition can be changed', () => {
  // 第三步没有条件，按列表顺序等第二步
  const list = [
    step('Letters', {}, { needs: [{ step: 'Claim' }] }),
    step('Farm', {}, { needs: [{ step: 'Claim' }] }),
    step('Claim'),
  ];
  const found = block.unready(flow(list))!;
  assert.equal(found.text, '「刷取魔之楔」、「领取奖励」互相等待，无法运行');
  found.action!.onClick();
  assert.deepEqual(ui.useUi.getState().panel, { kind: 'step', id: 'Farm' });
  assert.equal(show(flow(list)).canStart, false);
});

test('a loop is found through any of the conditions of a step', () => {
  const list = [
    step('Letters'),
    step('Farm', {}, { needs: [{ step: 'Letters' }, { step: 'Claim' }] }),
    step('Claim', {}, { needs: [{ step: 'Farm' }] }),
  ];
  assert.equal(block.unready(flow(list))?.text, '「刷取魔之楔」、「领取奖励」互相等待，无法运行');
  list[2] = step('Claim', {}, { needs: [{ step: 'Claim' }] });
  assert.equal(block.unready(flow(list))?.text, '「领取奖励」的运行条件不能是它自己');
});

test('the anti-cheat lock stops every start and comes before any other reason', () => {
  set(block.useLatch, { locked: true });
  const { canStart, status } = show(flow([]));
  assert.equal(canStart, false);
  assert.equal(status, '检测到反作弊提示，任务已锁定');
  app({ backendOS: 'macos' });
  assert.deepEqual(
    read(() => block.useBlock('flow')),
    {
      text: '检测到反作弊提示，任务已锁定',
      bad: true,
    },
  );
});

test('one workflow at a time: the others name the one that runs and lead to it', () => {
  const weekly = flow([step('Farm')], { id: 'weekly', name: '周常', isRunning: true });
  const blocked = (id: string | undefined, state: object) => {
    app({ instances: [flow([step('Farm')]), weekly], ...state });
    return read(() => block.useBlock(id));
  };
  const found = blocked('flow', {});
  assert.equal(found?.text, '正在运行「周常」');
  found?.action?.onClick();
  assert.equal(appStore.useAppStore.getState().activeInstanceId, 'weekly');
  // 设置页不属于任何工作流
  assert.equal(blocked(undefined, {})?.text, '正在运行「周常」');
  assert.equal(blocked('weekly', {}), undefined);

  // 还没有真正开始，或者由别的页面启动
  const idle = [flow([step('Farm')]), { ...weekly, isRunning: false }];
  assert.equal(blocked('flow', { instances: idle }), undefined);
  assert.ok(blocked('flow', { instances: idle, instanceStarting: { weekly: true } }));
  assert.ok(
    blocked('flow', { instances: idle, instanceStarting: {}, startingElsewhere: ['weekly'] }),
  );
});

test('the start is blocked as soon as another workflow gets ready, not only once it runs', async () => {
  app({ instances: [flow([]), flow([], { id: 'weekly', name: '周常' })] });
  let text: string | undefined;
  await mount(() => {
    text = block.useBlock('flow')?.text;
  });
  const after = async (state: object) => {
    await act(async () => app(state));
    return text;
  };
  assert.equal(text, undefined);
  assert.equal(await after({ instanceStarting: { weekly: true } }), '正在运行「周常」');
  assert.equal(await after({ instanceStarting: {} }), undefined);
  assert.equal(await after({ startingElsewhere: ['weekly'] }), '正在运行「周常」');
});

test('a running tool or list update is not called a workflow', () => {
  const blocked = (origin: Instance['origin']) => {
    const other = flow([], { id: 'other', name: '内部名称', isRunning: true, origin });
    app({ instances: [other] });
    return read(() => block.useBlock('flow'));
  };
  assert.deepEqual(blocked({ tools: true }), { text: '正在运行工具' });
  const lists = blocked({ lists: true });
  assert.equal(lists?.text, '正在更新清单');
  lists?.action?.onClick();
  assert.equal(appStore.useAppStore.getState().currentPage, 'inventory');
});

test('the web page of a computer that is not on Windows says that the game cannot run', () => {
  const blocked = (backendOS: string) => {
    app({ backendOS });
    return read(() => block.useBlock('flow'));
  };
  assert.deepEqual(blocked('macos'), { text: '游戏只能在 Windows 电脑上运行' });
  assert.equal(blocked('windows'), undefined);
  assert.equal(blocked(''), undefined, '还没有读到系统时不下结论');
});

test('the window says why it cannot run here, and offers what can be done about it', async () => {
  const asked: [string, unknown][] = [];
  let link: object = { ...LINK };
  const machines = [{ name: '书房', host: 'pc', folder: '' }];
  Object.assign(globalThis.window, {
    __TAURI__: {},
    __TAURI_INTERNALS__: {
      invoke: async (_command: string, args: { call: string; asked: { name?: string } }) => {
        if (args.call === 'connect') {
          asked.push([args.call, args.asked.name]);
          link = { ...LINK, name: '书房', state: 'working' };
        }
        return args.call === 'state' ? { machines, link } : null;
      },
    },
  });
  const blocked = (os: string, target: string, state: string) => {
    app({ backendOS: os });
    set(remote.useRemoteStore, { target, machines, link: { ...LINK, state } as never });
    return read(() => block.useBlock('flow'));
  };

  assert.equal(blocked('windows', '', 'idle'), undefined);
  const none = blocked('macos', '', 'idle');
  assert.equal(none?.text, '尚未选择运行游戏的电脑');
  let clicked = '';
  page.getElementById = (id) => ({ click: () => (clicked = id) });
  none?.action?.onClick();
  assert.equal(clicked, 'computer-picker');

  // 控制别的电脑时，本机是 Windows 也不能开始
  for (const os of ['windows', 'macos']) {
    assert.deepEqual(blocked(os, '书房', 'working'), { text: '正在连接「书房」' });
    assert.deepEqual(blocked(os, '书房', 'connected'), {
      text: '正在控制「书房」，请在窗口中操作',
    });
  }
  const failed = blocked('windows', '书房', 'failed');
  assert.equal(failed?.text, '无法连接「书房」');
  assert.equal(failed?.bad, true);
  assert.equal(failed?.action?.label, '重新连接');
  failed?.action?.onClick();
  await remote.refreshRemote();
  assert.deepEqual(asked, [['connect', '书房']]);
  assert.equal(remote.useRemoteStore.getState().link.state, 'working');
});

// 反作弊锁定和游戏窗口

test('the lock is noticed when a run ends and every five seconds, and shown until it is lifted', async () => {
  mock.timers.enable({ apis: ['setInterval'] });
  let locked = false;
  const asked = new Set<string>();
  globalThis.fetch = (async (url: string, init: RequestInit) => {
    asked.add(`${init.method} ${new URL(url, 'http://fixture.invalid').searchParams.get('path')}`);
    return new Response(null, { status: locked ? 200 : 404 });
  }) as typeof fetch;
  const shown = () => block.useLatch.getState().locked;
  app({ instances: [flow([], { isRunning: true })] });
  await mount(block.useWatchLatch);
  await settle();
  assert.equal(shown(), false);
  locked = true;
  await act(async () => app({ instances: [flow([])] }));
  await settle();
  assert.equal(shown(), true);
  locked = false;
  await pass(4999);
  assert.equal(shown(), true);
  await pass(1);
  assert.equal(shown(), false);
  assert.deepEqual([...asked], ['HEAD config/anticheat_stop']);
  await unmountAll();
  locked = true;
  await pass(5000);
  assert.equal(shown(), false);
});

test('a lost connection does not make the lock look lifted', async () => {
  mock.timers.enable({ apis: ['setInterval'] });
  let answer = () => new Response(null, { status: 200 });
  globalThis.fetch = (async () => answer()) as typeof fetch;
  app({ instances: [flow([])] });
  await mount(block.useWatchLatch);
  await settle();
  assert.equal(block.useLatch.getState().locked, true);
  answer = () => {
    throw new TypeError('Failed to fetch');
  };
  await pass(5000);
  assert.equal(block.useLatch.getState().locked, true);
  answer = () => new Response(null, { status: 401 });
  await pass(5000);
  assert.equal(block.useLatch.getState().locked, true);
});

test('the game counts as open only while its window is found, and unknown when that fails', async () => {
  mock.timers.enable({ apis: ['setInterval'] });
  const asked: URL[] = [];
  let answer = () => Response.json([]);
  globalThis.fetch = (async (url: string) => {
    asked.push(new URL(url, 'http://fixture.invalid'));
    return answer();
  }) as typeof fetch;
  const status = () => {
    set(block.useGame, block.useGame.getState());
    const { game, status } = show(flow([step('Farm')]));
    return [game, status.includes('未检测到游戏')];
  };
  await mount(block.useWatchGame);
  await settle();
  assert.deepEqual(status(), ['未打开', true]);
  assert.deepEqual(Object.fromEntries(asked[0].searchParams), {
    class_regex: '^UnrealWindow$',
    window_regex: '二重螺旋',
  });

  answer = () =>
    Response.json([{ handle: 1, class_name: 'UnrealWindow', window_name: '二重螺旋' }]);
  await pass(9_999);
  assert.deepEqual(status(), ['未打开', true]);
  await pass(1);
  assert.deepEqual(status(), ['已打开', false]);

  // 网页在后台时不查，也不改变显示的内容
  page.hidden = true;
  const before = asked.length;
  await pass(10_000);
  assert.equal(asked.length, before);
  assert.deepEqual(status(), ['已打开', false]);
  page.hidden = false;

  answer = () => {
    throw new TypeError('Failed to fetch');
  };
  await pass(10_000);
  assert.deepEqual(status(), ['未知', false]);
});

test('the game is not looked for on a computer that cannot run it', async () => {
  let asked = 0;
  globalThis.fetch = (async () => {
    asked++;
    return Response.json([]);
  }) as typeof fetch;
  app({ backendOS: 'macos' });
  await mount(block.useWatchGame);
  await settle();
  assert.equal(asked, 0);
  assert.equal(show(flow([step('Farm')])).game, '未知');
});

// 时间

test('a schedule is read as the days and times it runs on', () => {
  const text = (weekdays: number[], ...times: string[]) =>
    time.scheduleText({ weekdays, times } as SchedulePolicy);
  assert.equal(text([0, 1, 2, 3, 4, 5, 6], '05:10'), '每天 05:10');
  assert.equal(text([1, 2, 3, 4, 5], '05:10', '20:00'), '工作日 05:10、20:00');
  assert.equal(text([0, 6], '09:00'), '周末 09:00');
  assert.equal(text([0, 1, 2, 3, 4], '09:00'), '周一、周二、周三、周四、周日 09:00');
  assert.equal(text([2, 3, 4, 5, 6], '09:00'), '周二、周三、周四、周五、周六 09:00');
  assert.equal(text([0, 1], '09:00'), '周一、周日 09:00');
  assert.equal(text([1, 6], '09:00'), '周一、周六 09:00');
  assert.equal(text([1, 2, 3, 4, 5, 6], '09:00'), '周一、周二、周三、周四、周五、周六 09:00');
  assert.equal(text([], '09:00'), '');
  assert.equal(text([1]), '');
});

test('the workflow announces the first schedule that will really run', () => {
  const policy = (enabled: boolean, times: string[]): SchedulePolicy => ({
    id: times.join(),
    name: '定时',
    enabled,
    weekdays: [0, 1, 2, 3, 4, 5, 6],
    times,
  });
  const schedule = (...schedulePolicies: SchedulePolicy[]) =>
    show(flow([step('Farm')], { schedulePolicies })).schedule;
  const off = policy(false, ['01:00']);
  const unset = policy(true, []);
  assert.equal(schedule(off, unset, policy(true, ['05:10'])), '每天 05:10 自动运行');
  assert.equal(schedule(off, unset), '设置定时');
  assert.equal(show(flow([step('Farm')])).schedule, '设置定时');
});

test('a moment is today or yesterday by the calendar, not by hours passed', () => {
  const at = (text: string) => time.moment(new Date(text));
  mock.timers.enable({ apis: ['Date'], now: new Date('2026-03-02T00:05:00+08:00') });
  assert.equal(at('2026-03-02T00:00:00+08:00'), '今天 00:00');
  assert.equal(at('2026-03-01T23:59:59+08:00'), '昨天 23:59');
  assert.equal(at('2026-03-01T00:00:00+08:00'), '昨天 00:00');
  assert.equal(at('2026-02-28T23:59:00+08:00'), '2 月 28 日 23:59');
  mock.timers.setTime(Date.parse('2026-03-02T23:59:59.999+08:00'));
  assert.equal(at('2026-03-02T09:05:00+08:00'), '今天 09:05');
  assert.equal(at('2026-03-01T09:05:00+08:00'), '昨天 09:05');
});

test('yesterday is still yesterday when the clocks changed in between', () => {
  process.env.TZ = 'America/New_York';
  // 3 月 8 日只有 23 小时，11 月 1 日有 25 小时
  mock.timers.enable({ apis: ['Date'], now: new Date('2026-03-09T10:00:00-04:00') });
  assert.equal(time.moment(new Date('2026-03-08T10:00:00-04:00')), '昨天 10:00');
  assert.equal(time.moment(new Date('2026-03-07T10:00:00-05:00')), '3 月 7 日 10:00');
  mock.timers.setTime(Date.parse('2026-11-02T10:00:00-05:00'));
  assert.equal(time.moment(new Date('2026-11-01T10:00:00-05:00')), '昨天 10:00');
});

const SECOND = 1000;
const MINUTE = 60 * SECOND;
const HOUR = 60 * MINUTE;

test('a duration changes its unit at a full minute and a full hour', () => {
  assert.equal(time.duration(0), '0 秒');
  assert.equal(time.duration(1499), '1 秒');
  assert.equal(time.duration(59 * SECOND), '59 秒');
  assert.equal(time.duration(MINUTE), '1 分');
  assert.equal(time.duration(HOUR - SECOND), '59 分');
  assert.equal(time.duration(HOUR), '1 小时 0 分');
  assert.equal(time.duration(25 * HOUR + 61 * MINUTE), '26 小时 1 分');
  assert.equal(time.duration(-5 * SECOND), '0 秒');
});

test('the running clock counts full seconds and never goes below zero', () => {
  assert.equal(time.ticking(999), '0:00');
  assert.equal(time.ticking(6 * MINUTE + 5.9 * SECOND), '6:05');
  assert.equal(time.ticking(HOUR - 1), '59:59');
  assert.equal(time.ticking(HOUR), '1:00:00');
  assert.equal(time.ticking(12 * HOUR + 3 * MINUTE + 4 * SECOND), '12:03:04');
  assert.equal(time.ticking(-3 * SECOND), '0:00');
});

test('an estimate is given in whole minutes', () => {
  assert.equal(time.about(MINUTE - 1), '不到 1 分');
  assert.equal(time.about(MINUTE), '约 1 分');
  assert.equal(time.about(90 * SECOND), '约 2 分');
  assert.equal(time.about(HOUR - 20 * SECOND), '约 1 小时 0 分');
  assert.equal(time.about(2 * HOUR + 29 * SECOND), '约 2 小时 0 分');
});

const running = (began: number): InstanceRun => {
  const half = { parts: [{ done: 5, total: 10, unit: '轮' }], until: null };
  const one = { id: 'Farm', status: 'running', began, ended: null, result: null, skip: false };
  const going = { ...one, abortable: true, off: false, progress: half } as StepRun;
  return { began, cleaning: false, aborting: null, steps: [going] };
};

test('elapsed time uses the clock of the gaming computer, the end is told in local time', () => {
  const now = Date.parse('2026-03-02T20:00:00+08:00');
  mock.timers.enable({ apis: ['Date'], now });
  // 那台电脑的时钟快 2 小时，运行了 10 分钟，完成了一半
  const clockOffset = 2 * HOUR;
  app({ clockOffset, instanceRun: { flow: running(now + clockOffset - 10 * MINUTE) } });
  assert.equal(
    show(flow([step('Farm')], { isRunning: true })).running,
    '已用时 10:00，剩余约 10 分，预计 20:10 完成',
  );
});

test('the clock moves every second while something runs, and stands still otherwise', async () => {
  const now = Date.parse('2026-03-02T20:00:00+08:00');
  mock.timers.enable({ apis: ['Date', 'setInterval'], now });
  let shown = 0;
  const watch = async (active: boolean) => {
    const { useState } = await import('react');
    let turn: (active: boolean) => void = () => {};
    await mount(() => {
      const [on, setOn] = useState(active);
      turn = setOn;
      shown = time.useNow(on) - now;
    });
    return (on: boolean) => act(async () => turn(on));
  };
  const turn = await watch(false);
  await pass(5 * SECOND);
  assert.equal(shown, 0);
  await turn(true);
  assert.equal(shown, 5 * SECOND, '一开始运行就是现在的时间');
  await pass(999);
  assert.equal(shown, 5 * SECOND);
  await pass(1);
  assert.equal(shown, 6 * SECOND);
  await turn(false);
  await pass(3 * SECOND);
  assert.equal(shown, 6 * SECOND);
});
