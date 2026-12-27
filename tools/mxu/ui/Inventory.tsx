import { useEffect, useState } from 'react';
import { localFileExists, readLocalTextFile } from '@/services/contentResolver';
import { useAppStore } from '@/stores/appStore';
import { loggers } from '@/utils/logger';
import { useBlock } from './block';
import { PageHead } from './parts';
import { engine } from './run';
import { LIST_GROUP } from './jobs';
import { moment } from './time';
import { openWorkflow } from './ui';

const PAGE = 'inventory/inventory.html';

export function InventoryPage() {
  const theme = useAppStore((s) => s.theme);
  const running = useAppStore((s) => s.instances.some((i) => i.isRunning));
  const lists = useAppStore((s) => s.instances.find((i) => i.origin?.preset === LIST_GROUP));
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
  const update = () => {
    if (!lists) return;
    openWorkflow(lists.id);
    void engine.start(lists);
  };
  const scheme = theme === 'system' ? 'light dark' : theme;
  return (
    <main className="main tall">
      <PageHead title="持有清单" about={read ? `${moment(new Date(read * 1000))} 更新` : undefined}>
        {block && <span className="s dim">{block.text}</span>}
        <button
          type="button"
          className="go"
          disabled={!lists || Boolean(block) || lists.isRunning}
          onClick={update}
        >
          更新清单
        </button>
      </PageHead>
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
