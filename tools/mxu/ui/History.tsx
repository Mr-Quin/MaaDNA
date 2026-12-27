import { useEffect } from 'react';
import { RunHistoryDetail } from '@/components/RunHistoryView';
import { useAppStore } from '@/stores/appStore';
import { PageHead } from './parts';
import { resultText } from './progress';
import { loadRecords, useRun } from './run';
import { duration, moment } from './time';
import { useUi } from './ui';

export function HistoryPage() {
  const instances = useAppStore((s) => s.instances);
  const records = useRun((s) => s.records);
  const chosen = useUi((s) => s.record);
  const ids = instances.map((i) => i.id).join('\n');
  useEffect(() => {
    for (const id of ids.split('\n').filter(Boolean)) void loadRecords(id);
  }, [ids]);

  const opened = chosen && records[chosen.instanceId]?.find((r) => r.id === chosen.id);
  if (opened) {
    const name = instances.find((i) => i.id === chosen.instanceId)?.name;
    return (
      <main className="main tall">
        <PageHead title={name ? `「${name}」的运行记录` : '运行记录'} />
        <div className="fill" style={{ padding: 16 }}>
          <RunHistoryDetail
            key={opened.id}
            record={opened}
            onBack={() => useUi.setState({ record: undefined })}
          />
        </div>
      </main>
    );
  }

  const list = instances
    .flatMap(({ id, name }) => (records[id] ?? []).map((record) => ({ id, name, record })))
    .sort((a, b) => b.record.startedAt.localeCompare(a.record.startedAt));
  return (
    <main className="main">
      <PageHead title="运行记录" about="每个工作流保留最近 50 次运行。" />
      <div className="pg">
        {list.length ? (
          <div className="list">
            {list.map(({ id, name, record }) => {
              const { text, tone } = resultText(record);
              const [began, ended] = [record.startedAt, record.endedAt].map((at) => new Date(at));
              return (
                <button
                  key={record.id}
                  type="button"
                  className="item"
                  onClick={() => useUi.setState({ record: { instanceId: id, id: record.id } })}
                >
                  <span className="num dim when">{moment(began)}</span>
                  <b className="grow cut">{name}</b>
                  <span className="num dim">{duration(ended.getTime() - began.getTime())}</span>
                  <span className={tone || 'dim'}>{text}</span>
                </button>
              );
            })}
          </div>
        ) : (
          <p className="dim">还没有运行过。</p>
        )}
      </div>
    </main>
  );
}
