import { useEffect, useRef, useState } from 'react';
import clsx from 'clsx';
import { AlertCircle, Check, Play, Plus, Square, Trash2 } from 'lucide-react';
import type { RunHistoryRecord } from '@/services/runHistoryService';
import { useAppStore } from '@/stores/appStore';
import type { Instance, SelectedTask } from '@/types/interface';
import { AddPanel } from './AddPanel';
import { unready, useBlock, useGame, type Block } from './block';
import { DevicePanel } from './DevicePanel';
import { IconButton, Switch } from './parts';
import { progressOf, reasonOf, resultText, stateOf, type StepState } from './progress';
import { engine, hideResult, loadRecords, useRun } from './run';
import { StartPanel } from './StartPanel';
import { StepPanel } from './StepPanel';
import { aboutOf, isEndless, jobOf, nameOf, pairsOf, useManual, usesOf } from './steps';
import { activePolicy, duration, scheduleText, useNow } from './time';
import { ICON, openPanel, openRecord, useUi } from './ui';
import {
  isBusy,
  isChanged,
  labelOf,
  moveStep,
  removeStep,
  removeWorkflow,
  restorePreset,
  toggleStep,
} from './workflows';

const SHOWN = 4;
const LABELS = { done: '已完成', failed: '失败', running: '运行中', waiting: '等待中' };
const COLOURS = { done: 'ok', failed: 'bad', running: 'accent', waiting: 'dim' };

const lasted = (record: RunHistoryRecord) =>
  duration(new Date(record.endedAt).getTime() - new Date(record.startedAt).getTime());

function Title({ instance, busy }: { instance: Instance; busy: boolean }) {
  const naming = useUi((s) => s.naming);
  const input = useRef<HTMLInputElement>(null);
  const [name, setName] = useState(instance.name);
  const own = !instance.origin?.preset;

  useEffect(() => setName(instance.name), [instance.name]);
  useEffect(() => {
    if (naming !== instance.id) return;
    input.current?.focus();
    input.current?.select();
    useUi.setState({ naming: undefined });
  }, [naming, instance.id]);

  const save = () => {
    const trimmed = name.trim();
    if (trimmed && trimmed !== instance.name)
      useAppStore.getState().renameInstance(instance.id, trimmed);
    setName(trimmed || instance.name);
  };
  return (
    <div className="row">
      <h1 className="grow">
        {own ? (
          <input
            ref={input}
            aria-label="工作流名称"
            value={name}
            onChange={(e) => setName(e.target.value)}
            onBlur={save}
            onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
          />
        ) : (
          <>
            <span className="cut">{labelOf(instance)}</span>
            <span className="tag">预设</span>
          </>
        )}
      </h1>
      {isChanged(instance) && (
        <>
          <span className="tag">已修改</span>
          {!busy && (
            <button type="button" className="link s" onClick={() => restorePreset(instance)}>
              恢复预设
            </button>
          )}
        </>
      )}
      {own && (
        <IconButton
          icon={Trash2}
          label="删除工作流"
          disabled={busy}
          onClick={() => removeWorkflow(instance)}
        />
      )}
    </div>
  );
}

function Status({ block }: { block: Block }) {
  return (
    <>
      <span className={block.bad ? 'bad' : 'warn'}>{block.text}</span>{' '}
      {block.action && (
        <button type="button" className="link" onClick={block.action.onClick}>
          {block.action.label}
        </button>
      )}
    </>
  );
}

