import { useEffect, useState } from 'react';
import { OptionEditor } from '@/components/OptionEditor';
import {
  AboutSection,
  DebugSection,
  HotkeySection,
  UpdateSection,
  WebServerSection,
} from '@/components/settings';
import { useAppStore } from '@/stores/appStore';
import type { Theme } from '@/stores/types';
import { isTauri } from '@/utils/paths';
import { useBlock } from './block';
import { GeneralSection } from './General';
import { PageHead, Row, Select } from './parts';
import { useRemoteStore } from './remote';
import { lastSaid, reasonOf } from './progress';
import { useRun } from './run';
import { runTool } from './Tools';

const THEMES = [
  { value: 'system', label: '跟随系统' },
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
];

function useNoticeResult() {
  const tools = useAppStore((s) => s.instances.find((i) => i.origin?.tools));
  const { failed, records, shown } = useRun();
  const step = tools?.selectedTasks.find((task) => task.taskName === 'TestNotice');
  if (!tools || !step) return undefined;
  if (failed?.id === tools.id) return { text: `未能发送：${failed.text}`, bad: true };
  const record = records[tools.id]?.find((r) => r.id === shown[tools.id]);
  const status = record?.tasks.find((task) => task.stepId === step.id)?.status;
  if (!record || !status) return undefined;
  return status === 'succeeded'
    ? { text: lastSaid(record, step.id) || '已发送' }
    : { text: reasonOf(record, step.id).text || '发送失败', bad: true };
}

function TestNotice() {
  const block = useBlock();
  const address = useAppStore((s) => s.globalOptionValues.Notice);
  const result = useNoticeResult();
  const empty = address?.type !== 'input' || !address.values.address;
  return (
    <div className="row wrap" style={{ marginTop: 14 }}>
      <button
        type="button"
        className="chip"
        disabled={empty || Boolean(block)}
        onClick={() => void runTool('TestNotice')}
      >
        发送测试通知
      </button>
      {empty || block ? (
        <span className="s dim">{empty ? '请先填写通知地址。' : block?.text}</span>
      ) : (
        result && (
          <span className={result.bad ? 's bad' : 's ok'} role="status">
            {result.text}
          </span>
        )
      )}
    </div>
  );
}

export function SettingsPage() {
  const { projectInterface, theme, setTheme, settingsTargetSection, setSettingsTargetSection } =
    useAppStore();
  const machines = useRemoteStore((s) => s.machines);
  const [ready, setReady] = useState(false);

  const jump = (id: string) =>
    document.getElementById(`section-${id}`)?.scrollIntoView({ block: 'start' });
  useEffect(() => setReady(true), []);
  useEffect(() => {
    if (!ready || !settingsTargetSection) return;
    jump(settingsTargetSection);
    setSettingsTargetSection(null);
  }, [ready, settingsTargetSection, setSettingsTargetSection]);

  const ours = projectInterface?.setting ?? [];
  const updates = Boolean(projectInterface?.mirrorchyan_rid);
  const contents = [
    ...ours.map(({ name, label }) => [name, label ?? name]),
    ['general', '通用'],
    ['hotkeys', '快捷键'],
    ...(isTauri() ? [['remote', '远程电脑']] : []),
    ['webserver', 'Web 服务'],
    ['appearance', '外观'],
    ...(updates ? [['update', '更新']] : []),
    ['debug', '调试'],
    ['about', '关于'],
  ];

  return (
    <main className="main settings">
      <PageHead title="设置">
        <nav className="toc" aria-label="设置分类">
          {contents.map(([id, label]) => (
            <button key={id} type="button" onClick={() => jump(id)}>
              {label}
            </button>
          ))}
        </nav>
      </PageHead>
      <div className="pg">
        {ours.map(({ name, label, option }) => (
          <section key={name} id={`section-${name}`}>
            <h2>{label ?? name}</h2>
            <div className="list form">
              <div className="options">
                {(option ?? []).map((key) => (
                  <OptionEditor key={key} optionKey={key} globalScope />
                ))}
              </div>
              {name === 'Notice' && <TestNotice />}
            </div>
          </section>
        ))}
        <GeneralSection />
        <HotkeySection />
        {isTauri() && (
          <section id="section-remote">
            <h2>远程电脑</h2>
            <div className="list">
              <Row
                title="控制另一台电脑"
                about={
                  machines.length
                    ? `已添加：${machines.map((machine) => machine.name).join('、')}。在窗口右上角选择要控制的电脑。`
                    : '通过 SSH 控制安装了游戏的 Windows 电脑。'
                }
              >
                <button
                  type="button"
                  className="chip"
                  onClick={() => useRemoteStore.setState({ managing: true })}
                >
                  管理
                </button>
              </Row>
            </div>
          </section>
        )}
        <WebServerSection />
        <section id="section-appearance">
          <h2>外观</h2>
          <div className="list">
            <Row title="主题">
              <Select
                label="主题"
                value={theme}
                options={THEMES}
                onChange={(value) => setTheme(value as Theme)}
              />
            </Row>
          </div>
        </section>
        {updates && <UpdateSection />}
        <DebugSection />
        <AboutSection />
      </div>
    </main>
  );
}
