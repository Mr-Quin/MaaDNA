import i18n from '@/i18n';
import { createDefaultOptionValue, generateId, initializeAllOptionValues } from '@/stores/helpers';
import { useAppStore } from '@/stores/appStore';
import { getMxuSpecialTask, MXU_SPECIAL_TASKS } from '@/types/specialTasks';
import type {
  InputItem,
  OptionDefinition,
  OptionValue,
  SelectedTask,
  TaskItem,
} from '@/types/interface';
import { getSelectedCasesWithOptions } from '@/utils/optionHelpers';
import {
  ABOUT,
  ENDLESS,
  JOBS,
  LIST_GROUP,
  RESULTS,
  TOOL_GROUP,
  WAITS,
  type Job,
  type Values,
} from './jobs';

/** MXU 自带的选项的文字是翻译键，任务里的就是要显示的文字 */
export const textOf = (text: string | undefined, special: boolean) =>
  text && special ? i18n.t(text) : (text ?? '');

export function definitionOf(taskName: string): TaskItem | undefined {
  return (
    getMxuSpecialTask(taskName)?.taskDef ??
    useAppStore.getState().projectInterface?.task.find((task) => task.name === taskName)
  );
}

export function optionsOf(taskName: string): Record<string, OptionDefinition> {
  return (
    getMxuSpecialTask(taskName)?.optionDefs ?? useAppStore.getState().projectInterface?.option ?? {}
  );
}

export const isSpecial = (name: string) => name.startsWith('__MXU_');

export const jobOf = (taskName: string): Job => JOBS[taskName] ?? {};

/** 一句话的说明。任务的说明分成几段，第一段最短 */
export const aboutOf = (taskName: string) =>
  ABOUT[taskName] ?? definitionOf(taskName)?.description?.split('\n')[0] ?? '';

export function nameOf(task: Pick<SelectedTask, 'taskName' | 'customName'>) {
  const label = definitionOf(task.taskName)?.label;
  return task.customName || textOf(label, isSpecial(task.taskName)) || task.taskName;
}

/** 旧版本保存的步骤没有新加的输入，运行时使用默认值 */
const usual = (option: OptionDefinition | undefined, name: string) =>
  (option?.type === 'input' && option.inputs.find((input) => input.name === name)?.default) || '';

/** 保存过的配置里，字段的顺序会变 */
export const plain = (value: OptionValue) => {
  if (value.type === 'checkbox') return [...value.caseNames].sort();
  if (value.type === 'select') return value.caseName;
  return value.type === 'switch' ? value.value : Object.entries(value.values).sort();
};

const savedOf = (task: SelectedTask, key: string, option: OptionDefinition): OptionValue =>
  task.optionValues[key] ?? createDefaultOptionValue(option);

export function valuesOf(task: SelectedTask): Values {
  const options = optionsOf(task.taskName);
  const saved = (key: string) => options[key] && savedOf(task, key, options[key]);
  return {
    pick: (key) => {
      const value = saved(key);
      return value?.type === 'select' ? value.caseName : '';
    },
    ticked: (key) => {
      const value = saved(key);
      return value?.type === 'checkbox' ? value.caseNames : [];
    },
  };
}

/** 「战斗设置」中选择的委托手册，所有关卡步骤共用 */
export const useManual = () =>
  useAppStore(({ globalOptionValues: { Manual } }) =>
    Manual?.type === 'select' && Manual.caseName !== '不使用' ? Manual.caseName : '',
  );

export function usesOf(task: SelectedTask, chosenManual: string): string[] {
  const { uses, manual } = jobOf(task.taskName);
  const values = valuesOf(task);
  return [...(uses?.(values) ?? []), ...(chosenManual && manual?.(values) ? ['委托手册'] : [])];
}