/** 链条的开头：运行按钮，以及它会运行什么 */
function Start({ instance }: { instance: Instance }) {
  const { id, name } = instance;
  const { starting, stopping, phase, waiting, failed, since, records } = useRun();
  const statuses = useAppStore((s) => s.instanceTaskRunStatus[id]);
  const elsewhere = useAppStore((s) => s.startingElsewhere.includes(id));
  const preparing = useAppStore((s) => Boolean(s.instanceStarting[id])) || elsewhere;
  const running = instance.isRunning;
  const now = useNow(running);
  const block = useBlock(id) ?? unready(instance);
  const gameOpen = useGame((s) => s.open);
  const policy = activePolicy(instance.schedulePolicies);

  const steps = instance.selectedTasks.filter((step) => step.enabled);
  const names = steps.slice(0, SHOWN).map(nameOf).join(' → ');
  const manual = useManual();
  const uses = [...new Set(steps.flatMap((step) => usesOf(step, manual)))];
  const last = records[id]?.find(
    ({ result, tasks }) =>
      result !== 'stopped' &&
      steps.every((step) =>
        tasks.some(
          ({ stepId, status }) =>
            stepId === step.id && (status === 'succeeded' || status === 'failed'),
        ),
      ),
  );

  let plan = names ? names + (steps.length > SHOWN ? ` 等 ${steps.length} 步` : '') : '还没有步骤';
  let detail;
  if (running) {
    const { steps: going, at } = progressOf(instance, statuses);
    plan = going[at]
      ? `第 ${at + 1} 步，共 ${going.length} 步：${nameOf(going[at])}`
      : '正在开始第一步';
    detail = since[id] ? `已用时 ${duration(now - since[id])}` : '正在运行';
  } else if (preparing) {
    detail =
      waiting === id && instance.preActions?.some((a) => a.enabled && a.program.trim())
        ? '正在等待运行前的程序结束'
        : {
            idle: '正在准备',
            searching: '正在查找游戏窗口',
            connecting: '正在连接游戏',
            loading_resource: '正在加载资源',
          }[phase];
  } else if (block) {
    detail = <Status block={block} />;
  } else {
    detail = (
      <>
        {steps.length} 个步骤，{last ? `上次用时 ${lasted(last)}` : '还没有运行过'}
        {gameOpen === false && <span className="warn">。未检测到游戏，请先打开并登录</span>}
      </>
    );
  }
  const stoppable = running || preparing;

  return (
    <div className="first">
      <div className="row wrap">
        {stoppable ? (
          <button
            type="button"
            className="go stop"
            disabled={stopping}
            onClick={() => void engine.stop(id)}
          >
            <Square {...ICON} />
            {stopping ? '正在停止' : `停止「${name}」`}
          </button>
        ) : (
          <button
            type="button"
            className="go"
            disabled={Boolean(block) || preparing || starting}
            onClick={() => void engine.start(instance)}
          >
            <Play {...ICON} />
            运行「{name}」
          </button>
        )}
        <span className="grow" />
        <button type="button" className="link s" onClick={() => openPanel({ kind: 'start' })}>
          {policy ? `${scheduleText(policy)} 自动运行` : '设置定时'}
        </button>
      </div>
      <p className="s">{plan}</p>
      <p className="s dim" role="status">
        {detail}
      </p>
      {!running && uses.length > 0 && <p className="s warn">本次运行会消耗：{uses.join('、')}</p>}
      {!running && !preparing && failed?.id === id && (
        <p className="s bad" role="alert">
          未能开始运行：{failed.text}
        </p>
      )}
    </div>
  );
}

/** 步骤现在的设置。没有设置的步骤显示说明 */
function Summary({ step }: { step: SelectedTask }) {
  if (!step.enabled) return <p className="s dim">已关闭，运行时跳过</p>;
  const pairs = pairsOf(step);
  if (!pairs.length) return <p className="s dim">{aboutOf(step.taskName)}</p>;
  return (
    <p className="s pairs">
      {pairs.map(({ label, value, missing }) => (
        <span key={label} title={`${label} ${value}`}>
          <span className="dim">{label}</span>
          {value && <b className={clsx(missing && 'warn')}>{value}</b>}
        </span>
      ))}
    </p>
  );
}

export function Result({ instance, record }: { instance: Instance; record: RunHistoryRecord }) {
  const { text, tone } = resultText(record);
  const others =
    record.result === 'failed' && record.tasks.some((task) => task.status === 'succeeded');
  return (
    <div className="result" role="status">
      <span>
        <b className={tone}>{text}</b>
        {others && '，其余步骤已完成'}
      </span>
      <button type="button" className="link" onClick={() => openRecord(instance.id, record.id)}>
        查看记录
      </button>
      <button type="button" className="link" onClick={() => hideResult(instance.id)}>
        关闭
      </button>
    </div>
  );
}

