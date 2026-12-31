import { useEffect, type ReactNode } from 'react';
import clsx from 'clsx';
import { Check } from 'lucide-react';
import { useAppStore } from '@/stores/appStore';
import { useBlock, useGame } from './block';
import { CHECK, checkOf, latestCheck } from './check';
import { PageHead } from './parts';
import { useCannotRunHere, useRemoteStore } from './remote';
import { loadRecords, useFullRecord, useRun } from './run';
import { runTool } from './Tools';
import { ICON, openPage, openSettings, openWorkflow } from './ui';
import { isWorkflow } from './workflows';

/** 重新打开程序后，上次检查的结果仍然有效 */
function useCheck() {
  const tools = useAppStore((s) => s.instances.find((i) => i.origin?.tools));
  const run = useAppStore((s) => (tools ? s.instanceRun[tools.id] : undefined));
  const { failed, records } = useRun();
  const id = tools?.id ?? '';
  const record = useFullRecord(id, latestCheck(tools, records[id])?.id);
  useEffect(() => {
    if (id) void loadRecords(id);
  }, [id]);
  return checkOf(tools, run, failed, record);
}

function Item({
  number,
  title,
  about,
  done,
  note,
  bad,
  children,
}: {
  number: number;
  title: string;
  about: string;
  done?: boolean;
  /** 现在的情况，显示在说明下面 */
  note?: string;
  bad?: boolean;
  children?: ReactNode;
}) {
  return (
    <li className="item">
      <span className={clsx('mark num', done && 'done')}>
        {done ? <Check {...ICON} size={14} aria-hidden={false} aria-label="已完成" /> : number}
      </span>
      <span className="grow">
        <b>{title}</b>
        <p className="s dim">{about}</p>
        <p className={clsx('s', bad ? 'bad' : done ? 'ok' : 'warn')} role="status">
          {note}
        </p>
      </span>
      {children}
    </li>
  );
}

function GameSteps() {
  const open = useGame((s) => s.open);
  const { running, done, problem } = useCheck();
  const block = useBlock();
  const daily = useAppStore(
    (s) => s.instances.find((i) => i.origin?.preset === 'Daily') ?? s.instances.find(isWorkflow),
  );
  const finish = () => {
    useAppStore.getState().setOnboardingCompleted(true);
    if (daily) openWorkflow(daily.id);
  };
  return (
    <>
      <Item
        number={1}
        title="打开游戏并登录"
        about="将游戏语言设为简体中文，窗口宽高比设为 16:9（如 1280×720）。窗口模式下不要最大化。登录后停留在大世界。"
        done={open}
        note={open === undefined ? '' : open ? '已检测到游戏' : '未检测到游戏'}
      />
      <Item
        number={2}
        title="检查运行环境"
        about="MaaDNA 会打开并关闭一次主菜单，确认能正常操作游戏。不消耗任何物品。"
        done={done}
        bad={Boolean(problem)}
        note={running ? '正在检查' : (problem ?? (done ? '检查通过' : block?.text))}
      >
        <button
          type="button"
          className={done ? 'chip' : 'go'}
          disabled={Boolean(block) || running}
          onClick={() => void runTool(CHECK)}
        >
          {done || problem ? '重新检查' : '开始检查'}
        </button>
      </Item>
      <Item
        number={3}
        title="战斗设置（可选）"
        about="选择自动释放的技能、使用的委托手册和密函奖励。只想领取奖励或更新清单时，可以跳过。"
      >
        <button type="button" className="chip" onClick={() => openSettings('Combat')}>
          去设置
        </button>
      </Item>
      <Item
        number={4}
        title="运行工作流"
        about="检查各步骤的设置和运行按钮下方列出的消耗，确认后再运行。"
      >
        {daily && (
          <button type="button" className={done ? 'go' : 'chip'} onClick={finish}>
            打开「{daily.name}」
          </button>
        )}
      </Item>
    </>
  );
}

/** 第一次打开时显示。各项的状态随实际情况变化，不需要按「下一步」 */
export function GuidePage() {
  const remoteOnly = useCannotRunHere();
  const chosen = useRemoteStore((s) => s.machines.length > 0);
  const finished = useAppStore((s) => s.onboardingCompleted);
  const stopKey = useAppStore((s) => s.hotkeys.stopTasks);
  const close = () => {
    useAppStore.getState().setOnboardingCompleted(true);
    openPage('main');
  };
  return (
    <main className="main">
      <PageHead title="开始使用" about="做好以下准备，就可以运行工作流了。">
        {!finished && (
          <button type="button" className="link s" onClick={close}>
            不再显示
          </button>
        )}
      </PageHead>
      <div className="pg">
        <p className="s warn">
          游戏禁止使用第三方工具。使用 MaaDNA 可能导致游戏账号被封禁，风险由你自行承担。
        </p>
        <ol className="list guide">
          {remoteOnly ? (
            <Item
              number={1}
              title="添加运行游戏的电脑"
              about="游戏只能在 Windows 电脑上运行。通过 SSH 连接后，MaaDNA 会自动安装到那台电脑，然后在这里显示其余步骤。"
              done={chosen}
              note={chosen ? '已添加远程电脑，请在窗口右上角选择' : ''}
            >
              <button
                type="button"
                className={chosen ? 'chip' : 'go'}
                onClick={() => useRemoteStore.setState({ managing: true })}
              >
                {chosen ? '管理远程电脑' : '添加远程电脑'}
              </button>
            </Item>
          ) : (
            <GameSteps />
          )}
        </ol>
        <section>
          <h2>运行注意事项</h2>
          <ul className="s dim notes">
            <li>任务运行时请勿使用鼠标，「实时辅助」除外。</li>
            <li>按 {stopKey} 可随时停止任务，可在「设置 → 快捷键」中修改。</li>
            <li>购买密函、铸造武器、解锁角色和溯源、获取角色和武器默认只列出计划，不消耗物品。</li>
            <li>
              「领取奖励」默认会提交「惠赠」所需的物品。不想提交时，请在该步骤中取消勾选「声名」。
            </li>
          </ul>
        </section>
      </div>
    </main>
  );
}