/** 正在使用的选项，包括选中的选项里面的 */
function usedOptions(task: SelectedTask) {
  const options = optionsOf(task.taskName);
  const found: { key: string; option: OptionDefinition; value: OptionValue }[] = [];
  const look = (keys: string[]) => {
    for (const key of keys) {
      const option = options[key];
      if (!option) continue;
      const value = savedOf(task, key, option);
      found.push({ key, option, value });
      look(getSelectedCasesWithOptions(option, value).flatMap((item) => item.option ?? []));
    }
  };
  look(definitionOf(task.taskName)?.option ?? []);
  return found;
}

export const isEndless = (task: SelectedTask) =>
  jobOf(task.taskName).endless ||
  usedOptions(task).some(
    ({ value }) => value.type === 'select' && ENDLESS.includes(value.caseName),
  );

export function canAbort(task: SelectedTask) {
  if (isSpecial(task.taskName)) return WAITS.includes(task.taskName);
  return jobOf(task.taskName).abortable?.(valuesOf(task)) ?? true;
}

/** 可以作为条件的结果和它们的名称，任务自己的结果在前 */
export const resultsOf = (taskName: string): Record<string, string> => ({
  ...jobOf(taskName).results,
  ...RESULTS,
});

/** 正在使用的设置的摘要。设置相同时摘要相同，不含设置的内容 */
export function settingsOf(task: SelectedTask) {
  const text = JSON.stringify(
    usedOptions(task)
      .map(({ key, option, value }) => {
        if (value.type !== 'input' || option.type !== 'input') return [key, plain(value)];
        const typed = option.inputs.filter((input) => !input.password);
        return [key, typed.map(({ name }) => value.values[name] ?? usual(option, name))];
      })
      .sort(([a], [b]) => (a! < b! ? -1 : 1)),
  );
  let hash = 0xcbf29ce484222325n;
  for (const char of text)
    hash = BigInt.asUintN(64, (hash ^ BigInt(char.codePointAt(0)!)) * 0x100000001b3n);
  return hash.toString(36);
}

/**
 * 编辑条件时可以选择的结果，最常用的「已完成」在前。这个步骤现在得不到的不列出，已经选中的除外。
 * 「已停止」会结束整个运行，后面的步骤不会再看条件。
 */
export function choicesOf(step: SelectedTask, chosen: string[] = []) {
  const possible: Record<string, boolean> = {
    aborted: canAbort(step),
    // 有这种结果的任务，只列出计划时才能中止
    plan: canAbort(step),
    blocked: Boolean(step.needs?.length),
    stopped: false,
  };
  const names = { done: RESULTS.done, ...resultsOf(step.taskName) };
  const unknown = chosen.filter((result) => !(result in names));
  return [
    ...Object.entries(names).filter(
      ([result]) => (possible[result] ?? true) || chosen.includes(result),
    ),
    ...unknown.map((result) => [result, result] as [string, string]),
  ];
}

/** 步骤的名称。有重名的步骤时加上卡片上的序号 */
export function calledIn(steps: SelectedTask[], step: SelectedTask) {
  const name = nameOf(step);
  if (!steps.some((other) => other !== step && nameOf(other) === name)) return name;
  const number = steps.filter(({ enabled }) => enabled).indexOf(step) + 1;
  return number ? `${name}（第 ${number} 个步骤）` : `${name}（已关闭）`;
}

/** 条件中的步骤已关闭或不会运行，所以这个步骤也不会运行。没有问题时是空的 */
export function shutNeed(step: SelectedTask, steps: SelectedTask[], path: string[] = []): string {
  if (path.includes(step.id)) return '';
  for (const { step: id, on } of step.needs ?? []) {
    const other = steps.find((one) => one.id === id);
    if (!other || !on?.length) continue;
    const name = `「${calledIn(steps, other)}」`;
    if (!other.enabled) {
      if (!on.includes('skipped')) return `${name}已关闭，此步骤不会运行`;
    } else if (!on.includes('blocked') && shutNeed(other, steps, [...path, step.id]))
      return `${name}不会运行，此步骤也不会运行`;
  }
  return '';
}

