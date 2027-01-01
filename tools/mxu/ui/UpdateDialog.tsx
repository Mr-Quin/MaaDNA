import { Download } from 'lucide-react';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { ReleaseNotes } from '@/components/UpdateInfoCard';
import { useAppStore } from '@/stores/appStore';
import { ICON } from './ui';
import { openReleasePage, update, useUpdate, type UpdateState } from './update';
import { isBusy } from './workflows';

/** 标题栏上的按钮，只在有新版本时显示 */
export function UpdateButton() {
  const { release, stage, percent } = useUpdate();
  if (!release) return null;
  let text = `新版本 ${release.version}`;
  if (stage === 'downloading') text = `正在下载 ${percent}%`;
  if (stage === 'waiting') text = '安装更新';
  return (
    <button
      type="button"
      className="pick accent"
      onClick={() => useUpdate.setState({ open: true })}
    >
      <Download {...ICON} size={14} />
      <span className="cut num">{text}</span>
    </button>
  );
}

/** 对话框中的说明和按钮。没有 action 时按钮不能点击 */
function describe({ release, stage, percent, problem }: UpdateState, now = '', busy: boolean) {
  if (!release?.file)
    return { about: `当前版本为 ${now}。请下载新版本并替换现有程序。`, action: '前往下载' };
  if (stage === 'downloading')
    return {
      about: '下载完成后将自动安装并重启。如果有任务正在运行，需要在任务结束后手动安装。',
      label: `正在下载 ${percent}%`,
    };
  if (stage === 'installed' && problem) return { about: '新版本已安装。', action: '重启' };
  if (stage === 'installing' || stage === 'installed')
    return { about: '安装完成后将自动重启，请勿关闭 MaaDNA。', label: '正在安装' };
  if (stage === 'waiting')
    return busy
      ? { about: '新版本已下载，请在任务结束后安装。', label: '安装并重启' }
      : { about: '新版本已下载，可立即安装。', action: '安装并重启' };
  if (problem) return { about: `当前版本为 ${now}。`, action: '重试' };
  const size = Math.round(release.file.size / 1024 / 1024);
  return {
    about: `当前版本为 ${now}，需要下载 ${size} MB。安装后将自动重启 MaaDNA，设置、清单和运行记录会保留。`,
    action: '更新',
  };
}

export function UpdateDialog() {
  const state = useUpdate();
  const { release, open, stage, problem } = state;
  const now = useAppStore((s) => s.projectInterface?.version);
  useAppStore((s) => s.instanceStarting);
  useAppStore((s) => s.startingElsewhere);
  const busy = useAppStore((s) => s.instances).some(isBusy);
  if (!release || !open) return null;

  const { about, action, label } = describe(state, now, busy);
  const close = () => useUpdate.setState({ open: false });
  return (
    <ConfirmDialog
      open
      title={`MaaDNA ${release.version}`}
      message={about}
      cancelText="关闭"
      confirmText={action ?? label ?? ''}
      confirmDisabled={!action}
      onCancel={() => (stage === 'installing' ? undefined : close())}
      onConfirm={() => {
        if (release.file) return void update();
        openReleasePage();
        close();
      }}
    >
      {(problem || release.notes) && (
        <div className="space-y-3">
          {problem && (
            <p role="alert" className="text-sm text-error">
              {problem}{' '}
              <button type="button" className="text-accent underline" onClick={openReleasePage}>
                前往下载
              </button>
            </p>
          )}
          {release.notes && <ReleaseNotes releaseNote={release.notes} showTitle={false} />}
        </div>
      )}
    </ConfirmDialog>
  );
}