function Step({
  instance,
  step,
  number,
  state,
  record,
  locked,
  onDrag,
  dragged,
}: {
  instance: Instance;
  step: SelectedTask;
  number: number;
  state: StepState;
  record?: RunHistoryRecord;
  locked: boolean;
  onDrag: (id?: string) => void;
  dragged: boolean;
}) {
  const panel = useUi((s) => s.panel);
  const box = useRef<HTMLDivElement>(null);
  const selected = panel?.kind === 'step' && panel.id === step.id;
  const name = nameOf(step);
  const job = jobOf(step.taskName);
  const uses = usesOf(step, useManual());
  const reason = state === 'failed' && record ? reasonOf(record, step.id) : undefined;
  const misplaced = job.first && instance.selectedTasks.find((s) => s.enabled) !== step;
  const endless = isEndless(step) && '此步骤可能一直运行，后面的步骤可能不会运行';
  const warning =
    step.enabled && (misplaced ? '此步骤需要提前进入指定界面，请移到第一步' : endless);

  useEffect(() => {
    if (state === 'running') box.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }, [state]);

  const pick = () => openPanel(selected ? undefined : { kind: 'step', id: step.id });
  return (
    <div
      ref={box}
      data-step={step.id}
      className={clsx('st', state, !step.enabled && 'off', selected && 'sel', dragged && 'dragged')}
      draggable={!locked}
      onDragStart={(e) => {
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', '');
        onDrag(step.id);
      }}
      onDragEnd={() => onDrag()}
    >
      <span className="n num">
        {state === 'done' ? (
          <Check {...ICON} />
        ) : state === 'failed' ? (
          <AlertCircle {...ICON} />
        ) : step.enabled ? (
          number
        ) : null}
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
          {uses.length > 0 && step.enabled && !state && (
            <span className="tag warn">
              消耗{uses[0]}
              {uses.length > 1 && '等'}
            </span>
          )}
          <span className="grow" />
          {state && <span className={clsx('s', COLOURS[state])}>{LABELS[state]}</span>}
          {!locked && (
            <>
              <Switch
                on={step.enabled}
                label={`${step.enabled ? '关闭' : '开启'}${name}`}
                onChange={() => toggleStep(instance.id, step.id)}
              />
              <IconButton
                icon={Trash2}
                label={`删除${name}`}
                onClick={() => removeStep(instance.id, step.id)}
              />
            </>
          )}
        </div>
        {reason?.text ? <p className="s bad">{reason.text}</p> : <Summary step={step} />}
        {record && state === 'failed' && (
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

export function WorkflowPage({ instance }: { instance: Instance }) {
  const { id, selectedTasks: steps } = instance;
  const { records, shown } = useRun();
  const statuses = useAppStore((s) => s.instanceTaskRunStatus[id]);
  // 准备启动时 isRunning 还没有变
  useAppStore((s) => s.instanceStarting);
  useAppStore((s) => s.startingElsewhere);
  const locked = isBusy(instance);
  const notice = useAppStore((s) => s.globalOptionValues.Notice);
  const panel = useUi((s) => s.panel);
  const [drag, setDrag] = useState<string>();
  const [over, setOver] = useState<number>();

  useEffect(() => void loadRecords(id), [id]);
  useEffect(() => {
    if (locked && useUi.getState().panel?.kind === 'add') openPanel(undefined);
  }, [locked]);
  useEffect(() => {
    const shut = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.defaultPrevented) openPanel(undefined);
    };
    document.addEventListener('keydown', shut);
    return () => document.removeEventListener('keydown', shut);
  }, []);

  const record = locked ? undefined : records[id]?.find((r) => r.id === shown[id]);
  const states = steps.map((step) => stateOf(step, instance.isRunning, statuses, record));

  // 拖到卡片的上半部分时放在它前面，下半部分时放在它后面
  const gapAt = (e: React.DragEvent) => {
    const target = e.target as HTMLElement;
    const gap = target.closest<HTMLElement>('[data-gap]');
    if (gap) return Number(gap.dataset.gap);
    const card = target.closest<HTMLElement>('[data-step]');
    if (!card) return undefined;
    const { top, height } = card.getBoundingClientRect();
    const at = steps.findIndex((step) => step.id === card.dataset.step);
    return e.clientY < top + height / 2 ? at : at + 1;
  };

  const gap = (at: number) => {
    const adding = panel?.kind === 'add' && Math.min(panel.at, steps.length) === at;
    const moving = drag !== undefined && over === at;
    return (
      <div
        key={`gap-${at}`}
        data-gap={at}
        data-hint={moving ? '移动到这里' : '新步骤会放在这里'}
        className={clsx(
          'gap',
          (adding || moving) && 'here',
          instance.isRunning && at > 0 && states[at - 1] === 'done' && 'done',
        )}
      >
        <button
          type="button"
          className="plus"
          aria-label={at ? `在「${nameOf(steps[at - 1])}」之后添加步骤` : '添加为第一步'}
          title="添加步骤"
          onClick={() => openPanel({ kind: 'add', at })}
        >
          <Plus {...ICON} size={12} />
        </button>
      </div>
    );
  };

  let number = 0;
  const selected = panel?.kind === 'step' && steps.find((step) => step.id === panel.id);
  return (
    <>
      <main className="main">
        <div className="head open">
          <Title instance={instance} busy={locked} />
          <Start instance={instance} />
        </div>
        {record && <Result instance={instance} record={record} />}
        <div
          className={clsx('seq', locked && 'locked')}
          onDragOver={(e) => {
            if (!drag) return;
            const at = gapAt(e);
            if (at === undefined) return;
            e.preventDefault();
            setOver(at);
          }}
          onDrop={(e) => {
            if (!drag || over === undefined) return;
            e.preventDefault();
            moveStep(id, drag, over);
            setDrag(undefined);
            setOver(undefined);
          }}
        >
          {steps.map((step, i) => [
            gap(i),
            <Step
              key={step.id}
              instance={instance}
              step={step}
              number={step.enabled ? ++number : 0}
              state={states[i]}
              record={record}
              locked={locked}
              dragged={drag === step.id}
              onDrag={(moved) => {
                setDrag(moved);
                setOver(undefined);
              }}
            />,
          ])}
          {gap(steps.length)}
          <div className="end">
            <b>结束</b>
            {notice?.type === 'input' && notice.values.address && (
              <span className="dim">发送运行结果通知</span>
            )}
            {!locked && (
              <button
                type="button"
                className="chip"
                onClick={() => openPanel({ kind: 'add', at: steps.length })}
              >
                <Plus {...ICON} />
                添加步骤
              </button>
            )}
          </div>
        </div>
      </main>
      {panel?.kind === 'add' && !locked && (
        <AddPanel instance={instance} at={Math.min(panel.at, steps.length)} />
      )}
      {selected && <StepPanel instance={instance} step={selected} locked={locked} />}
      {panel?.kind === 'start' && <StartPanel instance={instance} locked={locked} />}
      <DevicePanel />
    </>
  );
}
