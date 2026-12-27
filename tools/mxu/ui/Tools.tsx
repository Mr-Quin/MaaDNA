import { useState } from 'react';
import { toast } from 'sonner';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { useAppStore } from '@/stores/appStore';
import { useBlock, useLatch } from './block';
import { PageHead } from './parts';
import { progressOf } from './progress';
import { engine, useRun } from './run';
import { nameOf } from './steps';
import { StepOptions } from './StepPanel';
import { find, isBusy, toolStep } from './workflows';

const TOOLS = [
  { name: 'Assist', about: '在你操作游戏时自动拾取、跳过对话和解锁机关。', options: true },
  { name: 'Session', about: '允许本机的智能体操作游戏，直到你停止。' },
];

/** 返回没能开始的原因 */
export async function runTool(taskName: string) {
  const { id, step } = toolStep(taskName);
  const instance = find(id);
  if (instance) await engine.start(instance, { singleTaskId: step.id });
  const { failed } = useRun.getState();
  return failed?.id === id ? failed.text : '';
}

async function unlock() {
  const problem = await runTool('LiftStop');
  if (problem) toast.error(`未能解除锁定，请先打开游戏。${problem}`);
}

/** 解除反作弊锁定前再确认一次 */
export function UnlockDialog({ onClose }: { onClose: () => void }) {
  return (
    <ConfirmDialog
      open
      title="解除反作弊锁定"
      message="解除后可以重新运行任务。请先在游戏中确认反作弊提示已消失，并且游戏运行正常。"
      cancelText="取消"
      confirmText="解除锁定"
      destructive
      onCancel={onClose}
      onConfirm={() => {
        onClose();
        void unlock();
      }}
    />
  );
}

export function ToolsPage() {
  const tools = useAppStore((s) => s.instances.find((i) => i.origin?.tools));
  const statuses = useAppStore((s) => (tools ? s.instanceTaskRunStatus[tools.id] : undefined));
  const [asking, setAsking] = useState(false);
  const { stopping, failed } = useRun();
  const { locked } = useLatch();
  const block = useBlock(tools?.id);
  const busy = tools && isBusy(tools);
  const { steps, at } = tools ? progressOf(tools, statuses) : { steps: [], at: 0 };
  const running = tools?.isRunning ? steps[at]?.taskName : undefined;

  return (
    <main className="main">
      <PageHead title="工具" about="不属于工作流的功能，可随时单独使用。" />
      <div className="pg">
        {block && !locked && <p className="s warn">{block.text}</p>}
        {tools && failed?.id === tools.id && (
          <p className="s bad" role="alert">
            未能开始运行：{failed.text}
          </p>
        )}
        <div className="list">
          {TOOLS.map(({ name, about, options }) => (
            <div key={name} className="item">
              <span className="grow">
                <b>{nameOf({ taskName: name })}</b>
                <p className="s dim">{running === name ? '正在运行。' : about}</p>
              </span>
              {running === name ? (
                <button
                  type="button"
                  className="chip bad"
                  disabled={stopping}
                  onClick={() => void engine.stop(tools!.id)}
                >
                  停止
                </button>
              ) : (
                <button
                  type="button"
                  className="chip"
                  disabled={Boolean(block) || busy}
                  onClick={() => void runTool(name)}
                >
                  开始
                </button>
              )}
              {options && <ToolOptions taskName={name} disabled={Boolean(busy)} />}
            </div>
          ))}
          <div className="item">
            <span className="grow">
              <b>解除反作弊锁定</b>
              <p className={locked ? 's bad' : 's dim'}>
                {locked ? '检测到反作弊提示，所有任务已停止并锁定。' : '当前没有锁定。'}
              </p>
            </span>
            <button
              type="button"
              className="chip"
              disabled={!locked || busy}
              onClick={() => setAsking(true)}
            >
              解除
            </button>
          </div>
        </div>
      </div>
      {asking && <UnlockDialog onClose={() => setAsking(false)} />}
    </main>
  );
}

function ToolOptions({ taskName, disabled }: { taskName: string; disabled: boolean }) {
  const [open, setOpen] = useState(false);
  const step = useAppStore((s) =>
    s.instances
      .find((i) => i.origin?.tools)
      ?.selectedTasks.find((task) => task.taskName === taskName),
  );
  const id = useAppStore((s) => s.instances.find((i) => i.origin?.tools)?.id);
  return (
    <div className="edit">
      <div>
        <button
          type="button"
          className="link s"
          aria-expanded={open}
          onClick={() => {
            toolStep(taskName);
            setOpen(!open);
          }}
        >
          {open ? '收起选项' : '选择辅助功能'}
        </button>
      </div>
      {open && step && id && <StepOptions instanceId={id} step={step} disabled={disabled} />}
    </div>
  );
}
