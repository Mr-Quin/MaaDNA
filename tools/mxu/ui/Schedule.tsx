import { useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { useAppStore } from '@/stores/appStore';
import { IconButton, PageHead, Select, Switch } from './parts';
import {
  addPolicy,
  editPolicy,
  movePolicy,
  PolicyAbout,
  PolicyEditor,
  removePolicy,
} from './policies';
import { useCannotRunHere } from './remote';
import { scheduleText } from './time';
import { ICON } from './ui';
import { isWorkflow } from './workflows';

export function SchedulePage() {
  const workflows = useAppStore((s) => s.instances).filter(isWorkflow);
  const idle = useCannotRunHere();
  const [open, setOpen] = useState<string>();
  const list = workflows
    .flatMap((instance) =>
      (instance.schedulePolicies ?? []).map((policy) => ({ instance, policy })),
    )
    .sort((a, b) => (a.policy.times[0] ?? '').localeCompare(b.policy.times[0] ?? ''));
  const names = workflows.map(({ id, name }) => ({ value: id, label: name }));

  return (
    <main className="main">
      <PageHead title="定时" about={<PolicyAbout />}>
        <button
          type="button"
          className="chip"
          disabled={!workflows.length || idle}
          onClick={() => setOpen(addPolicy(workflows[0].id))}
        >
          <Plus {...ICON} />
          添加定时
        </button>
      </PageHead>
      <div className="pg">
        {list.length ? (
          <div className="list">
            {list.map(({ instance, policy }) => {
              const editing = open === policy.id;
              return (
                <div key={policy.id} className="item">
                  <button
                    type="button"
                    className="grow row"
                    aria-expanded={editing}
                    onClick={() => setOpen(editing ? undefined : policy.id)}
                  >
                    <b className="num when">{scheduleText(policy) || '尚未设置时间'}</b>
                    <span className="grow cut">运行「{instance.name}」</span>
                  </button>
                  <Switch
                    on={policy.enabled}
                    label={policy.enabled ? '关闭定时' : '开启定时'}
                    onChange={() =>
                      editPolicy(instance.id, policy.id, { enabled: !policy.enabled })
                    }
                  />
                  <IconButton
                    icon={Trash2}
                    label="删除定时"
                    onClick={() => removePolicy(instance.id, policy.id)}
                  />
                  {editing && (
                    <div className="edit">
                      <div>
                        <Select
                          label="运行的工作流"
                          value={instance.id}
                          options={names}
                          onChange={(to) => movePolicy(instance.id, to, policy)}
                        />
                      </div>
                      <PolicyEditor instance={instance} policy={policy} />
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        ) : (
          <p className="dim">还没有定时。</p>
        )}
      </div>
    </main>
  );
}
