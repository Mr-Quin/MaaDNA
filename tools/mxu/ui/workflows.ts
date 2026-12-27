import { toast } from 'sonner';
import { useAppStore } from '@/stores/appStore';
import {
  convertPresetOptionValue,
  createDefaultOptionValue,
  generateId,
  sanitizeOptionValues,
} from '@/stores/helpers';
import type { Instance, PresetItem, SelectedTask } from '@/types/interface';
import { mapNeeds, renewIds, tidyNeeds } from '@/utils/stepNeeds';
import { getImportErrorType, importTabConfigFromFile } from '@/utils/tabExportImport';
import { MXU_LAUNCH_TASK_NAME } from '@/types/specialTasks';
import { LIST_GROUP } from './jobs';
import { hideResult } from './run';
import { definitionOf, listTasks, newStep, optionsOf, plain } from './steps';
import { openPanel, openWorkflow, useUi } from './ui';

const store = () => useAppStore.getState();
const presets = () => store().projectInterface?.preset ?? [];
export const find = (id: string) => store().instances.find((i) => i.id === id);

/** 工具和更新清单在自己的实例里运行，不显示在工作流中 */
export const isWorkflow = ({ origin }: Instance) => !origin?.tools && !origin?.lists;

/** 带「预设」标签时显示的名称，不需要再用括号区分 */
export function labelOf({ name, origin }: Instance) {
  const preset = presets().find((p) => p.name === origin?.preset);
  return preset?.label ?? name;
}

/** 按名称启动时用。更新清单不在列表中，以前叫「更新全部清单」，已有的计划任务可能还在用这个名称 */
export function findNamed(name: string) {
  const { instances } = store();
  return (
    instances.find((i) => isWorkflow(i) && i.name === name) ??
    instances.find((i) => i.origin?.lists && ['更新清单', '更新全部清单'].includes(name))
  );
}

export const isBusy = (instance: Instance) => {
  const { instanceStarting, startingElsewhere } = store();
  return (
    instance.isRunning ||
    Boolean(instanceStarting[instance.id]) ||
    startingElsewhere.includes(instance.id)
  );
};

function splice<T>(list: T[], at: number, remove: number, ...add: T[]) {
  const changed = [...list];
  changed.splice(at, remove, ...add);
  return changed;
}

const blank = (name: string, selectedTasks: SelectedTask[]): Instance => ({
  id: generateId(),
  name,
  selectedTasks,
  isRunning: false,
});

const put = (instance: Instance) =>
  useAppStore.setState((state) => ({ instances: [...state.instances, instance] }));

function presetSteps(preset: PresetItem): SelectedTask[] {
  const steps = (preset.task ?? []).map((item) => {
    if (!definitionOf(item.name)) return undefined;
    const step = newStep(item.name);
    for (const [key, given] of Object.entries(item.option ?? {})) {
      const value = convertPresetOptionValue(key, given, optionsOf(item.name));
      if (value) step.optionValues[key] = value;
    }
    return { ...step, enabled: item.enabled !== false };
  });
  return steps.flatMap((step, i) => {
    if (!step) return [];
    const needs = mapNeeds(preset.task![i].needs, (at) => steps[Number(at)]?.id);
    return [needs ? { ...step, needs } : step];
  });
}

/**
 * 步骤和选项都相同的工作流，结果相同。旧版本保存的步骤可能缺少新的选项，或者还有已经删除的，
 * 所以都按现在的定义比较。与默认值相同的选项不计。
 */
function contentOf(all: SelectedTask[]) {
  const steps = all.filter((step) => definitionOf(step.taskName));
  const needsOf = ({ needs }: SelectedTask) =>
    needs
      ?.map(({ step, on }) => [steps.findIndex(({ id }) => id === step), ...[...(on ?? [])].sort()])
      .filter(([at]) => at !== -1)
      .sort();
  return JSON.stringify(
    steps.map((step) => {
      const options = optionsOf(step.taskName);
      const changed = Object.entries(sanitizeOptionValues(step.optionValues, options))
        .filter(([key]) => options[key])
        .map(([key, value]) => [key, plain(value), plain(createDefaultOptionValue(options[key]))])
        .filter(([, value, usual]) => JSON.stringify(value) !== JSON.stringify(usual))
        .map(([key, value]) => [key, value])
        .sort();
      const needs = needsOf(step);
      const own = needs?.length ? [needs] : [];
      return [step.taskName, step.customName ?? '', step.enabled, changed, ...own];
    }),
  );
}

