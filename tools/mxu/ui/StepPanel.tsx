import { useEffect, useRef } from 'react';
import { ArrowDown, ArrowUp, Copy, Play } from 'lucide-react';
import { OptionEditor } from '@/components/OptionEditor';
import { PiDescription } from '@/components/PiContent';
import type { Instance, SelectedTask } from '@/types/interface';
import { useBlock } from './block';
import { resultLabel } from './look';
import { Needs } from './Needs';
import { PanelHead } from './parts';
import { lastSaid, reasonOf, stateOf } from './progress';
import { engine, hideResult, useFullRecord, useRun } from './run';
import { aboutOf, definitionOf, isSpecial, jobOf, nameOf, unfilled, useManual } from './steps';
import { duration, moment } from './time';
import { ICON, openSettings } from './ui';
import { copyStep, moveStep } from './workflows';

export function StepOptions({
  instanceId,
  step,
  disabled,
}: {
  instanceId: string;
  step: SelectedTask;
  disabled: boolean;
}) {
  const keys = definitionOf(step.taskName)?.option ?? [];
  if (!keys.length) return <p className="s dim">此步骤没有需要设置的选项。</p>;
  return (
    <div className="options">
      {keys.map((key) => (
        <OptionEditor
          key={key}
          instanceId={instanceId}
          taskId={step.id}
          optionKey={key}
          value={step.optionValues[key]}
          disabled={disabled}
        />
      ))}
    </div>
  );
}

function LastRun({ instance, step }: { instance: Instance; step: SelectedTask }) {
  const records = useRun((s) => s.records[instance.id]);
  const latest = records?.find((r) => stateOf(step, r));
  const record = useFullRecord(instance.id, latest?.id);
  const task = record?.tasks.find((t) => t.stepId === step.id);
  if (!record || !task) return null;
  const good = stateOf(step, record) === 'done';
  const said = good ? lastSaid(record, step.id) : reasonOf(record, step.id).text;
  const took =
    task.startedAt && task.endedAt && Date.parse(task.endedAt) - Date.parse(task.startedAt);
  return (
    <div className="sect">
      <h2>上次运行</h2>
      <p className="s dim">
        {moment(new Date(record.startedAt))}，
        <span className={good ? 'ok' : 'bad'}>
          {resultLabel(step.taskName, task.result, good ? 'done' : 'failed')}
        </span>
        {took ? `，用时 ${duration(took)}` : ''}
        {said && `。${said}`}
      </p>
    </div>
  );
}

export function StepPanel({
  instance,
  step,
  locked,
}: {
  instance: Instance;
  step: SelectedTask;
  locked: boolean;
}) {
  const block = useBlock(instance.id);
  const manual = useManual();
  const { fights, manual: takesManual } = jobOf(step.taskName);
  const name = nameOf(step);
  const at = instance.selectedTasks.indexOf(step);
  const description = definitionOf(step.taskName)?.description;

  // 修改选项后，上次的结果不再对应现在的步骤
  const before = useRef(step);
  useEffect(() => {
    if (before.current.id === step.id && before.current.optionValues !== step.optionValues)
      hideResult(instance.id);
    before.current = step;
  }, [step, instance.id]);

  return (
    <aside className="panel p2" aria-label="步骤设置">
      <PanelHead title={name} />
      <div>
        <div className="s dim about">
          {description && !isSpecial(step.taskName) ? (
            <PiDescription source={description} />
          ) : (
            aboutOf(step.taskName)
          )}
        </div>
        {locked && (
          <p className="s warn" style={{ marginTop: 8 }}>
            运行中不能修改设置。
          </p>
        )}
        <StepOptions key={step.id} instanceId={instance.id} step={step} disabled={locked} />
        {fights && (
          <div className="sect">
            <h2>战斗设置</h2>
            <p className="s dim">
              所有关卡步骤共用。{takesManual && `委托手册：${manual || '不使用'}。`}
            </p>
            <button type="button" className="link s" onClick={() => openSettings('Combat')}>
              查看和修改
            </button>
          </div>
        )}
        <Needs instance={instance} step={step} locked={locked} />
        <LastRun instance={instance} step={step} />
        {!locked && (
          <div className="sect">
            <div className="row wrap">
              <button
                type="button"
                className="chip"
                disabled={Boolean(block) || Boolean(unfilled(step))}
                title={block?.text}
                onClick={() => void engine.start(instance, { singleTaskId: step.id })}
              >
                <Play {...ICON} />
                只运行此步骤
              </button>
              <button type="button" className="chip" onClick={() => copyStep(instance.id, step.id)}>
                <Copy {...ICON} />
                复制
              </button>
              <button
                type="button"
                className="chip"
                disabled={at === 0}
                onClick={() => moveStep(instance.id, step.id, at - 1)}
              >
                <ArrowUp {...ICON} />
                上移
              </button>
              <button
                type="button"
                className="chip"
                disabled={at === instance.selectedTasks.length - 1}
                onClick={() => moveStep(instance.id, step.id, at + 2)}
              >
                <ArrowDown {...ICON} />
                下移
              </button>
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}
