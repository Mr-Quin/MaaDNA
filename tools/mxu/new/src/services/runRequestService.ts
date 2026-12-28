import { toast } from 'sonner';
import { flushSaveConfig, useAppStore } from '@/stores/appStore';
import { apiPost } from '@/utils/backendApi';
import { maaService } from './maaService';
import { configSnapshotChanged, readConfigSnapshot } from './configService';

/** 与 run_requests.rs 中的 RunRequest 对应 */
export interface RunRequest {
  id: number;
  instanceId: string;
  instanceName: string;
  stop: boolean;
  startFromTaskId: string | null;
  singleTaskId: string | null;
}

/** 各实例停止过几次。保存配置时要求停止的，就不再请求启动 */
const stops = new Map<string, number>();

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** 网页端：先保存配置，再请运行 MXU 的电脑启动或停止任务。之后断开也不影响启动。 */
export async function requestRun(
  instanceId: string,
  what: Partial<Pick<RunRequest, 'stop' | 'startFromTaskId' | 'singleTaskId'>> = {},
): Promise<boolean> {
  const stopped = stops.get(instanceId) ?? 0;
  if (what.stop) {
    stops.set(instanceId, stopped + 1);
  } else {
    // 配置刚在别处改过时要先重新读入，读入前不能保存
    for (const end = Date.now() + 5_000; Date.now() < end; await sleep(100))
      if (useAppStore.getState().configPersistenceReady) break;
    if (!(await flushSaveConfig())) {
      toast.error('无法保存设置，任务未启动。请重试。');
      return false;
    }
    if ((stops.get(instanceId) ?? 0) !== stopped) return false;
  }
  const { stop, startFromTaskId, singleTaskId } = what;
  const answer = await apiPost<{ done: boolean }>(`/maa/instances/${instanceId}/request`, {
    stop,
    startFromTaskId,
    singleTaskId,
  });
  const states = await maaService.getAllStates();
  if (states) useAppStore.getState().restoreBackendStates(states);
  return answer.done;
}

/** 主窗口：等到读入了网页端刚保存的配置。 */
export async function waitForSavedConfig(): Promise<void> {
  for (const end = Date.now() + 15_000; Date.now() < end; ) {
    if (
      useAppStore.getState().configPersistenceReady &&
      !configSnapshotChanged(await readConfigSnapshot())
    )
      return;
    await sleep(200);
  }
  throw new Error('未能及时读入刚保存的设置，请重试');
}