export function isChanged(instance: Instance) {
  const shipped = instance.origin?.shipped;
  return shipped !== undefined && contentOf(shipped) !== contentOf(instance.selectedTasks);
}

/** 和自己的工作流重名时要能区分开 */
function presetName({ name, label = name }: PresetItem, id?: string) {
  const taken = store().instances.some(
    (i) => i.id !== id && isWorkflow(i) && !i.origin && i.name === label,
  );
  return taken ? `${label}（预设）` : label;
}

const asPreset = (preset: PresetItem) => {
  const selectedTasks = presetSteps(preset);
  return { selectedTasks, origin: { preset: preset.name, shipped: selectedTasks } };
};

/** 旧版本的预设里，默认关闭的步骤和它们的选项 */
const ONCE_OFF: Record<string, Record<string, string>> = {
  Advice: {},
  Nightbook: {},
  ForgeMake: { ForgeMakeMode: '直接铸造' },
  Unlock: { UnlockMode: '直接解锁' },
};

/** 新旧版本的预设里，只有一边有的步骤 */
const NOT_IN_BOTH = ['Advice', 'Teleport'];

/** 关闭的步骤是不是旧版本的预设自带的，用户没有设置过 */
function leftover(step: SelectedTask) {
  const given = ONCE_OFF[step.taskName];
  if (!given) return false;
  const usual = { ...newStep(step.taskName), enabled: false };
  const set = structuredClone(usual);
  for (const [key, caseName] of Object.entries(given))
    set.optionValues[key] = { type: 'select', caseName };
  return [usual, set].some((known) => contentOf([known]) === contentOf([step]));
}

/** 更新清单曾经是一个预设。没有改过也没有定时的直接接着用，其他的留给用户 */
function prepareLists() {
  const { instances, autoStartInstanceId, updateInstance } = store();
  const lists =
    instances.find((i) => i.origin?.lists) ??
    instances.find(
      (i) =>
        i.origin?.preset === LIST_GROUP &&
        !isChanged(i) &&
        i.id !== autoStartInstanceId &&
        !i.preActions?.length &&
        !i.schedulePolicies?.length,
    );
  const fresh = {
    name: '更新清单',
    selectedTasks: listTasks().map(newStep),
    schedulePolicies: undefined,
    origin: { lists: true as const },
  };
  if (!lists) put({ ...blank(fresh.name, []), ...fresh });
  else if (
    !isBusy(lists) &&
    (!lists.origin?.lists || contentOf(lists.selectedTasks) !== contentOf(fresh.selectedTasks))
  )
    updateInstance(lists.id, fresh);
}

/**
 * 让每个预设都有对应的工作流。没有改过的预设跟随新版本，改过的保留。
 * 旧版本的标签页没有记录来自哪个预设，名称和开启的步骤都相同时才算，其他的都是用户自己的。
 */
export function preparePresets() {
  prepareLists();
  for (const { id, origin } of store().instances)
    if (origin?.preset && !presets().some((preset) => preset.name === origin.preset))
      store().updateInstance(id, { origin: undefined });

  for (const preset of presets()) {
    const fresh = asPreset(preset);
    const running = (list: SelectedTask[]) =>
      contentOf(list.filter((step) => step.enabled && !NOT_IN_BOTH.includes(step.taskName)));
    const current =
      store().instances.find((i) => i.origin?.preset === preset.name) ??
      store().instances.find(
        (i) =>
          !i.origin &&
          i.name === (preset.label ?? preset.name) &&
          running(i.selectedTasks) === running(fresh.selectedTasks),
      );
    if (!current) {
      put({ ...blank(presetName(preset), []), ...fresh });
      continue;
    }
    if (isBusy(current)) continue;
    const name = presetName(preset, current.id);
    if (current.name !== name) store().updateInstance(current.id, { name });
    if (!current.origin) {
      const own = current.selectedTasks.some((step) => !step.enabled && !leftover(step));
      store().updateInstance(current.id, own ? { origin: fresh.origin } : fresh);
    } else if (
      !isChanged(current) &&
      (contentOf(current.selectedTasks) !== contentOf(fresh.selectedTasks) ||
        current.selectedTasks.some((step) => !definitionOf(step.taskName)))
    ) {
      store().updateInstance(current.id, fresh);
    }
  }
  const { activeInstanceId, instances } = store();
  const active = instances.find((i) => i.id === activeInstanceId);
  if (!active || !isWorkflow(active)) {
    const first = instances.find(isWorkflow);
    if (first) store().setActiveInstance(first.id);
  }
}

