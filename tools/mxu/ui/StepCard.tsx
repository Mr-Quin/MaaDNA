import { useEffect, useRef, useState } from 'react';
import clsx from 'clsx';
import { AlertCircle, Check, GripVertical, Minus, SkipForward, Trash2, Undo2 } from 'lucide-react';
import type { RunHistoryRecord } from '@/services/runHistoryService';
import { useAppStore } from '@/stores/appStore';
import type { Instance, SelectedTask } from '@/types/interface';
import { fraction, remaining, usual } from './estimate';
import { IconButton, Switch } from './parts';
import { lookOf, pastResult, progressText, resultLabel, type Look } from './look';
import { firstLine, lastSaid, reasonOf } from './progress';
import { abortStep, skipStep, useRun, type StepRun } from './run';
import { aboutOf, isEndless, jobOf, nameOf, pairsOf, shutNeed, useManual, usesOf } from './steps';
import { about, clock, duration, hostNow, ticking, toLocal, useNow } from './time';
import { ICON, openPanel, openRecord, useUi } from './ui';
import { removeStep, toggleStep } from './workflows';

const TONES: Partial<Record<Look, string>> = {
  done: 'ok',
  failed: 'bad',
  running: 'accent',
};

/** 名称在上，内容在下，多张卡片的同一列对齐 */
function Settings({ step }: { step: SelectedTask }) {
  const pairs = pairsOf(step);
  if (!pairs.length) return <p className="s dim">{aboutOf(step.taskName)}</p>;
  return (
    <dl className="sets">
      {pairs.map(({ label, value, missing }) => (
        <div key={label} title={`${label} ${value}`}>
          <dt>{label}</dt>
          <dd className={clsx(missing && 'warn')}>{value || '开启'}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Meter({ part, label }: { part?: number; label: string }) {
  return (
    <div
      className={clsx('meter', part === undefined && 'unknown')}
      role="progressbar"
      aria-label={label}
      aria-valuenow={part === undefined ? undefined : Math.round(part * 100)}
    >
      <i style={part === undefined ? undefined : { width: `${part * 100}%` }} />
    </div>
  );
}

/** 正在运行的步骤：进度、时间和最新的一条消息 */
function Going({ instance, run, usually }: { instance: Instance; run: StepRun; usually?: number }) {
  const now = useNow(true);
  const logs = useAppStore((s) => s.instanceLogs[instance.id]);
  const said = logs?.filter((entry) => entry.type === 'focus').slice(-1)[0]?.message;
  const left = remaining(run, usually, now);
  const until = run.progress?.until;
  return (
    <div className="going">
      <Meter part={fraction(run.progress)} label="步骤进度" />
      <p className="row s num">
        <span className="grow">
          {until && until > now
            ? `等待中，${clock(toLocal(until))} 继续`
            : progressText(run.progress) || '正在运行'}
        </span>
        {run.began && <span>已用时 {ticking(now - run.began)}</span>}
        {left !== undefined && <span className="dim">剩余{about(left)}</span>}
      </p>
      {said && <p className="s dim cut">{firstLine(said)}</p>}
    </div>
  );
}

/** 中止会丢失进度的步骤要先确认 */
function Abort({
  instance,
  step,
  next,
  until,
  aborting,
}: {
  instance: Instance;
  step: SelectedTask;
  next?: string;
  /** 在大世界等待到什么时候，这时没有进度可以丢失 */
  until?: number | null;
  aborting: boolean;
}) {
  const [asking, setAsking] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const cancelled = useRef(false);
  useEffect(() => {
    if (!asking && cancelled.current) button.current?.focus();
    cancelled.current = asking;
  }, [asking]);
  const then = next ? `运行「${next}」` : '继续后面的步骤';
  if (aborting) return <p className="s warn">正在中止，随后{then}</p>;
  const abort = () => {
    setAsking(false);
    void abortStep(instance.id, step.id);
  };
  if (!asking)
    return (
      <div className="row">
        <button
          ref={button}
          type="button"
          className="chip"
          title={`中止此步骤，然后${then}`}
          onClick={(e) => {
            e.stopPropagation();
            if (jobOf(step.taskName).leaves && !(until && until > hostNow())) setAsking(true);
            else abort();
          }}
        >
          <SkipForward {...ICON} />
          中止并继续下一步
        </button>
      </div>
    );
  return (
    <div
      className="row wrap ask"
      role="alertdialog"
      aria-label="中止此步骤"
      onKeyDown={(e) => {
        if (e.key !== 'Escape') return;
        e.preventDefault();
        setAsking(false);
      }}
    >
      <span className="s grow">中止后将退出当前玩法，未结算的奖励会丢失。随后{then}。</span>
      <button
        type="button"
        className="chip danger"
        onClick={(e) => {
          e.stopPropagation();
          abort();
        }}
      >
        中止
      </button>
      <button
        type="button"
        className="chip"
        autoFocus
        onClick={(e) => {
          e.stopPropagation();
          setAsking(false);
        }}
      >
        取消
      </button>
    </div>
  );
}

export function StepCard({
  instance,
  step,
  number,
  run,
  record,
  next,
  more,
  locked,
  dragged,
  onDrag,
}: {
  instance: Instance;
  step: SelectedTask;
  number: number;
  /** 正在运行时这个步骤的情况 */
  run?: StepRun;
  /** 要显示结果的记录 */
  record?: RunHistoryRecord;
  /** 接下来的步骤的名称。要看结果才能决定时没有 */
  next?: string;
  /** 后面还有要运行的步骤。没有时中止与停止相同 */
  more: boolean;
  locked: boolean;
  dragged: boolean;
  onDrag: (id?: string) => void;
}) {
  const panel = useUi((s) => s.panel);
  const records = useRun((s) => s.records[instance.id]);
  const aborting = useAppStore((s) => s.instanceRun[instance.id]?.aborting === step.id);
  const uses = usesOf(step, useManual());
  const box = useRef<HTMLDivElement>(null);
  const selected = panel?.kind === 'step' && panel.id === step.id;
  const name = nameOf(step);

  const past = record?.tasks.find((task) => task.stepId === step.id);
  const look = lookOf(run, past);
  const usually = isEndless(step) ? undefined : usual(records ?? [], step);
  const reason = look === 'failed' && record ? reasonOf(record, step.id) : undefined;
  const said = look === 'done' && record ? lastSaid(record, step.id) : '';
  const waiting = look === 'waiting';
  const skipping = waiting && Boolean(run?.skip);
  const ended = look && !waiting && look !== 'running';
  const [began, over] = run
    ? [run.began, run.ended]
    : [past?.startedAt, past?.endedAt].map((at) => (at ? Date.parse(at) : null));
  const took = ended && began && over ? over - began : undefined;

  const misplaced =
    jobOf(step.taskName).first && instance.selectedTasks.find((s) => s.enabled) !== step;
  const warning =
    step.enabled &&
    !look &&
    (misplaced
      ? '此步骤需要提前进入指定界面，请移到第一步'
      : shutNeed(step, instance.selectedTasks) ||
        (isEndless(step) && '此步骤可能一直运行，后面的步骤可能不会运行'));

  useEffect(() => {
    if (look === 'running') box.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }, [look]);

  const pick = () => openPanel(selected ? undefined : { kind: 'step', id: step.id });
  const icon =
    look === 'done' ? (
      <Check {...ICON} />
    ) : look === 'failed' ? (
      <AlertCircle {...ICON} />
    ) : ended ? (
      <Minus {...ICON} />
    ) : step.enabled ? (
      number
    ) : null;

  return (
    <div
      ref={box}
      data-step={step.id}
      className={clsx(
        'st',
        look,
        ((!step.enabled && !look) || skipping) && 'off',
        selected && 'sel',
        dragged && 'dragged',
      )}
      draggable={!locked}
      onDragStart={(e) => {
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', '');
        onDrag(step.id);
      }}
      onDragEnd={() => onDrag()}
    >
      <span className="n num">
        <span>{icon}</span>
        {!locked && <GripVertical {...ICON} className="grip" />}
      </span>
      <div className="card" onClick={pick}>
        <div className="row">
          <button
            type="button"
            className="t cut"
            aria-pressed={selected}
            onClick={(e) => {
              e.stopPropagation();
              pick();
            }}
          >
            {name}
          </button>
          {uses.length > 0 && step.enabled && !look && (
            <span className="tag warn">
              消耗{uses[0]}
              {uses.length > 1 && '等'}
            </span>
          )}
          <span className="grow" />
          {!locked && (
            <IconButton
              className="quiet"
              icon={Trash2}
              label={`删除${name}`}
              onClick={() => removeStep(instance.id, step.id)}
            />
          )}
          {ended && (
            <span className={clsx('s', TONES[look] ?? 'dim')}>
              {resultLabel(step.taskName, run ? run.result : past && pastResult(past), look)}
            </span>
          )}
          {took !== undefined && <span className="s dim num">用时 {duration(took)}</span>}
          {skipping && <span className="s dim">将跳过</span>}
          {step.enabled && !ended && !skipping && look !== 'running' && usually !== undefined && (
            <span className="s dim num" title="按最近几次运行估计">
              {about(usually)}
            </span>
          )}
          {waiting && run && (
            <button
              type="button"
              className="chip"
              aria-label={skipping ? `取消跳过${name}` : `跳过${name}`}
              onClick={(e) => {
                e.stopPropagation();
                void skipStep(instance.id, step.id, !skipping);
              }}
            >
              {skipping ? <Undo2 {...ICON} /> : <SkipForward {...ICON} />}
              {skipping ? '取消跳过' : '跳过'}
            </button>
          )}
          {!locked && (
            <Switch
              on={step.enabled}
              label={`${step.enabled ? '关闭' : '开启'}${name}`}
              onChange={() => toggleStep(instance.id, step.id)}
            />
          )}
        </div>
        {look === 'running' && run && (
          <>
            <Going instance={instance} run={run} usually={usually} />
            {run.abortable && more && (
              <Abort
                instance={instance}
                step={step}
                next={next}
                until={run.progress?.until}
                aborting={aborting}
              />
            )}
          </>
        )}
        {reason?.text && <p className="s bad">{reason.text}</p>}
        {said && <p className="s">{said}</p>}
        {!run && !reason?.text && !said && step.enabled && <Settings step={step} />}
        {record && look === 'failed' && (
          <p className="s">
            <button
              type="button"
              className="link"
              onClick={(e) => {
                e.stopPropagation();
                openRecord(instance.id, record.id);
              }}
            >
              {reason?.pictured ? '查看当时画面' : '查看记录'}
            </button>
          </p>
        )}
        {warning && <p className="s warn">{warning}</p>}
      </div>
    </div>
  );
}
