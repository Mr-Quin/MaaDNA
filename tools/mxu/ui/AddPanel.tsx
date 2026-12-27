import { useEffect, useRef, useState } from 'react';
import clsx from 'clsx';
import type { Instance } from '@/types/interface';
import { LIST_GROUP } from './jobs';
import { PanelHead } from './parts';
import { definitionOf, groups, jobOf, nameOf, newStep, valuesOf } from './steps';
import { addSteps, copyPresetSteps, usablePresets } from './workflows';

export function AddPanel({ instance, at }: { instance: Instance; at: number }) {
  const [query, setQuery] = useState('');
  const input = useRef<HTMLInputElement>(null);
  const { id, selectedTasks: steps } = instance;
  const wanted = query.trim().toLowerCase();

  useEffect(() => {
    // 新建工作流时要先输入名称
    if (!(document.activeElement instanceof HTMLInputElement))
      input.current?.focus({ preventScroll: true });
  }, []);

  const found = groups()
    .map((group) => ({
      ...group,
      tasks: group.tasks.filter((name) =>
        [nameOf({ taskName: name }), jobOf(name).about, definitionOf(name)?.description]
          .join('\n')
          .toLowerCase()
          .includes(wanted),
      ),
    }))
    .filter((group) => group.tasks.length);

  const job = (name: string) => {
    const { about, first, tag } = jobOf(name);
    const added = steps.some((step) => step.taskName === name);
    const shown = tag?.(valuesOf(newStep(name)));
    const late = first && at > 0;
    return (
      <button
        key={name}
        type="button"
        className="job"
        disabled={late}
        onClick={() => addSteps(id, at, [name])}
      >
        <span>{nameOf({ taskName: name })}</span>
        {added ? (
          <span className="tag">已添加</span>
        ) : (
          shown && <span className={clsx('tag', shown.spends && 'warn')}>{shown.text}</span>
        )}
        <span className="xs dim">{late ? '只能作为第一步' : about}</span>
      </button>
    );
  };

  return (
    <aside className="panel p2" aria-label="添加步骤">
      <PanelHead title="添加步骤" />
      <div>
        <input
          ref={input}
          type="search"
          className="in"
          placeholder="搜索步骤"
          aria-label="搜索步骤"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <p className="xs dim" style={{ paddingTop: 8 }}>
          {at > 0 ? `添加到「${nameOf(steps[at - 1])}」之后` : '添加为第一步'}
        </p>
        {!steps.length && !wanted && (
          <>
            <h3>从预设开始</h3>
            {usablePresets().map(({ name, label, description }) => (
              <button
                key={name}
                type="button"
                className="job"
                onClick={() => copyPresetSteps(id, name)}
              >
                <span>{label ?? name}</span>
                <span className="xs dim">{description?.split('。')[0]}。</span>
              </button>
            ))}
          </>
        )}
        {found.map((group) => (
          <section key={group.name}>
            <h3>
              <span>{group.label}</span>
              {group.name === LIST_GROUP && !wanted && (
                <button
                  type="button"
                  className="link xs"
                  onClick={() => addSteps(id, at, group.tasks)}
                >
                  全部添加
                </button>
              )}
            </h3>
            {group.tasks.map(job)}
          </section>
        ))}
        {!found.length && (
          <p className="s dim" style={{ paddingTop: 16 }}>
            没有符合条件的步骤。
          </p>
        )}
      </div>
    </aside>
  );
}