export function editSteps(id: string, change: (steps: SelectedTask[]) => SelectedTask[]) {
  const before = find(id)?.selectedTasks;
  if (!before) return;
  store().updateInstance(id, { selectedTasks: change([...before]) });
  hideResult(id);
}

const undoable = (text: string, undo: () => void) =>
  toast(text, { duration: 10_000, action: { label: '撤销', onClick: undo } });

/** 撤销时这个工作流可能正在运行 */
function whileIdle(id: string, undo: () => void) {
  const instance = find(id);
  if (instance && isBusy(instance)) toast.info('运行中不能修改步骤');
  else if (instance) undo();
}

export function addSteps(id: string, at: number, names: string[]) {
  editSteps(id, (steps) => splice(steps, at, 0, ...names.map(newStep)));
  openPanel({ kind: 'add', at: at + names.length });
}

export const usablePresets = presets;

/** 把预设的步骤放进空的工作流 */
export function copyPresetSteps(id: string, name: string) {
  const preset = presets().find((p) => p.name === name);
  if (!preset) return;
  const steps = presetSteps(preset);
  editSteps(id, () => steps);
  openPanel({ kind: 'add', at: steps.length });
}

export function removeStep(id: string, stepId: string) {
  const steps = find(id)?.selectedTasks ?? [];
  const at = steps.findIndex((step) => step.id === stepId);
  if (at < 0) return;
  const left = tidyNeeds(splice(steps, at, 1));
  // 以它为条件的步骤失去了条件，撤销时一起恢复，之后又改过的除外
  const restore = (step: SelectedTask) => {
    const before = steps.find((other) => other.id === step.id)?.needs;
    const after = left.find((other) => other.id === step.id)?.needs;
    return step.needs === after && after !== before ? { ...step, needs: before } : step;
  };
  editSteps(id, () => left);
  openPanel(undefined);
  undoable('步骤已删除', () =>
    whileIdle(id, () =>
      editSteps(id, (now) =>
        now.some((step) => step.id === stepId)
          ? now
          : tidyNeeds(splice(now.map(restore), at, 0, steps[at])),
      ),
    ),
  );
}

export function toggleStep(id: string, stepId: string) {
  editSteps(id, (steps) =>
    steps.map((step) => (step.id === stepId ? { ...step, enabled: !step.enabled } : step)),
  );
}

/** 把步骤移到第 gap 个空位，0 是最前面 */
export function moveStep(id: string, stepId: string, gap: number) {
  const steps = find(id)?.selectedTasks ?? [];
  const from = steps.findIndex((step) => step.id === stepId);
  const to = gap > from ? gap - 1 : gap;
  if (from < 0 || to === from || to < 0 || to >= steps.length) return;
  const put = (list: SelectedTask[], at: number) => {
    const now = list.findIndex((step) => step.id === stepId);
    return now < 0 ? list : splice(splice(list, now, 1), at, 0, list[now]);
  };
  editSteps(id, (list) => put(list, to));
  undoable('步骤已移动', () => whileIdle(id, () => editSteps(id, (list) => put(list, from))));
}

export function copyStep(id: string, stepId: string) {
  editSteps(id, (steps) => {
    const at = steps.findIndex((step) => step.id === stepId);
    // 条件指向的仍是原来的步骤
    const copy = { ...structuredClone(steps[at]), id: generateId() };
    openPanel({ kind: 'step', id: copy.id });
    return splice(steps, at + 1, 0, copy);
  });
}

function unusedName(name: string) {
  const used = new Set(store().instances.map((i) => i.name));
  let unused = name;
  for (let n = 2; used.has(unused); n++) unused = `${name} ${n}`;
  return unused;
}

