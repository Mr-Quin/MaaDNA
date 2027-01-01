import assert from 'node:assert/strict';
import { after, before, beforeEach, mock, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { createServer, type ViteDevServer } from 'vite';

let server: ViteDevServer;
let appStore: typeof import('../src/stores/appStore');
let updater: typeof import('../src/maadna/update');
let remote: typeof import('../src/maadna/remote');

type Args = { url: string; zipPath: string; filePath: string; path: string };
let invoked: [string, Partial<Args>][] = [];
let failing: Record<string, unknown> = {};
let onInvoke: (name: string) => void = () => {};
/** cache 中已经下载完的安装包 */
let packages = new Set<string>();
const saved = new Map<string, string>();

const STEPS = ['download_file', 'remote_close', 'apply_full_update', 'plugin:process|restart'];
const steps = () => invoked.map(([name]) => name).filter((name) => STEPS.includes(name));
const given = (command: string) =>
  invoked.filter(([name]) => name === command).map(([, args]) => args);

const release = (version: string, names = [`MaaDNA-win-x86_64-${version}.zip`]) => ({
  tag_name: version,
  body: '修复问题',
  html_url: `https://github.com/Mr-Quin/MaaDNA/releases/tag/${version}`,
  assets: names.map((name) => ({ name, size: 9, browser_download_url: `https://x/${name}` })),
});

let asked: string[] = [];
const github = (body: unknown, status = 200) =>
  mock.method(globalThis, 'fetch', async (url: string) => {
    asked.push(url);
    return new Response(JSON.stringify(body), { status });
  });

before(async () => {
  const storage = {
    getItem: (key: string) => saved.get(key) ?? null,
    setItem: (key: string, value: string) => saved.set(key, value),
    removeItem: (key: string) => saved.delete(key),
  };
  const window = Object.assign(new EventTarget(), {
    location: new URL('http://fixture.invalid/'),
    localStorage: storage,
    sessionStorage: storage,
    __TAURI__: {},
    __TAURI_EVENT_PLUGIN_INTERNALS__: { unregisterListener() {} },
    __TAURI_INTERNALS__: {
      transformCallback: () => 1,
      invoke: async (name: string, args: Args & { savePath: string }) => {
        invoked.push([name, args]);
        onInvoke(name);
        if (name in failing) throw failing[name];
        if (name === 'download_file') {
          packages.add(args.savePath);
          return { session_id: 1, actual_save_path: args.savePath };
        }
        if (name === 'plugin:fs|exists' && args.path.endsWith('.zip'))
          return packages.has(args.path);
        if (name === 'move_update_package_to_old') packages.delete(args.filePath);
        if (name === 'get_data_dir') return 'C:/MaaDNA';
        if (name === 'plugin:path|dirname') return 'C:/MaaDNA/cache';
        return name === 'plugin:fs|exists' || name === 'current_exe_exists' ? true : null;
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
  appStore = await load('/src/stores/appStore.ts');
  updater = await load('/src/maadna/update.ts');
  remote = await load('/src/maadna/remote.ts');
});

after(() => server?.close());

beforeEach(() => {
  mock.restoreAll();
  invoked = [];
  asked = [];
  failing = {};
  onInvoke = () => {};
  packages = new Set();
  saved.clear();
  appStore.useAppStore.setState({
    backendOS: 'windows',
    basePath: 'C:/MaaDNA',
    dataPath: 'C:/MaaDNA',
    instances: [],
    instanceStarting: {},
    projectInterface: {
      interface_version: 2,
      name: 'MaaDNA',
      version: 'v0.9.0',
      github: 'https://github.com/Mr-Quin/MaaDNA',
      controller: [],
      resource: [],
      task: [],
    },
  });
  updater.useUpdate.setState({
    release: undefined,
    open: false,
    stage: undefined,
    percent: 0,
    problem: '',
  });
});

const busy = (isRunning: boolean) =>
  appStore.useAppStore.setState({
    instances: [{ id: 'daily', name: '日常', isRunning, selectedTasks: [] }],
  });
const now = () => updater.useUpdate.getState();

test('only a newer release counts', async () => {
  const found = async (version: string) => {
    github(release(version));
    return (await updater.findRelease())?.version;
  };
  assert.equal(await found('v0.10.0'), 'v0.10.0');
  assert.equal(asked[0], 'https://api.github.com/repos/Mr-Quin/MaaDNA/releases/latest');
  assert.equal(await found('v0.9.0'), undefined);
  assert.equal(await found('v0.8.9'), undefined);
  assert.equal(await found('nightly'), undefined);
});

test('no release yet is not an error, a refusal by GitHub is', async () => {
  github({ message: 'Not Found' }, 404);
  assert.equal(await updater.checkUpdate(), false);
  github({ message: 'rate limit' }, 403);
  await assert.rejects(updater.checkUpdate());
});

test('only the Windows package is installed from inside', async () => {
  const names = [
    'MaaDNA-macos-arm64-v1.0.0.zip',
    'MaaDNA-win-x86_64-v1.0.0.json',
    'MaaDNA-win-x86_64-v1.0.0.zip',
  ];
  github(release('v1.0.0', names));
  assert.equal((await updater.findRelease())?.file?.name, names[2]);
  appStore.useAppStore.setState({ backendOS: 'macos' });
  assert.deepEqual((await updater.findRelease())?.file, undefined);
  await updater.checkUpdate();
  await updater.update();
  assert.deepEqual(steps(), []);
});

const zip = (version: string) => `C:/MaaDNA/cache/MaaDNA-win-x86_64-${version}.zip`;

test('files are replaced after the remote client is closed, then MaaDNA restarts', async () => {
  github(release('v1.0.0'));
  await updater.checkUpdate();
  onInvoke = (name) => {
    if (name === 'remote_close') assert.ok(updater.isReplacing());
    if (name !== 'plugin:process|restart') return;
    const done = JSON.parse(saved.get('mxu-update-complete')!);
    assert.equal(done.newVersion, 'v1.0.0');
    // 重启时命令行中仍有 --autostart，不能因为更新又运行一次
    assert.equal(done.autoTasksAlreadyRan, true);
  };
  await updater.update();
  assert.equal(now().problem, '');
  assert.deepEqual(steps(), STEPS);
  assert.equal(given('download_file')[0].url, 'https://x/MaaDNA-win-x86_64-v1.0.0.zip');
  assert.equal(given('extract_zip')[0].zipPath, zip('v1.0.0'));
});

test('a task that runs or starts is never interrupted', async () => {
  github(release('v1.0.0'));
  await updater.checkUpdate();
  busy(true);
  await updater.update();
  busy(false);
  appStore.useAppStore.setState({ instanceStarting: { daily: true } });
  await updater.update();
  assert.equal(now().stage, 'waiting');
  assert.deepEqual(steps(), ['download_file']);
  // 已经下载好的版本不会被换掉
  github(release('v1.1.0'));
  await updater.checkUpdate();
  assert.equal(now().release?.version, 'v1.0.0');
  appStore.useAppStore.setState({ instanceStarting: {} });
  await updater.update();
  assert.deepEqual(steps(), STEPS);
});

test('a failed install keeps the package, a damaged package is downloaded again', async () => {
  github(release('v1.0.0'));
  await updater.checkUpdate();
  failing = { apply_full_update: { message: '文件被占用', rolledBack: true } };
  await updater.update();
  assert.match(now().problem, /已恢复到更新前的版本（文件被占用）/);
  assert.equal(updater.isReplacing(), false);
  failing = { extract_zip: { message: '校验失败', corrupt: true } };
  await updater.update();
  assert.match(now().problem, /已损坏/);
  assert.equal(given('download_file').length, 1);
  failing = {};
  await updater.update();
  assert.equal(given('download_file').length, 2);
  assert.equal(steps().at(-1), 'plugin:process|restart');
});

test('a package kept from a failed install is not used for a newer release', async () => {
  github(release('v1.0.0'));
  await updater.checkUpdate();
  failing = { apply_full_update: { message: '文件被占用', rolledBack: true } };
  await updater.update();
  failing = {};
  github(release('v1.1.0'));
  await updater.checkUpdate();
  await updater.update();
  assert.equal(given('extract_zip').at(-1)?.zipPath, zip('v1.1.0'));
});

test('replaced files count as installed even if cleaning up or restarting fails', async () => {
  github(release('v1.0.0'));
  await updater.checkUpdate();
  failing = { 'plugin:process|restart': '无法重启' };
  onInvoke = (name) => {
    // 替换前也会清理一次，那次失败时不能继续
    if (name === 'apply_full_update') failing.cleanup_extract_dir = '文件被占用';
  };
  await updater.update();
  assert.ok(!invoked.some(([name]) => name === 'fallback_update'));
  assert.ok(updater.isReplacing());
  assert.ok(now().problem);
  failing = {};
  await updater.update();
  assert.equal(given('apply_full_update').length, 1);
  assert.equal(given('plugin:process|restart').length, 2);
});

test('a failed download can be tried again', async () => {
  github(release('v1.0.0'));
  await updater.checkUpdate();
  failing = { download_file: '连接中断' };
  updater.useUpdate.setState({ open: false });
  await updater.update();
  assert.match(now().problem, /下载失败/);
  // 下载时可以关闭对话框，失败后要让用户看到原因
  assert.ok(now().open);
  assert.equal(now().stage, undefined);
  failing = {};
  await updater.update();
  assert.equal(steps().at(-1), 'plugin:process|restart');
});

test('the remote client stays closed while files are replaced', async () => {
  remote.useRemoteStore.setState({ target: 'pc' });
  updater.useUpdate.setState({ stage: 'installing' });
  await remote.refreshRemote();
  assert.deepEqual(given('remote_call'), []);
  updater.useUpdate.setState({ stage: undefined });
  // 读取状态时开始安装，不能再重新连接
  onInvoke = () => updater.useUpdate.setState({ stage: 'installing' });
  await remote.refreshRemote();
  assert.equal(given('remote_call').length, 1);
});
