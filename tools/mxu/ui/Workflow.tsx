import { useEffect, useRef, useState } from 'react';
import clsx from 'clsx';
import { Play, Plus, Square, Trash2 } from 'lucide-react';
import type { RunHistoryRecord } from '@/services/runHistoryService';
import { useAppStore } from '@/stores/appStore';
import type { Instance } from '@/types/interface';
import { AddPanel } from './AddPanel';
import { unready, useBlock, useGame, type Block } from './block';
import { DevicePanel } from './DevicePanel';
import { runRemaining, usual } from './estimate';
import { lookOf } from './look';
import { IconButton } from './parts';
import { progressOf, resultText } from './progress';
import { engine, hideResult, loadRecords, useRun, useStepRuns } from './run';
import { StartPanel } from './StartPanel';
import { StepCard } from './StepCard';
import { StepPanel } from './StepPanel';
import { isEndless, nameOf, needsText, useManual, usesOf } from './steps';
import { about, activePolicy, clock, scheduleText, ticking, toLocal, useNow } from './time';
import { ICON, openPanel, openRecord, useUi } from './ui';
import { isBusy, isChanged, labelOf, moveStep, removeWorkflow, restorePreset } from './workflows';

const SHOWN = 4;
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

/** 每个步骤一格，不用滚动就能看到全部步骤的情况 */
function Strip({ instance }: { instance: Instance }) {
  const runs = useStepRuns(instance.id);
  const steps = instance.selectedTasks.filter(({ id }) => runs[id] && !runs[id].off);
  return (
    <ol className="strip-steps" aria-hidden>
      {steps.map((step) => (
        <li
          key={step.id}
          className={clsx(lookOf(runs[step.id], undefined), runs[step.id].skip && 'passed')}
          title={nameOf(step)}
        />
      ))}
    </ol>
  );
}

/** 链条的开头：运行按钮，以及它会运行什么 */
function Start({ instance }: { instance: Instance }) {
  const { id, name } = instance;
  const { starting, stopping, phase, waiting, failed, records } = useRun();
  const run = useAppStore((s) => s.instanceRun[id]);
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
  const known = steps.map((step) => (isEndless(step) ? undefined : usual(records[id] ?? [], step)));
  const total = known.every((ms) => ms !== undefined)
    ? known.reduce<number>((sum, ms) => sum + (ms ?? 0), 0)
    : undefined;

  let plan = names ? names + (steps.length > SHOWN ? ` 等 ${steps.length} 步` : '') : '还没有步骤';
  let detail;
  if (running) {
    const { steps: going, at } = progressOf(instance, statuses);
    plan = run?.cleaning
      ? '正在返回大世界'
      : going[at]
        ? `第 ${at + 1} 步，共 ${going.length} 步：${nameOf(going[at])}`
        : '正在开始第一步';
    const left = runRemaining(instance, run, records[id] ?? [], now);
    detail = (
      <span className="num">
        {run?.began ? `已用时 ${ticking(now - run.began)}` : '正在运行'}
        {left !== undefined && `，剩余${about(left)}，预计 ${clock(toLocal(now + left))} 完成`}
      </span>
    );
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
        {steps.length} 个步骤{total !== undefined && `，用时${about(total)}`}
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
      {running && <Strip instance={instance} />}
      <p className="s" role={running ? 'status' : undefined}>
        {plan}
      </p>
      <p className="s dim" role={running ? undefined : 'status'}>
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

export function Result({ instance, record }: { instance: Instance; record: RunHistoryRecord }) {
  const { text, tone } = resultText(record);
  const rest = record.tasks.filter((task) => task.status !== 'failed');
  const others =
    record.result === 'failed' &&
    rest.length > 0 &&
    rest.every((task) => task.status === 'succeeded');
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

export function WorkflowPage({ instance }: { instance: Instance }) {
  const { id, selectedTasks: steps } = instance;
  const { records, shown } = useRun();
  const runs = useStepRuns(id);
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
  const runOf = (stepId: string) => (instance.isRunning ? runs[stepId] : undefined);
  const left = steps.filter(({ id }) => runOf(id)?.status === 'pending' && !runOf(id)?.skip);
  const next = left[0] && !left[0].needs ? nameOf(left[0]) : undefined;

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
          at > 0 && runOf(steps[at - 1].id)?.status === 'succeeded' && 'done',
        )}
      >
        {steps[at]?.needs && <span className="cond">{needsText(steps[at], steps)}</span>}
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
            <StepCard
              key={step.id}
              instance={instance}
              step={step}
              number={step.enabled ? ++number : 0}
              run={runOf(step.id)}
              record={record}
              next={next}
              more={left.length > 0}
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
