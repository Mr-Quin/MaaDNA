import { useState } from 'react';
import clsx from 'clsx';
import { Plus, X } from 'lucide-react';
import { generateId } from '@/stores/helpers';
import { useAppStore } from '@/stores/appStore';
import type { Instance, SchedulePolicy } from '@/types/interface';
import { useCannotRunHere } from './remote';
import { DAYS, WEEK } from './time';
import { ICON } from './ui';

/** 说明定时在什么情况下运行 */
export function PolicyAbout() {
  return useCannotRunHere() ? (
    <span className="warn">
      这台电脑不能运行游戏，定时不会执行。请连接运行游戏的电脑，在它的界面中设置定时。
    </span>
  ) : (
    '到达时间后自动运行。电脑需要开机，并保持 MaaDNA 打开。'
  );
}

const change = (id: string, edit: (policies: SchedulePolicy[]) => SchedulePolicy[]) => {
  const { instances, updateInstance } = useAppStore.getState();
  const policies = instances.find((i) => i.id === id)?.schedulePolicies ?? [];
  updateInstance(id, { schedulePolicies: edit(policies) });
};

export function addPolicy(id: string) {
  const policy: SchedulePolicy = {
    id: generateId(),
    name: '定时',
    enabled: true,
    weekdays: [0, 1, 2, 3, 4, 5, 6],
    times: ['05:10'],
  };
  change(id, (policies) => [...policies, policy]);
  return policy.id;
}

export const editPolicy = (id: string, policyId: string, updates: Partial<SchedulePolicy>) =>
  change(id, (policies) =>
    policies.map((policy) => (policy.id === policyId ? { ...policy, ...updates } : policy)),
  );

export const removePolicy = (id: string, policyId: string) =>
  change(id, (policies) => policies.filter((policy) => policy.id !== policyId));

/** 换成运行另一个工作流 */
export function movePolicy(from: string, to: string, policy: SchedulePolicy) {
  removePolicy(from, policy.id);
  change(to, (policies) => [...policies, policy]);
}

export function PolicyEditor({ instance, policy }: { instance: Instance; policy: SchedulePolicy }) {
  const [draft, setDraft] = useState('');
  const { weekdays, times } = policy;
  const edit = (updates: Partial<SchedulePolicy>) => editPolicy(instance.id, policy.id, updates);
  const time = draft.slice(0, 5);

  return (
    <div className="edit">
      <div className="days" role="group" aria-label="重复日期">
        {WEEK.map((day) => (
          <button
            key={day}
            type="button"
            className={clsx('chip', weekdays.includes(day) && 'on')}
            aria-pressed={weekdays.includes(day)}
            onClick={() =>
              edit({
                weekdays: weekdays.includes(day)
                  ? weekdays.filter((d) => d !== day)
                  : [...weekdays, day].sort(),
              })
            }
          >
            {DAYS[day]}
          </button>
        ))}
      </div>
      <div className="days">
        {times.map((at) => (
          <button
            key={at}
            type="button"
            className="chip num"
            title="删除此时间"
            aria-label={`删除 ${at}`}
            onClick={() => edit({ times: times.filter((t) => t !== at) })}
          >
            {at}
            <X {...ICON} size={12} />
          </button>
        ))}
        <input
          type="time"
          className="in"
          style={{ width: 116 }}
          aria-label="时间"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
        <button
          type="button"
          className="chip"
          disabled={!time || times.includes(time)}
          onClick={() => {
            edit({ times: [...times, time].sort() });
            setDraft('');
          }}
        >
          <Plus {...ICON} />
          添加时间
        </button>
      </div>
      {(!weekdays.length || !times.length) && (
        <p className="s warn">{weekdays.length ? '请添加时间。' : '请选择日期。'}</p>
      )}
    </div>
  );
}
