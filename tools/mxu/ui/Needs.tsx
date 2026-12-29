import clsx from 'clsx';
import { Plus, Trash2 } from 'lucide-react';
import type { Instance, SelectedTask, StepNeed } from '@/types/interface';
import { IconButton, Select } from './parts';
import { badNeeds, calledIn, choicesOf, needsText, shutNeed } from './steps';
import { ICON } from './ui';
import { setNeeds } from './workflows';

/** 编辑一个步骤的运行条件。只能选择前面的步骤，后面的步骤会等它，选了就互相等待 */
export function Needs({
  instance,
  step,
  locked,
}: {
  instance: Instance;
  step: SelectedTask;
  locked: boolean;
}) {
  const steps = instance.selectedTasks;
  const at = steps.indexOf(step);
  const needs = step.needs ?? [];
  const used = new Set(needs.map((need) => need.step));
  const free = steps.slice(0, at).filter(({ id }) => !used.has(id));
  const bad = badNeeds(steps);
  const wrong = bad?.id === step.id ? bad.text : step.enabled && shutNeed(step, steps);

  const save = (changed: StepNeed[]) => setNeeds(instance.id, step.id, changed);
  const change = (i: number, need: StepNeed) => save(needs.map((old, n) => (n === i ? need : old)));
  const toggle = (i: number, result: string) => {
    const { step: id, on = [] } = needs[i];
    const kept = on.includes(result) ? on.filter((one) => one !== result) : [...on, result];
    change(i, { step: id, on: kept });
  };

  if (locked && !needs.length) return null;
  return (
    <div className="sect wide">
      <h2>运行条件</h2>
      <p className="s dim">
        {locked
          ? needsText(step, steps)
          : needs.length
            ? '满足全部条件时运行。不满足时不运行此步骤，继续后面的步骤。'
            : at
              ? '上一个步骤结束后运行，不限结果。'
              : '此步骤最先运行，不能添加条件。'}
      </p>
      {!locked &&
        needs.map((need, i) => {
          const other = steps.find(({ id }) => id === need.step);
          if (!other) return null;
          const options = steps.filter((one) => one === other || free.includes(one));
          const name = calledIn(steps, other);
          return (
            <div key={i} className="need">
              <div className="row">
                <Select
                  label="条件中的步骤"
                  value={need.step}
                  options={options.map((one) => ({ value: one.id, label: calledIn(steps, one) }))}
                  onChange={(id) => change(i, { step: id })}
                />
                <span className="s grow">的结果为</span>
                <IconButton
                  icon={Trash2}
                  label={`删除「${name}」的条件`}
                  onClick={() => save(needs.filter((_, n) => n !== i))}
                />
              </div>
              <div className="row wrap" role="group" aria-label={`「${name}」的结果`}>
                <button
                  type="button"
                  className={clsx('chip', !need.on?.length && 'on')}
                  aria-pressed={!need.on?.length}
                  onClick={() => change(i, { step: need.step })}
                >
                  不限
                </button>
                {choicesOf(other, need.on).map(([result, label]) => (
                  <button
                    key={result}
                    type="button"
                    className={clsx('chip', need.on?.includes(result) && 'on')}
                    aria-pressed={Boolean(need.on?.includes(result))}
                    onClick={() => toggle(i, result)}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
          );
        })}
      {wrong && <p className="s warn">{wrong}</p>}
      {!locked && free.length > 0 && (
        <button
          type="button"
          className="chip"
          onClick={() => save([...needs, { step: free[free.length - 1].id }])}
        >
          <Plus {...ICON} />
          添加条件
        </button>
      )}
    </div>
  );
}
