import { Fragment, useCallback, useState } from 'react';
import clsx from 'clsx';
import { ChevronRight, Monitor } from 'lucide-react';
import { getFrameInterval } from '@/components/FrameRateSelector';
import { useMediaQuery } from '@/hooks/useIsMobile';
import { useObjectUrl } from '@/hooks/useObjectUrl';
import { useScreenshotStream } from '@/hooks/useScreenshotStream';
import { maaService } from '@/services/maaService';
import { useAppStore } from '@/stores/appStore';
import { isTauri } from '@/utils/paths';
import { useGame } from './block';
import { IconButton } from './parts';
import { firstLine } from './progress';
import { useRemoteStore, useStartBlocked } from './remote';
import { clock } from './time';
import { openPanel, useUi } from './ui';
import { isBusy } from './workflows';

const LINES = 100;

function Picture({ id, connected }: { id: string; connected: boolean }) {
  const rate = useAppStore((s) => s.screenshotFrameRate);
  const [frame, setFrame] = useState<Blob | null>(null);
  const [broken, setBroken] = useState(false);
  const url = useObjectUrl(frame);
  const capture = useCallback(() => maaService.getCachedImage(id), [id]);
  const show = useCallback((blob: Blob) => {
    setFrame(blob);
    setBroken(false);
  }, []);
  const fail = useCallback((_: unknown, failures: number) => setBroken(failures > 5), []);
  useScreenshotStream(id, connected, getFrameInterval(rate), capture, show, fail);

  return (
    <div className="pic">
      {connected && url && !broken ? (
        <img src={url} alt="游戏画面" />
      ) : broken ? (
        '无法读取画面'
      ) : connected ? (
        '正在读取画面'
      ) : (
        '开始运行后显示画面'
      )}
    </div>
  );
}

export function DevicePanel() {
  const { instances, activeInstanceId, instanceConnectionStatus, instanceLogs } = useAppStore();
  const deviceOpen = useUi((s) => s.deviceOpen);
  const beside = useUi((s) => Boolean(s.panel));
  const wide = useMediaQuery('(min-width: 1280px)');
  const { target, link } = useRemoteStore();
  const blocked = useStartBlocked();
  const gameOpen = useGame((s) => s.open);

  const id = instances.find(isBusy)?.id ?? activeInstanceId ?? '';
  const connected = instanceConnectionStatus[id] === 'Connected';
  const covered = beside && !wide;
  const dot = blocked ? (link.state === 'failed' ? 'bad' : 'warn') : connected ? 'ok' : '';

  if (!deviceOpen || covered)
    return (
      <aside className="panel strip" aria-label="设备状态">
        <IconButton
          icon={Monitor}
          label="展开设备状态"
          onClick={() => {
            if (covered) openPanel(undefined);
            useUi.setState({ deviceOpen: true });
          }}
        />
        <i className={clsx('dot', dot)} />
        <span className="v">设备状态</span>
      </aside>
    );

  const logs = (instanceLogs[id] ?? [])
    .filter((entry) => entry.type !== 'agent')
    .slice(-LINES)
    .reverse();
  const tones: Record<string, string> = { error: 'bad', warning: 'warn', success: 'ok' };
  const rows = [
    ...(isTauri() ? [['电脑', blocked && !target ? '未选择' : '本机']] : []),
    ['游戏', gameOpen === undefined ? '未知' : gameOpen ? '已打开' : '未打开'],
    ['画面', connected ? '已连接' : '未连接'],
  ];
  return (
    <aside className="panel dev" aria-label="设备状态">
      <header>
        <h2 className="grow">设备状态</h2>
        <IconButton
          icon={ChevronRight}
          label="收起设备状态"
          onClick={() => useUi.setState({ deviceOpen: false })}
        />
      </header>
      <div>
        <Picture key={id} id={id} connected={connected} />
        {rows.map(([name, value]) => (
          <div key={name} className="kv">
            <span className="dim">{name}</span>
            <span className="cut">{value}</span>
          </div>
        ))}
        <div className="sect wide">
          <h2>最近动态</h2>
          {logs.length ? (
            <div className="log">
              {logs.map((entry) => (
                <Fragment key={entry.id}>
                  <span className="dim num">{clock(entry.timestamp)}</span>
                  <span className={tones[entry.type]}>{firstLine(entry.message)}</span>
                </Fragment>
              ))}
            </div>
          ) : (
            <p className="s dim">运行后，这里会显示进度。</p>
          )}
        </div>
      </div>
    </aside>
  );
}
