import { useEffect, useRef, useState } from 'react';
import type { Instance } from '@/types/interface';
import { PanelHead } from './parts';
import { aboutOf, definitionOf, groups, jobOf, nameOf, newStep, useManual, usesOf } from './steps';
import { addSteps, copyPresetSteps, usablePresets } from './workflows';

interface Item {
  key: string;
  label: string;
  about: string;
  /** 现在不能添加的原因 */
  problem?: string;
  onAdd: () => void;
}

export function AddPanel({ instance, at }: { instance: Instance; at: number }) {
  const [query, setQuery] = useState('');
  const [pointedKey, setPointed] = useState('');
  const manual = useManual();
  const input = useRef<HTMLInputElement>(null);
  const { id, selectedTasks: steps } = instance;
  const wanted = query.trim().toLowerCase();

  useEffect(() => {
    // 新建工作流时要先输入名称
    if (!(document.activeElement instanceof HTMLInputElement))
      input.current?.focus({ preventScroll: true });
  }, []);

  const job = (name: string): Item => {
    const uses = usesOf(newStep(name), manual);
    return {
      key: name,
      label: nameOf({ taskName: name }),
      about: aboutOf(name) + (uses.length ? `会消耗${uses.join('和')}。` : ''),
      problem: jobOf(name).first && at > 0 ? '只能作为第一步。' : undefined,
      onAdd: () => addSteps(id, at, [name]),
    };
  };
  const matches = (name: string) =>
    [nameOf({ taskName: name }), aboutOf(name), definitionOf(name)?.description]
      .join('\n')
      .toLowerCase()
      .includes(wanted);
  const found = groups()
    .map(({ name, label, tasks }) => ({ name, label, items: tasks.filter(matches).map(job) }))
    .filter(({ items }) => items.length);
  if (!steps.length && !wanted)
    found.unshift({
      name: 'presets',
      label: '从预设开始',
      items: usablePresets().map(({ name, label, description }) => ({
        key: `preset:${name}`,
        label: label ?? name,
        about: `${description?.split('。')[0]}。`,
        onAdd: () => copyPresetSteps(id, name),
      })),
    });
  const pointed = found.flatMap(({ items }) => items).find(({ key }) => key === pointedKey);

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
        {found.map(({ name, label, items }) => (
          <section key={name}>
            <h3>{label}</h3>
            {items.map(({ key, label, about, problem, onAdd }) => (
              <button
                key={key}
                type="button"
                className="job"
                aria-disabled={Boolean(problem)}
                aria-description={(problem ?? '') + about}
                onPointerEnter={() => setPointed(key)}
                onFocus={() => setPointed(key)}
                onClick={() => !problem && onAdd()}
              >
                {label}
              </button>
            ))}
          </section>
        ))}
        {!found.length && (
          <p className="s dim" style={{ paddingTop: 16 }}>
            没有符合条件的步骤。
          </p>
        )}
      </div>
      <footer aria-hidden>
        {pointed ? (
          <>
            <b className="s">{pointed.label}</b>
            <p className="s dim">
              {pointed.problem && <span className="warn">{pointed.problem}</span>}
              {pointed.about}
            </p>
          </>
        ) : (
          <p className="s dim">将鼠标移到步骤上查看说明，点击即可添加。</p>
        )}
      </footer>
    </aside>
  );
}