/** 说明一个步骤的运行条件，没有时是空的 */
export function needsText(step: SelectedTask, steps: SelectedTask[]) {
  const called = (at: number) => `「${calledIn(steps, steps[at])}」`;
  const known = (step.needs ?? [])
    .map(({ step: id, on }) => ({ at: steps.findIndex((other) => other.id === id), on }))
    .filter(({ at }) => at >= 0);
  const ended = known.filter(({ on }) => !on?.length).map(({ at }) => called(at));
  const ruled = known.flatMap(({ at, on }) => {
    if (!on?.length) return [];
    const names = resultsOf(steps[at].taskName);
    const wanted = on.map((result) => `「${names[result] ?? result}」`).join('或');
    return [`${called(at)}的结果为${wanted}`];
  });
  const after = ended.length ? `在${ended.join('、')}结束后` : '';
  const only = ruled.length ? `仅当${ruled.join('，且')}时` : '';
  return after || only ? `${[after, only].filter(Boolean).join('，')}运行` : '';
}

/** 不能运行的条件：引用自身，或者互相等待。没有问题时是空的 */
export function badNeeds(steps: SelectedTask[]): { id: string; text: string } | undefined {
  const at = new Map(steps.map((step, i) => [step.id, i]));
  // 已关闭的步骤直接得到结果，不等待其他步骤
  const waits = steps.map(({ enabled, needs }, i) => {
    if (!enabled) return [];
    if (needs?.length) return needs.flatMap(({ step }) => at.get(step) ?? []);
    return i ? [i - 1] : [];
  });
  const clear = new Set<number>();
  const loop = (i: number, path: number[]): number[] | undefined => {
    if (path.includes(i)) return path.slice(path.indexOf(i));
    if (clear.has(i)) return undefined;
    for (const next of waits[i]) {
      const found = loop(next, [...path, i]);
      if (found) return found;
    }
    clear.add(i);
    return undefined;
  };
  for (let i = 0; i < steps.length; i++) {
    const found = loop(i, []);
    if (!found) continue;
    const named = [...found].sort((a, b) => a - b).map((n) => `「${nameOf(steps[n])}」`);
    // 按列表顺序运行的步骤没有条件可以修改
    const id = steps[found.find((n) => steps[n].needs?.length) ?? found[0]].id;
    if (named.length === 1) return { id, text: `${named[0]}的运行条件不能是它自己` };
    return { id, text: `${named.join('、')}互相等待，无法运行` };
  }
  return undefined;
}

export const problem = (steps: SelectedTask[]) => badNeeds(steps)?.text;

export interface Pair {
  label: string;
  value: string;
  /** 还需要填写或选择 */
  missing?: boolean;
}

const UNIT = /（([^（）]{1,2})）$/;

/** 「每种补到（张）」填了 20 时显示为「每种补到 20 张」 */
const withUnit = (label: string, value: string): Pair => {
  const unit = UNIT.exec(label)?.[1];
  return unit ? { label: label.replace(UNIT, ''), value: `${value} ${unit}` } : { label, value };
};

