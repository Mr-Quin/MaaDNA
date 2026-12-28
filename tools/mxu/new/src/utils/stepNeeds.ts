import { generateId } from '@/stores/helpers';
import type { StepNeed } from '@/types/interface';

interface Step {
  id: string;
  needs?: StepNeed[];
}

/** 换掉条件中的步骤 ID，idOf 找不到的条件会去掉。一个条件都没有时，按列表顺序运行 */
export function mapNeeds(
  needs: StepNeed[] | undefined,
  idOf: (step: string) => string | undefined,
): StepNeed[] | undefined {
  const kept = (needs ?? []).flatMap((need) => {
    const step = idOf(need.step);
    return step === undefined ? [] : [{ step, ...(need.on?.length && { on: need.on }) }];
  });
  return kept.length ? kept : undefined;
}

/** 去掉指向其他列表或已删除的步骤的条件 */
export function tidyNeeds<T extends Step>(steps: T[]): T[] {
  const ids = new Set(steps.map((step) => step.id));
  const known = (id: string) => (ids.has(id) ? id : undefined);
  return steps.map((step) => (step.needs ? { ...step, needs: mapNeeds(step.needs, known) } : step));
}

/** 复制出来的步骤要有新的 ID，它们之间的条件跟着更换 */
export function renewIds<T extends Step>(steps: T[]): T[] {
  const fresh = steps.map((step) => ({ ...step, id: generateId() }));
  const renewed = new Map(steps.map((step, i) => [step.id, fresh[i].id]));
  return fresh.map((step) =>
    step.needs ? { ...step, needs: mapNeeds(step.needs, (id) => renewed.get(id)) } : step,
  );
}
