import i18n from '@/i18n';
import { createDefaultOptionValue, generateId, initializeAllOptionValues } from '@/stores/helpers';
import { useAppStore } from '@/stores/appStore';
import { getMxuSpecialTask, MXU_SPECIAL_TASKS } from '@/types/specialTasks';
import type { OptionDefinition, OptionValue, SelectedTask, TaskItem } from '@/types/interface';
import { getSelectedCasesWithOptions } from '@/utils/optionHelpers';
import { JOBS, LIST_GROUP, type Job, type Values } from './jobs';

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

/** 没有登记的任务也要能显示和运行 */
export const jobOf = (taskName: string): Job => JOBS[taskName] ?? { about: '', says: () => '' };

export function nameOf(task: Pick<SelectedTask, 'taskName' | 'customName'>) {
  const label = definitionOf(task.taskName)?.label;
  return task.customName || textOf(label, isSpecial(task.taskName)) || task.taskName;
}

/** 旧版本保存的步骤没有新加的输入，运行时使用默认值 */
const usual = (option: OptionDefinition | undefined, name: string) =>
  (option?.type === 'input' && option.inputs.find((input) => input.name === name)?.default) || '';

export function valuesOf(task: SelectedTask): Values {
  const options = optionsOf(task.taskName);
  const special = isSpecial(task.taskName);
  const value = (key: string): OptionValue | undefined =>
    task.optionValues[key] ?? (options[key] && createDefaultOptionValue(options[key]));
  const cases = (key: string) => {
    const option = options[key];
    return option && 'cases' in option ? option.cases : [];
  };
  const pick = (key: string) => {
    const got = value(key);
    if (got?.type === 'switch') return got.value ? 'Yes' : 'No';
    return got?.type === 'select' ? got.caseName : '';
  };
  return {
    pick,
    label: (key) => {
      const picked = cases(key).find((item) => item.name === pick(key));
      return textOf(picked?.label, special) || picked?.name || '';
    },
    text: (key, input) => {
      const got = value(key);
      return got?.type === 'input' ? (got.values[input] ?? usual(options[key], input)) : '';
    },
    ticked: (key) => {
      const got = value(key);
      const names = got?.type === 'checkbox' ? got.caseNames : [];
      const picked = cases(key).filter((item) => names.includes(item.name));
      return {
        names: picked.map((item) => item.name),
        labels: picked.map((item) => textOf(item.label, special) || item.name),
        all: picked.length > 0 && picked.length === cases(key).length,
      };
    },
  };
}

/** 填写的内容不符合要求的第一个选项的名称 */
export function unfilled(task: SelectedTask): string {
  const options = optionsOf(task.taskName);
  const look = (keys: string[]): string => {
    for (const key of keys) {
      const option = options[key];
      if (!option) continue;
      const value = task.optionValues[key] ?? createDefaultOptionValue(option);
      if (option.type === 'input' && value.type === 'input') {
        const wrong = option.inputs.find(
          ({ name, verify }) =>
            verify && !new RegExp(verify).test(value.values[name] ?? usual(option, name)),
        );
        if (wrong) return wrong.label ?? wrong.name;
      }
      const inside = look(
        getSelectedCasesWithOptions(option, value).flatMap((item) => item.option ?? []),
      );
      if (inside) return inside;
    }
    return '';
  };
  return look(definitionOf(task.taskName)?.option ?? []);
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

/** 「添加步骤」中的分组。每个任务属于 interface.json 中的一个分组 */
export function groups(): Group[] {
  const pi = useAppStore.getState().projectInterface;
  const shown = (pi?.task ?? []).filter((task) => !jobOf(task.name).hidden);
  return [
    ...(pi?.group ?? []).map((group) => ({
      name: group.name,
      label: group.label ?? group.name,
      tasks: shown.filter((task) => task.group?.includes(group.name)).map((task) => task.name),
    })),
    { name: 'Control', label: '流程控制', tasks: Object.keys(MXU_SPECIAL_TASKS) },
  ].filter((group) => group.tasks.length);
}

export const listTasks = () => groups().find((group) => group.name === LIST_GROUP)?.tasks ?? [];