/** 文件只显示文件名，网址只显示网站，它们可能很长，也可能含有密钥 */
function shortened({ input_type }: InputItem, text: string) {
  if (input_type) return text.split(/[\\/]/).pop() ?? text;
  return /^https?:\/\/([^/?#]+)/.exec(text)?.[1] ?? text.trim();
}

/** 没有规定格式时，第一项必须填写 */
const accepts = ({ verify }: InputItem, index: number, text: string) =>
  verify ? new RegExp(verify).test(text) : index > 0 || Boolean(text.trim());

const isAmount = (option: OptionDefinition, options: Record<string, OptionDefinition>) =>
  option.type === 'input' ||
  getSelectedCasesWithOptions(option, createDefaultOptionValue(option)).some((item) =>
    item.option?.some((key) => options[key]?.type === 'input'),
  );

/**
 * 卡片上显示的设置，名称和顺序与设置面板一致。
 * 排在数量后面的是少用的设置，没有改过时不显示。
 */
export function pairsOf(task: SelectedTask): Pair[] {
  const options = optionsOf(task.taskName);
  const special = isSpecial(task.taskName);
  const labelOf = (item: { label?: string; name?: string }) =>
    textOf(item.label, special) || (item.name ?? '');

  const read = (key: string): Pair[] => {
    const option = options[key];
    if (!option) return [];
    const value = savedOf(task, key, option);
    const inside = getSelectedCasesWithOptions(option, value).flatMap((item) => item.option ?? []);
    const label = textOf(option.label, special) || key;
    if (option.type === 'input' && value.type === 'input')
      return option.inputs.flatMap((input, i) => {
        const text = shortened(input, value.values[input.name] ?? usual(option, input.name));
        if (text && !input.password) return withUnit(labelOf(input), text);
        const missing = !accepts(input, i, '');
        return missing ? { label: labelOf(input), value: '未填写', missing } : [];
      });
    if (option.type === 'checkbox' && value.type === 'checkbox') {
      const picked = option.cases.filter((item) => value.caseNames.includes(item.name));
      const names = picked.length > 3 ? `${picked.length} 项` : picked.map(labelOf).join('、');
      const all = picked.length === option.cases.length;
      return [{ label, value: all ? '全部' : names || '未选择', missing: !picked.length }];
    }
    if (option.type === 'switch' && value.type === 'switch')
      return [...(value.value ? [{ label, value: '' }] : []), ...inside.flatMap(read)];
    if (value.type !== 'select' || !('cases' in option)) return [];
    const chosen = option.cases.find((item) => item.name === value.caseName);
    const said = chosen ? labelOf(chosen) : value.caseName;
    const child = inside.length === 1 ? options[inside[0]] : undefined;
    if (child?.type === 'input' && child.inputs.length === 1) {
      const [typed] = read(inside[0]);
      const same = textOf(child.label, special) === said;
      if (typed) return [{ ...typed, label, value: same ? typed.value : `${said} ${typed.value}` }];
    }
    return [{ label, value: said }, ...inside.flatMap(read)];
  };

  const keys = (definitionOf(task.taskName)?.option ?? []).filter((key) => options[key]);
  const amounts = keys.map((key) => isAmount(options[key], options)).lastIndexOf(true);
  const changed = (key: string) =>
    JSON.stringify(plain(savedOf(task, key, options[key]))) !==
    JSON.stringify(plain(createDefaultOptionValue(options[key])));
  return keys.filter((key, i) => amounts < 0 || i <= amounts || changed(key)).flatMap(read);
}

/** 没有选择、没有填写或格式不正确的第一个选项的名称 */
export function unfilled(task: SelectedTask): string {
  for (const { option, value } of usedOptions(task)) {
    if (value.type === 'checkbox' && !value.caseNames.length) return option.label ?? '';
    if (option.type !== 'input' || value.type !== 'input') continue;
    const wrong = option.inputs.find(
      (input, i) => !accepts(input, i, value.values[input.name] ?? usual(option, input.name)),
    );
    if (wrong) return textOf(wrong.label, isSpecial(task.taskName)) || wrong.name;
  }
  return '';
}

export function newStep(taskName: string): SelectedTask {
  return {
    id: generateId(),
    taskName,
    enabled: true,
    optionValues: initializeAllOptionValues(
      definitionOf(taskName)?.option ?? [],
      optionsOf(taskName),
    ),
    expanded: false,
  };
}

export interface Group {
  name: string;
  label: string;
  tasks: string[];
}

/** 「添加步骤」中的分组。分组和顺序来自 interface.json */
export function groups(): Group[] {
  const pi = useAppStore.getState().projectInterface;
  const shown = (pi?.group ?? []).filter((group) => group.name !== TOOL_GROUP);
  return [
    ...shown.map((group) => ({
      name: group.name,
      label: group.label ?? group.name,
      tasks: (pi?.task ?? [])
        .filter((task) => task.group?.includes(group.name))
        .map((task) => task.name),
    })),
    { name: 'Control', label: '等待和系统操作', tasks: Object.keys(MXU_SPECIAL_TASKS) },
  ].filter((group) => group.tasks.length);
}

export const listTasks = () => groups().find((group) => group.name === LIST_GROUP)?.tasks ?? [];
