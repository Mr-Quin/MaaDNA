import { useEffect, useRef, useState } from 'react';
import clsx from 'clsx';
import { ArrowLeft, Check, ChevronDown, ChevronRight, ImageOff, Minus, X } from 'lucide-react';
import { readLocalFileBase64 } from '@/services/contentResolver';
import type { RunHistoryRecord, RunHistoryTask } from '@/services/runHistoryService';
import { IconButton } from './parts';
import { LOOKS, pastResult, resultLabel } from './look';
import { resultText } from './progress';
import { clock, duration, moment } from './time';
import {
  folderOf,
  inOrder,
  loadIndex,
  loadTrace,
  logLines,
  type Line,
  type TraceEntry,
} from './traces';
import { ICON, useUi } from './ui';

/** 「没有合适的委托，用时 1 分」 */
function noteOf(task: RunHistoryTask) {
  const { status, taskName = '', startedAt, endedAt } = task;
  const result = pastResult(task);
  const look = LOOKS[status] ?? 'passed';
  const took = startedAt && endedAt && Date.parse(endedAt) - Date.parse(startedAt);
  return [
    look === 'done' && (!result || result === 'done') ? '' : resultLabel(taskName, result, look),
    took ? `用时 ${duration(took)}` : '',
  ]
    .filter(Boolean)
    .join('，');
}

/** 滚动到附近时才读取，一个任务可能有几百张截图 */
function Picture({ path, text }: { path: string; text: string }) {
  const box = useRef<HTMLButtonElement>(null);
  const [source, setSource] = useState<string | null>();
  const [large, setLarge] = useState(false);
  useEffect(() => {
    let gone = false;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        observer.disconnect();
        readLocalFileBase64(path).then(
          (data) => gone || setSource(`data:image/jpeg;base64,${data}`),
          () => gone || setSource(null),
        );
      },
      { root: box.current?.closest('.main'), rootMargin: '400px' },
    );
    if (box.current) observer.observe(box.current);
    return () => {
      gone = true;
      observer.disconnect();
    };
  }, [path]);
  return (
    <button
      ref={box}
      type="button"
      className={clsx('shot', large && 'large')}
      title={source ? (large ? '缩小' : '放大') : undefined}
      aria-expanded={large}
      disabled={!source}
      onClick={() => setLarge(!large)}
    >
      {source && <img src={source} alt={text ? `「${text}」时的画面` : '当时的画面'} />}
      {source === null && <ImageOff {...ICON} />}
    </button>
  );
}

function Lines({ lines }: { lines: Line[] }) {
  return (
    <ol className="lines">
      {lines.map(({ at, text, bad, picture }, i) => (
        <li key={i}>
          <time className="num dim">
            {at && `${clock(at)}:${String(at.getSeconds()).padStart(2, '0')}`}
          </time>
          <span className={clsx('grow', bad && 'bad')}>{text}</span>
          {picture && <Picture path={picture} text={text} />}
        </li>
      ))}
    </ol>
  );
}

function Section({
  title,
  icon,
  note,
  initial,
  children,
}: {
  title: string;
  icon?: React.ReactNode;
  note?: string;
  initial: boolean;
  children?: React.ReactNode;
}) {
  const [open, setOpen] = useState(initial);
  const Arrow = open ? ChevronDown : ChevronRight;
  return (
    <section className="part">
      <button
        type="button"
        className="row"
        aria-expanded={open}
        disabled={!children}
        onClick={() => setOpen(!open)}
      >
        {icon}
        <b className="grow cut">{title}</b>
        {note && <span className="s dim">{note}</span>}
        {children && <Arrow {...ICON} />}
      </button>
      {open && children}
    </section>
  );
}

function StepLines({
  record,
  task,
  index,
}: {
  record: RunHistoryRecord;
  task: RunHistoryTask;
  index: TraceEntry[];
}) {
  const folder = folderOf(index, record, task);
  const [traced, setTraced] = useState<Line[] | null>();
  useEffect(() => {
    let gone = false;
    void (folder ? loadTrace(folder) : Promise.resolve(undefined)).then(
      (lines) => gone || setTraced(lines ?? null),
    );
    return () => {
      gone = true;
    };
  }, [folder]);
  if (traced === undefined) return <p className="s dim">正在读取</p>;
  const said = logLines(record, (id) => id === task.maaTaskId, Boolean(traced));
  return (
    <>
      {!traced && <p className="s dim">没有这个步骤的截图，可能尚未保存或已被清理。</p>}
      <Lines lines={inOrder([...(traced ?? []), ...said])} />
    </>
  );
}

const ICONS = {
  succeeded: <Check {...ICON} className="ok" />,
  failed: <X {...ICON} className="bad" />,
};

/** 一次运行的详细记录：每个步骤做了什么，以及当时的画面 */
export function RecordPage({ name, record }: { name: string; record: RunHistoryRecord }) {
  const [index, setIndex] = useState<TraceEntry[]>();
  useEffect(() => {
    void loadIndex().then(setIndex);
  }, []);
  const { text, tone } = resultText(record);
  const [began, ended] = [record.startedAt, record.endedAt].map((at) => new Date(at));
  const others = logLines(record, (id) => id === undefined);
  return (
    <main className="main">
      <div className="head sticky">
        <div className="row">
          <IconButton
            icon={ArrowLeft}
            label="返回运行记录"
            onClick={() => useUi.setState({ record: undefined })}
          />
          <h1 className="grow cut">{name}</h1>
        </div>
        <p className="s dim">
          <span className={tone}>{text}</span>
          <span className="num">
            ，{moment(began)} 开始，用时 {duration(ended.getTime() - began.getTime())}
          </span>
          。截图可能包含角色名称和聊天内容，分享前请先检查。
        </p>
      </div>
      <div className="pg parts">
        {index &&
          record.tasks.map((task) => (
            <Section
              key={task.stepId ?? task.maaTaskId}
              title={task.name}
              icon={ICONS[task.status as keyof typeof ICONS] ?? <Minus {...ICON} className="dim" />}
              note={noteOf(task)}
              initial={task.status === 'failed' || record.tasks.length === 1}
            >
              {task.maaTaskId !== undefined && task.status !== 'pending' && (
                <StepLines record={record} task={task} index={index} />
              )}
            </Section>
          ))}
        {others.length > 0 && (
          <Section title="其他消息" initial={!record.tasks.length}>
            <Lines lines={others} />
          </Section>
        )}
      </div>
    </main>
  );
}
