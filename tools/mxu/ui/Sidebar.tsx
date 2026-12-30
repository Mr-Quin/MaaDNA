import { useEffect, useRef, useState } from 'react';
import clsx from 'clsx';
import {
  Backpack,
  ChevronDown,
  Clock,
  Compass,
  Download,
  History,
  MoreHorizontal,
  Plus,
  Settings,
  Workflow,
  Wrench,
  type LucideIcon,
  Square,
} from 'lucide-react';
import { ContextMenu, useContextMenu, type MenuItem } from '@/components/ContextMenu';
import { useMediaQuery } from '@/hooks/useIsMobile';
import { useAppStore } from '@/stores/appStore';
import type { PageView } from '@/stores/types';
import type { Instance } from '@/types/interface';
import { exportFileWithToast } from '@/utils/tabExportImport';
import { engine, useRun } from './run';
import { nameOf } from './steps';
import { progressOf } from './progress';
import { activePolicy, moment, ticking, useNow } from './time';
import { ICON, openPage, openSettings, openWorkflow, useUi } from './ui';
import {
  copyWorkflow,
  createWorkflow,
  importWorkflow,
  isBusy,
  isChanged,
  isWorkflow,
  labelOf,
  removeWorkflow,
  reopenWorkflow,
  restorePreset,
} from './workflows';

const PAGES: [PageView, string, LucideIcon][] = [
  ['inventory', '持有清单', Backpack],
  ['schedule', '定时', Clock],
  ['history', '运行记录', History],
  ['tools', '工具', Wrench],
];

function menuFor(instance: Instance): MenuItem[] {
  const { projectInterface } = useAppStore.getState();
  const busy = isBusy(instance);
  const preset = instance.origin?.preset;
  const name = projectInterface?.name ?? '';
  return [
    ...(preset
      ? []
      : [
          {
            id: 'rename',
            label: '重命名',
            onClick: () => {
              openWorkflow(instance.id);
              useUi.setState({ naming: instance.id });
            },
          },
        ]),
    { id: 'copy', label: '复制', onClick: () => copyWorkflow(instance) },
    {
      id: 'export',
      label: '导出',
      onClick: () =>
        exportFileWithToast(
          instance,
          name,
          `「${instance.name}」工作流`,
          `在 ${name} 的「工作流」中选择「从文件导入」即可使用`,
          { success: '工作流已导出', failed: '无法导出工作流' },
          projectInterface?.option,
        ),
    },
    ...(preset && isChanged(instance)
      ? [
          {
            id: 'restore',
            label: '恢复预设',
            disabled: busy,
            onClick: () => restorePreset(instance),
          },
        ]
      : []),
    ...(preset
      ? []
      : [
          {
            id: 'remove',
            label: '删除',
            danger: true,
            disabled: busy,
            onClick: () => removeWorkflow(instance),
          },
        ]),
  ];
}

/** 新建、导入和恢复工作流 */
function newMenu(done: () => void): MenuItem[] {
  const deleted = useAppStore.getState().recentlyClosed.slice(0, 10);
  const then = (act: () => unknown) => () => {
    done();
    void act();
  };
  return [
    { id: 'create', label: '新建空白工作流', onClick: then(createWorkflow) },
    { id: 'import', label: '从文件导入', onClick: then(importWorkflow) },
    {
      id: 'reopen',
      label: '恢复已删除的',
      disabled: !deleted.length,
      children: deleted.map(({ id, name, closedAt }) => ({
        id,
        label: `${name}（${moment(new Date(closedAt))} 删除）`,
        onClick: then(() => reopenWorkflow(id)),
      })),
    },
  ];
}

function Running() {
  const instances = useAppStore((s) => s.instances);
  useAppStore((s) => s.instanceStarting);
  useAppStore((s) => s.startingElsewhere);
  const { stopping } = useRun();
  const runs = useAppStore((s) => s.instanceRun);
  const busy = instances.find(isBusy);
  const now = useNow(Boolean(busy));
  if (!busy) return null;
  const run = runs[busy.id];
  const { at, steps } = progressOf(busy, run);
  const began = busy.isRunning && run?.began;
  const { tools, lists } = busy.origin ?? {};
  const title = tools && steps[at] ? nameOf(steps[at]) : busy.name;
  const open = () => {
    if (tools) openPage('tools');
    else if (lists) openPage('inventory');
    else openWorkflow(busy.id);
  };
  return (
    <div className="now">
      <button type="button" className="s" onClick={open}>
        <b>正在运行「{title}」</b>
        {!tools && (
          <span className="dim xs num">
            {!busy.isRunning
              ? '正在准备'
              : run?.cleaning
                ? '正在返回大世界'
                : `第 ${at + 1} 步，共 ${steps.length} 步`}
            {began && `，${ticking(now - began)}`}
          </span>
        )}
      </button>
      <button
        type="button"
        className="link s bad"
        title={`停止「${title}」`}
        aria-label={`停止「${title}」`}
        disabled={stopping}
        onClick={() => void engine.stop(busy.id)}
      >
        <Square {...ICON} size={14} />
        <span>{stopping ? '正在停止' : '停止'}</span>
      </button>
    </div>
  );
}

