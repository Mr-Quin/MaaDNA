import { useRef, useState, type FormEvent } from 'react';
import { X } from 'lucide-react';
import clsx from 'clsx';
import { TextInput } from '@/components/FormControls';
import { ModalPortal, useModalFocusTrap } from '@/components/ui/Modal';
import { removeMachine, saveMachine, selectTarget, useRemoteStore, type Machine } from './remote';

const BUTTON = 'px-3 py-1.5 text-sm rounded-lg transition-colors shrink-0';
const PLAIN = clsx(BUTTON, 'bg-bg-tertiary hover:bg-bg-hover text-text-primary');
const MAIN = clsx(BUTTON, 'accent-action');

const FIELDS = [
  {
    key: 'host',
    label: 'SSH 地址',
    hint: '主机名、IP 地址或「用户名@地址」。请先配置 SSH 密钥，并在终端中成功连接一次。',
    placeholder: 'me@my-pc',
  },
  { key: 'name', label: '名称', hint: '', placeholder: '留空则使用 SSH 地址' },
  {
    key: 'folder',
    label: '程序目录',
    hint: '一般不用填写。首次连接时会自动安装 MaaDNA，并创建一个用于启动它的计划任务。如果要使用已安装在别处的 MaaDNA，请填写 MaaDNA.exe 所在文件夹的完整路径。',
    placeholder: '自动安装',
  },
] as const;

function MachineForm({ machine, onClose }: { machine?: Machine; onClose: () => void }) {
  const [draft, setDraft] = useState<Machine>(machine ?? { name: '', host: '', folder: '' });
  const [problem, setProblem] = useState('');

  const finish = async (work: Promise<string | void>) => {
    try {
      const said = await work;
      if (said) setProblem(said);
      else onClose();
    } catch (e) {
      setProblem(`操作失败：${e}`);
    }
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void finish(saveMachine(draft, machine?.name ?? ''));
  };

  return (
    <form
      onSubmit={submit}
      // macOS 会自动改大小写和拼写，SSH 地址和路径不能改
      autoCapitalize="none"
      autoCorrect="off"
      autoComplete="off"
      spellCheck={false}
      className="space-y-3"
    >
      {FIELDS.map(({ key, label, hint, placeholder }) => (
        <label key={key} className="block space-y-1">
          <span className="text-sm text-text-primary">{label}</span>
          <TextInput
            value={draft[key]}
            onChange={(value) => setDraft({ ...draft, [key]: value })}
            placeholder={placeholder}
            className="w-full"
          />
          {hint && <span className="block text-xs text-text-muted">{hint}</span>}
        </label>
      ))}
      {problem && (
        <p role="alert" className="text-sm text-error">
          {problem}
        </p>
      )}
      <div className="flex gap-2">
        <button type="submit" className={MAIN}>
          保存
        </button>
        <button type="button" onClick={onClose} className={PLAIN}>
          取消
        </button>
        {machine && (
          <button
            type="button"
            onClick={() => void finish(removeMachine(machine.name))}
            className={clsx(BUTTON, 'ml-auto text-error hover:bg-error/10')}
          >
            删除
          </button>
        )}
      </div>
    </form>
  );
}

/** 添加、编辑和选择远程电脑 */
export function RemoteDialog() {
  const machines = useRemoteStore((s) => s.machines);
  // 空的是正在添加。还没有添加过时直接显示表单
  const [editing, setEditing] = useState(machines.length ? undefined : '');
  const panel = useRef<HTMLDivElement>(null);
  const leave = () => useRemoteStore.setState({ managing: false });
  useModalFocusTrap({ containerRef: panel, onEscape: leave });

  const close = () => {
    if (useRemoteStore.getState().machines.length) setEditing(undefined);
    else leave();
  };
  const control = (name: string) => {
    selectTarget(name);
    leave();
  };

  return (
    <ModalPortal>
      <div
        className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm"
        onMouseDown={(e) => {
          if (e.target === e.currentTarget && editing === undefined) leave();
        }}
      >
        <div
          ref={panel}
          role="dialog"
          aria-modal="true"
          aria-label="远程电脑"
          className="w-full max-w-lg max-h-[85vh] bg-bg-secondary rounded-xl border border-border shadow-2xl overflow-hidden flex flex-col"
        >
          <div className="px-5 py-4 flex items-start gap-4 border-b border-border shrink-0">
            <div className="flex-1">
              <h3 className="text-sm font-semibold text-text-primary">远程电脑</h3>
              <p className="mt-1 text-xs text-text-secondary">
                在本机查看和控制另一台电脑上的 MaaDNA，任务在那台电脑上运行。
              </p>
            </div>
            <button
              onClick={leave}
              title="关闭"
              className="p-1 rounded-md text-text-secondary hover:bg-bg-hover transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="px-5 py-4 overflow-auto space-y-4">
            {machines.map((machine) =>
              editing === machine.name ? (
                <MachineForm key={machine.name} machine={machine} onClose={close} />
              ) : (
                <div key={machine.name} className="flex items-center gap-2">
                  <div className="flex-1 min-w-0">
                    <div className="text-sm font-medium text-text-primary truncate">
                      {machine.name}
                    </div>
                    <div className="text-xs text-text-muted truncate">{machine.host}</div>
                  </div>
                  <button onClick={() => setEditing(machine.name)} className={PLAIN}>
                    编辑
                  </button>
                  <button onClick={() => control(machine.name)} className={MAIN}>
                    控制
                  </button>
                </div>
              ),
            )}
            {editing === '' ? (
              <MachineForm onClose={close} />
            ) : (
              <button onClick={() => setEditing('')} className={PLAIN}>
                添加远程电脑
              </button>
            )}
          </div>
        </div>
      </div>
    </ModalPortal>
  );
}
