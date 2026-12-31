import {
  closestCenter,
  DndContext,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core';
import { SortableContext, sortableKeyboardCoordinates } from '@dnd-kit/sortable';
import { Plus, Trash2 } from 'lucide-react';
import { ActionItem } from '@/components/ActionItem';
import { useAppStore } from '@/stores/appStore';
import type { Instance } from '@/types/interface';
import { IconButton, PanelHead, Switch } from './parts';
import { addPolicy, editPolicy, PolicyAbout, PolicyEditor, removePolicy } from './policies';
import { useCannotRunHere } from './remote';
import { scheduleText } from './time';
import { ICON } from './ui';
import { addProgram } from './workflows';

/** 工作流什么时候运行，以及运行前先打开的程序 */
export function StartPanel({ instance, locked }: { instance: Instance; locked: boolean }) {
  const { id, schedulePolicies = [], preActions = [] } = instance;
  const idle = useCannotRunHere();
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
  const placeOf = (key: unknown) => preActions.findIndex((action) => action.id === key);
  const move = ({ active, over }: DragEndEvent) => {
    if (over && over.id !== active.id)
      useAppStore.getState().reorderPreActions(id, placeOf(active.id), placeOf(over.id));
  };

  return (
    <aside className="panel p2" aria-label="运行方式">
      <PanelHead title="运行方式" />
      <div>
        <h2>定时运行</h2>
        <p className="s dim">
          <PolicyAbout />
        </p>
        {schedulePolicies.map((policy) => (
          <div key={policy.id} className="sect wide">
            <div className="row">
              <b className="s grow">{scheduleText(policy) || '尚未设置时间'}</b>
              <Switch
                on={policy.enabled}
                label={policy.enabled ? '关闭定时' : '开启定时'}
                onChange={() => editPolicy(id, policy.id, { enabled: !policy.enabled })}
              />
              <IconButton
                icon={Trash2}
                label="删除定时"
                onClick={() => removePolicy(id, policy.id)}
              />
            </div>
            <PolicyEditor instance={instance} policy={policy} />
          </div>
        ))}
        <button
          type="button"
          className="chip"
          style={{ marginTop: 12 }}
          disabled={idle}
          onClick={() => addPolicy(id)}
        >
          <Plus {...ICON} />
          添加定时
        </button>

        <div className="sect wide">
          <h2>运行前打开的程序</h2>
          <p className="s dim">
            连接游戏前依次打开。要自动启动游戏，请选择游戏程序，MaaDNA 不会点击启动器的开始按钮。
          </p>
          <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={move}>
            <SortableContext items={preActions.map((action) => action.id)}>
              {preActions.map((action, index) => (
                <ActionItem
                  key={action.id}
                  instanceId={id}
                  action={action}
                  disabled={locked}
                  canReorder={!locked && preActions.length > 1}
                  index={index}
                  total={preActions.length}
                />
              ))}
            </SortableContext>
          </DndContext>
          {!locked && (
            <div>
              <button type="button" className="chip" onClick={() => addProgram(id)}>
                <Plus {...ICON} />
                添加程序
              </button>
            </div>
          )}
        </div>
      </div>
    </aside>
  );
}
