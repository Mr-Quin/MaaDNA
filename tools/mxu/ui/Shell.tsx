import { Component, useEffect, useState, type ReactNode } from 'react';
import { useAppStore } from '@/stores/appStore';
import { useLatch, useWatchGame, useWatchLatch } from './block';
import { GuidePage } from './Guide';
import { HistoryPage } from './History';
import { InventoryPage } from './Inventory';
import { useRemoteStore } from './remote';
import { watchRuns } from './run';
import { SchedulePage } from './Schedule';
import { SettingsPage } from './Settings';
import { Sidebar } from './Sidebar';
import { ToolsPage, UnlockDialog } from './Tools';
import { openPage } from './ui';
import { watchUpdates } from './update';
import { isWorkflow } from './workflows';
import { WorkflowPage } from './Workflow';

function Alarm() {
  const { locked } = useLatch();
  const [asking, setAsking] = useState(false);
  if (!locked) return null;
  return (
    <div className="alarm" role="alert">
      <span className="grow">检测到反作弊提示，所有任务已停止并锁定。请先检查游戏是否正常。</span>
      <button type="button" onClick={() => setAsking(true)}>
        解除锁定
      </button>
      {asking && <UnlockDialog onClose={() => setAsking(false)} />}
    </div>
  );
}

function Page() {
  const { currentPage, instances, activeInstanceId } = useAppStore();
  switch (currentPage) {
    case 'guide':
      return <GuidePage />;
    case 'inventory':
      return <InventoryPage />;
    case 'schedule':
      return <SchedulePage />;
    case 'history':
      return <HistoryPage />;
    case 'tools':
      return <ToolsPage />;
    case 'settings':
      return <SettingsPage />;
  }
  const workflows = instances.filter(isWorkflow);
  const active = workflows.find((i) => i.id === activeInstanceId) ?? workflows[0];
  return active ? <WorkflowPage key={active.id} instance={active} /> : <main className="main" />;
}

/** 一个页面出错时，侧边栏和其中的停止按钮仍然可用 */
class Guard extends Component<{ children: ReactNode }, { error?: Error }> {
  state: { error?: Error } = {};
  static getDerivedStateFromError = (error: Error) => ({ error });
  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    return (
      <main className="main">
        <div className="pg" role="alert">
          <h2>无法显示此页面</h2>
          <p className="s dim">{error.message}</p>
          <button
            type="button"
            className="chip"
            onClick={() => this.setState({ error: undefined })}
          >
            重试
          </button>
        </div>
      </main>
    );
  }
}

/** 加载完成后的界面 */
export function Shell() {
  useEffect(watchRuns, []);
  useEffect(watchUpdates, []);
  useWatchLatch();
  useWatchGame();
  useEffect(() => {
    const { onboardingCompleted } = useAppStore.getState();
    if (!onboardingCompleted && !useRemoteStore.getState().target) openPage('guide');
  }, []);
  const page = useAppStore((s) => `${s.currentPage} ${s.activeInstanceId}`);
  return (
    <>
      <Alarm />
      <div className="body">
        <Sidebar />
        <Guard key={page}>
          <Page />
        </Guard>
      </div>
    </>
  );
}
