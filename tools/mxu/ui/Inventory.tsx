import { useEffect, useState } from 'react';
import { localFileExists, readLocalTextFile } from '@/services/contentResolver';
import { ChevronDown, Square } from 'lucide-react';
import { ContextMenu, useContextMenu } from '@/components/ContextMenu';
import { useAppStore } from '@/stores/appStore';
import type { Instance } from '@/types/interface';
import { loggers } from '@/utils/logger';
import { useBlock } from './block';
import { PageHead } from './parts';
import { progressOf, reasonOf, stateOf } from './progress';
import { engine, useRun } from './run';
import { nameOf } from './steps';
import { duration, moment, useNow } from './time';
import { ICON } from './ui';
import { isBusy } from './workflows';
import { Result } from './Workflow';

const PAGE = 'inventory/inventory.html';

/** 更新到哪里了，或者上一次更新的结果 */
function Progress({ lists }: { lists: Instance }) {
  const statuses = useAppStore((s) => s.instanceTaskRunStatus[lists.id]);
  const { since, failed, records, shown } = useRun();
  const now = useNow(lists.isRunning);
  const record = records[lists.id]?.find((r) => r.id === shown[lists.id]);

  if (isBusy(lists)) {
    const { steps, at } = progressOf(lists, statuses);
    const began = since[lists.id];
    return (
      <p className="note s" role="status">
        {lists.isRunning && steps[at]
          ? `第 ${at + 1} 步，共 ${steps.length} 步：${nameOf(steps[at])}`
          : '正在准备'}
        {lists.isRunning && began && (
          <span className="dim num">，已用时 {duration(now - began)}</span>
        )}
      </p>
    );
  }
  if (failed?.id === lists.id)
    return (
      <p className="note s bad" role="alert">
        未能开始更新：{failed.text}
      </p>
    );
  if (!record) return null;
  const broken = lists.selectedTasks.filter(
    (step) => stateOf(step, false, undefined, record) === 'failed',
  );
  return (
    <div className="note s">
      <Result instance={lists} record={record} />
      {broken.map((step) => (
        <p key={step.id} className="bad">
          {nameOf(step)}：{reasonOf(record, step.id).text}
        </p>
      ))}
    </div>
  );
}

export function InventoryPage() {
  const theme = useAppStore((s) => s.theme);
  const running = useAppStore((s) => s.instances.some((i) => i.isRunning));
  const lists = useAppStore((s) => s.instances.find((i) => i.origin?.lists));
  useAppStore((s) => s.instanceStarting);
  useAppStore((s) => s.startingElsewhere);
  const stopping = useRun((s) => s.stopping);
  const { state: menu, showAt, hide } = useContextMenu();
  const block = useBlock(lists?.id);
  const [page, setPage] = useState<string>();
  const [note, setNote] = useState('正在读取持有清单…');

  // 任务结束后清单可能更新了，重新读取
  useEffect(() => {
    let active = true;
    const load = async () => {
      if (!(await localFileExists(PAGE)))
        return setNote('还没有持有清单。点击「更新清单」后，程序会在游戏中读取，不会购买或铸造。');
      const html = await readLocalTextFile(PAGE);
      if (active) setPage(html);
    };
    load().catch((e) => {
      loggers.ui.error('读取持有清单失败:', e);
      if (active) setNote('读取持有清单失败。请重新更新清单。');
    });
    return () => {
      active = false;
    };
  }, [running]);

  const read = Number(/data-read="(\d+)"/.exec(page ?? '')?.[1]);
  const busy = lists && isBusy(lists);
  const update = (singleTaskId?: string) => lists && void engine.start(lists, { singleTaskId });
  const scheme = theme === 'system' ? 'light dark' : theme;
  return (
    <main className="main tall">
      <PageHead title="持有清单" about={read ? `${moment(new Date(read * 1000))} 更新` : undefined}>
        {block && <span className="s dim">{block.text}</span>}
        {busy ? (
          <button
            type="button"
            className="go stop"
            disabled={stopping}
            onClick={() => void engine.stop(lists.id)}
          >
            <Square {...ICON} />
            {stopping ? '正在停止' : '停止更新'}
          </button>
        ) : (
          <span className="split">
            <button
              type="button"
              className="go"
              title="更新全部清单，约需 35 分钟"
              disabled={!lists || Boolean(block)}
              onClick={() => update()}
            >
              更新清单
            </button>
            <button
              type="button"
              className="go"
              title="只更新一项"
              aria-label="只更新一项"
              aria-haspopup="menu"
              disabled={!lists || Boolean(block)}
              onClick={(e) => {
                const { right, bottom } = e.currentTarget.getBoundingClientRect();
                showAt(
                  { x: right - 190, y: bottom + 4 },
                  lists!.selectedTasks.map((step) => ({
                    id: step.id,
                    label: nameOf(step),
                    onClick: () => update(step.id),
                  })),
                );
              }}
            >
              <ChevronDown {...ICON} />
            </button>
          </span>
        )}
      </PageHead>
      {menu.isOpen && <ContextMenu items={menu.items} position={menu.position} onClose={hide} />}
      {lists && <Progress lists={lists} />}
      {page ? (
        <iframe
          title="持有清单"
          sandbox="allow-scripts"
          srcDoc={page.replace('<html ', `<html data-app style="color-scheme:${scheme}" `)}
        />
      ) : (
        <p className="pg dim">{note}</p>
      )}
    </main>
  );
}