export function createWorkflow() {
  const instance = blank(unusedName('未命名工作流'), []);
  put(instance);
  openWorkflow(instance.id);
  openPanel({ kind: 'add', at: 0 });
  useUi.setState({ listOpen: true, naming: instance.id });
}

/** 复制为自己的工作流。定时不复制，否则会在同一时间运行两次 */
export function copyWorkflow(source: Instance) {
  const instance: Instance = {
    ...blank(unusedName(source.name), renewIds(structuredClone(source.selectedTasks))),
    preActions: structuredClone(source.preActions),
  };
  put(instance);
  openWorkflow(instance.id);
  useUi.setState({ listOpen: true, naming: instance.id });
}

const UNREADABLE = {
  invalid_format: '文件中没有工作流',
  project_mismatch: '这是其他程序的配置',
  unsupported_version: '文件由更新的版本导出，请先更新 MaaDNA',
};

/** 从文件导入。文件可能来自其他人，会运行程序时要告诉用户 */
export async function importWorkflow() {
  try {
    const got = await importTabConfigFromFile(store().projectInterface?.name ?? '');
    if (!got) return;
    const { selectedTasks, preActions } = got.payload;
    const known = selectedTasks.filter((task) => definitionOf(task.taskName));
    const steps = known.map((task) => {
      const step = newStep(task.taskName);
      const values = sanitizeOptionValues(task.optionValues, optionsOf(task.taskName));
      return {
        ...step,
        id: task.id,
        customName: task.customName,
        enabled: task.enabled,
        optionValues: { ...step.optionValues, ...values },
        needs: task.needs,
      };
    });
    const instance = { ...blank(unusedName(got.tabName), renewIds(steps)), preActions };
    put(instance);
    openWorkflow(instance.id);
    useUi.setState({ listOpen: true });
    const left = selectedTasks.length - known.length;
    if (preActions?.length || steps.some((step) => step.taskName === MXU_LAUNCH_TASK_NAME))
      toast.warning('此工作流会运行电脑上的程序，请先检查再运行');
    if (left) toast.warning(`有 ${left} 个步骤无法识别，没有导入`);
  } catch (e) {
    toast.error(`无法导入工作流：${UNREADABLE[getImportErrorType(e) ?? 'invalid_format']}`);
  }
}

export function removeWorkflow(instance: Instance) {
  const at = store().instances.indexOf(instance);
  const startsAlone = store().autoStartInstanceId === instance.id;
  const { autoRunOnLaunch } = store();
  store().removeInstance(instance.id);
  const next = store().instances.find(isWorkflow);
  if (next) openWorkflow(next.id);
  undoable('工作流已删除', () => {
    // 可能已经从「恢复已删除的」中恢复了
    if (!store().recentlyClosed.some((closed) => closed.id === instance.id)) return;
    useAppStore.setState((state) => ({
      instances: splice(state.instances, at, 0, instance),
      recentlyClosed: state.recentlyClosed.filter((closed) => closed.id !== instance.id),
      ...(startsAlone && {
        autoStartInstanceId: instance.id,
        autoRunOnLaunch,
        autoStartRemovedInstanceName: undefined,
      }),
    }));
    openWorkflow(instance.id);
  });
}

/** 恢复之前删除的工作流 */
export function reopenWorkflow(id: string) {
  const restored = store().reopenRecentlyClosed(id);
  if (restored) openWorkflow(restored);
}

export function restorePreset(instance: Instance) {
  const preset = presets().find((p) => p.name === instance.origin?.preset);
  if (!preset) return;
  const { selectedTasks, origin } = instance;
  store().updateInstance(instance.id, asPreset(preset));
  openPanel(undefined);
  hideResult(instance.id);
  undoable('已恢复预设', () =>
    whileIdle(instance.id, () => store().updateInstance(instance.id, { selectedTasks, origin })),
  );
}

/** 工具用的实例和步骤，没有时创建 */
export function toolStep(taskName: string) {
  let tools = store().instances.find((i) => i.origin?.tools);
  if (!tools) {
    tools = { ...blank('工具', []), origin: { tools: true } };
    put(tools);
  }
  let step = tools.selectedTasks.find((task) => task.taskName === taskName);
  if (!step) {
    step = { ...newStep(taskName), enabled: false };
    store().updateInstance(tools.id, { selectedTasks: [...tools.selectedTasks, step] });
  }
  return { id: tools.id, step };
}