export function Sidebar() {
  const { instances, activeInstanceId, currentPage, updateInfo } = useAppStore();
  const guiding = useAppStore((s) => !s.onboardingCompleted || s.currentPage === 'guide');
  const listOpen = useUi((s) => s.listOpen);
  const narrow = useMediaQuery('(max-width: 1000px)');
  const [flying, setFlying] = useState(false);
  const { state: menu, show, showAt, hide } = useContextMenu();
  const side = useRef<HTMLElement>(null);
  const open = narrow ? flying : listOpen;

  useEffect(() => {
    if (!flying) return;
    const away = (e: Event) => {
      if (
        e instanceof KeyboardEvent ? e.key === 'Escape' : !side.current?.contains(e.target as Node)
      )
        setFlying(false);
    };
    document.addEventListener('mousedown', away);
    document.addEventListener('keydown', away);
    return () => {
      document.removeEventListener('mousedown', away);
      document.removeEventListener('keydown', away);
    };
  }, [flying]);

  const row = (instance: Instance) => {
    const on = currentPage === 'main' && instance.id === activeInstanceId;
    const policy = activePolicy(instance.schedulePolicies);
    const openMenu = (e: React.MouseEvent) => show(e, menuFor(instance));
    return (
      <div key={instance.id} className={clsx('nav kid', on && 'on')} onContextMenu={openMenu}>
        <button
          type="button"
          className="cover"
          aria-current={on ? 'page' : undefined}
          title={instance.name}
          onClick={() => {
            openWorkflow(instance.id);
            setFlying(false);
          }}
        >
          {isBusy(instance) && <i className="dot acc" aria-label="正在运行" />}
          <span className="cut">{labelOf(instance)}</span>
          {instance.origin?.preset && <span className="tag">预设</span>}
        </button>
        {policy && <span className="xs dim num">{policy.times[0]}</span>}
        <button
          type="button"
          className="ib more"
          aria-label={`「${instance.name}」的更多操作`}
          title="更多操作"
          onClick={openMenu}
        >
          <MoreHorizontal {...ICON} />
        </button>
      </div>
    );
  };

  const link = ([page, label, Icon]: (typeof PAGES)[number]) => (
    <button
      key={page}
      type="button"
      className={clsx('nav', currentPage === page && 'on')}
      aria-current={currentPage === page ? 'page' : undefined}
      title={label}
      onClick={() => openPage(page)}
    >
      <Icon {...ICON} />
      <span className="lab">{label}</span>
    </button>
  );

  const add = (
    <button
      type="button"
      className="ib add"
      title="添加工作流"
      aria-label="添加工作流"
      aria-haspopup="menu"
      onClick={(e) => {
        const { left, bottom } = e.currentTarget.getBoundingClientRect();
        showAt(
          { x: left, y: bottom + 2 },
          newMenu(() => setFlying(false)),
        );
      }}
    >
      <Plus {...ICON} />
    </button>
  );

  return (
    <nav ref={side} className="side" aria-label="导航">
      {guiding && link(['guide', '开始使用', Compass])}
      <div className="row flush">
        <button
          type="button"
          className={clsx('nav', currentPage === 'main' && (narrow || !open) && 'on')}
          aria-expanded={open}
          title="工作流"
          onClick={() => (narrow ? setFlying(!flying) : useUi.setState({ listOpen: !listOpen }))}
        >
          <Workflow {...ICON} />
          <span className="lab grow">工作流</span>
          <ChevronDown {...ICON} className={clsx('chev', !open && 'shut')} />
        </button>
        {!narrow && add}
      </div>
      {open && (
        <div className="kids">
          {narrow && (
            <div className="row">
              <h2 className="grow">工作流</h2>
              {add}
            </div>
          )}
          {instances.filter(isWorkflow).map(row)}
        </div>
      )}
      {PAGES.map(link)}
      <span className="grow" />
      <Running />
      {updateInfo?.hasUpdate && (
        <button
          type="button"
          className="nav accent"
          title="有新版本"
          onClick={() => openSettings('update')}
        >
          <Download {...ICON} />
          <span className="lab">有新版本</span>
        </button>
      )}
      <button
        type="button"
        className={clsx('nav', currentPage === 'settings' && 'on')}
        aria-current={currentPage === 'settings' ? 'page' : undefined}
        title="设置"
        onClick={() => openPage('settings')}
      >
        <Settings {...ICON} />
        <span className="lab">设置</span>
      </button>
      {menu.isOpen && <ContextMenu items={menu.items} position={menu.position} onClose={hide} />}
    </nav>
  );
}
