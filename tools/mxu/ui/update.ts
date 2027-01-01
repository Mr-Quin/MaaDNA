import { invoke } from '@tauri-apps/api/core';
import { openUrl } from '@tauri-apps/plugin-opener';
import { exists } from '@tauri-apps/plugin-fs';
import semver from 'semver';
import { create } from 'zustand';
import i18n from '@/i18n';
import {
  downloadUpdate,
  ensureCurrentExeExists,
  getUpdateSavePath,
  installUpdate,
  restartApp,
  saveUpdateCompleteInfo,
  UpdateInstallError,
} from '@/services/updateService';
import { useAppStore } from '@/stores/appStore';
import { isTauri } from '@/utils/paths';
import { loggers } from '@/utils/logger';
import { isBusy } from './workflows';

interface Release {
  version: string;
  notes: string;
  /** 发布页 */
  page: string;
  /** 能在程序里安装的安装包。没有时只能自己下载 */
  file?: { name: string; url: string; size: number };
}

export interface UpdateState {
  release?: Release;
  /** 正在显示更新对话框 */
  open: boolean;
  /** waiting 表示已经下载好，要等任务结束 */
  stage?: 'downloading' | 'waiting' | 'installing' | 'installed';
  /** 已经下载的百分比 */
  percent: number;
  problem: string;
}

export const useUpdate = create<UpdateState>(() => ({ open: false, percent: 0, problem: '' }));

const { getState: get, setState: set } = useUpdate;
const app = () => useAppStore.getState();

/** 正在替换程序文件，或者换好了还没有重新启动。这时不能运行任务 */
export const isReplacing = ({ stage } = get()) => stage === 'installing' || stage === 'installed';

const anyBusy = () => app().instances.some(isBusy);

interface Answer {
  tag_name: string;
  body: string | null;
  html_url: string;
  assets: { name: string; browser_download_url: string; size: number }[];
}

/** 比现在新的版本。没有时是空的 */
export async function findRelease(): Promise<Release | undefined> {
  const { name, version = '', github = '' } = app().projectInterface ?? {};
  const repo = new URL(github).pathname;
  const response = await fetch(`https://api.github.com/repos${repo}/releases/latest`);
  // 还没有发布过版本
  if (response.status === 404) return undefined;
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const { tag_name: tag, body, html_url: page, assets }: Answer = await response.json();
  if (!semver.valid(tag) || !semver.valid(version) || !semver.gt(tag, version)) return undefined;
  // Mac 上的程序有签名，不能替换里面的文件
  const wanted = app().backendOS === 'windows' ? `${name}-win-x86_64-${tag}.zip` : '';
  const file = assets.find((asset) => asset.name === wanted);
  return {
    version: tag,
    notes: body ?? '',
    page,
    file: file && { name: file.name, url: file.browser_download_url, size: file.size },
  };
}

/** 返回有没有新版本 */
export async function checkUpdate() {
  // 已经开始更新时不能换成另一个版本
  if (get().stage) return true;
  const release = await findRelease();
  if (!get().stage) set({ release, problem: '' });
  return Boolean(release);
}

const EVERY = 12 * 60 * 60 * 1000;

/** 打开程序时检查一次。在托盘中可能开着很多天，所以还要定时检查 */
export function watchUpdates() {
  if (!isTauri()) return;
  const check = () => void checkUpdate().catch((e) => loggers.ui.warn('检查更新失败:', e));
  check();
  const timer = setInterval(check, EVERY);
  return () => clearInterval(timer);
}

const explain = (error: unknown) => {
  if (error instanceof UpdateInstallError)
    return i18n.t(`mirrorChyan.installErrors.${error.code}`, { detail: error.detail });
  return error instanceof Error ? error.message : String(error);
};

/** 下载完成后才会使用这个文件名，所以文件存在时不用重新下载 */
async function download({ url, name, size }: NonNullable<Release['file']>) {
  const savePath = await getUpdateSavePath(name);
  if (await exists(savePath)) return savePath;
  const done = await downloadUpdate({
    url,
    savePath,
    totalSize: size,
    onProgress: ({ progress }) => set({ percent: Math.floor(progress) }),
  });
  if (!done.success) throw new Error('下载失败，请检查网络后重试。');
  return done.actualSavePath;
}

async function restart({ version, notes }: Release) {
  await ensureCurrentExeExists();
  saveUpdateCompleteInfo({
    previousVersion: app().projectInterface?.version ?? '',
    newVersion: version,
    releaseNote: notes,
    timestamp: Date.now(),
    // 重启后命令行中仍有 --autostart，不能因为更新又运行一次
    autoTasksAlreadyRan: true,
  });
  await restartApp();
}

/** 下载并安装，然后重新启动。有任务在运行时，下载好以后先等着。失败后再次调用会接着做没做完的 */
export async function update() {
  const { release, stage } = get();
  if (!release?.file || stage === 'downloading' || stage === 'installing') return;
  set({ problem: '' });
  try {
    if (stage === 'installed') return await restart(release);
    set({ stage: 'downloading', percent: 0 });
    const zipPath = await download(release.file);
    if (anyBusy()) return set({ stage: 'waiting' });
    set({ stage: 'installing', open: true });
    // 远程控制的后台程序会占用程序文件夹
    await invoke('remote_close');
    const { basePath, dataPath, projectInterface } = app();
    await installUpdate({
      zipPath,
      targetDir: basePath,
      dataPath,
      newVersion: release.version,
      projectName: projectInterface?.name,
    });
    set({ stage: 'installed' });
    await restart(release);
  } catch (error) {
    loggers.ui.error('更新失败:', error);
    set(({ stage }) => ({
      problem: explain(error),
      open: true,
      stage: stage === 'installed' ? stage : undefined,
    }));
  }
}

export const openReleasePage = () => void openUrl(get().release?.page ?? '');
