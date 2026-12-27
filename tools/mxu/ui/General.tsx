import { useEffect, useState } from 'react';
import { invoke } from '@tauri-apps/api/core';
import * as launch from '@tauri-apps/plugin-autostart';
import { useAppStore } from '@/stores/appStore';
import type { ScreenshotFrameRate } from '@/types/config';
import { loggers } from '@/utils/logger';
import { isTauri } from '@/utils/paths';
import { Row, Select, Switch } from './parts';
import { useCannotRunHere } from './remote';
import { isWorkflow } from './workflows';

const RATES = [
  { value: '5', label: '每秒 5 次' },
  { value: '1', label: '每秒 1 次' },
  { value: '0.2', label: '每 5 秒 1 次' },
  { value: '0.033', label: '每 30 秒 1 次' },
  { value: 'unlimited', label: '不限制' },
];

/** 开机时启动由系统保存，不在设置文件里。Windows 上用计划任务，才能以管理员身份启动 */
function LaunchAtLogin() {
  const windows = useAppStore((s) => s.backendOS) === 'windows';
  const [on, setOn] = useState<boolean>();
  useEffect(() => {
    (windows ? invoke<boolean>('autostart_is_enabled') : launch.isEnabled())
      .then(setOn)
      .catch((e) => loggers.ui.warn('读取开机启动状态失败:', e));
  }, [windows]);

  const change = async () => {
    try {
      if (windows) await invoke(on ? 'autostart_disable' : 'autostart_enable');
      else await (on ? launch.disable() : launch.enable());
      setOn(!on);
    } catch (e) {
      loggers.ui.error('修改开机启动失败:', e);
    }
  };
  return (
    <Row title="开机时启动" about="登录系统后自动打开 MaaDNA。">
      <Switch
        on={Boolean(on)}
        label="开机时启动"
        disabled={on === undefined}
        onChange={() => void change()}
      />
    </Row>
  );
}

export function GeneralSection() {
  const s = useAppStore();
  const idle = useCannotRunHere();
  const workflows = [
    { value: '', label: '不运行' },
    ...s.instances.filter(isWorkflow).map(({ id, name }) => ({ value: id, label: name })),
  ];
  return (
    <section id="section-general">
      <h2>通用</h2>
      <div className="list">
        {isTauri() && (
          <>
            <LaunchAtLogin />
            {!idle && (
              <>
                <Row title="打开后运行" about="开机启动 MaaDNA 后，自动运行所选的工作流。">
                  <Select
                    label="打开后运行"
                    value={s.autoStartInstanceId ?? ''}
                    options={workflows}
                    onChange={(id) => s.setAutoStartInstanceId(id || undefined)}
                  />
                </Row>
                <Row
                  title="手动打开时也运行"
                  about="自己打开 MaaDNA 时，同样运行上面选择的工作流。"
                >
                  <Switch
                    on={s.autoRunOnLaunch}
                    label="手动打开时也运行"
                    disabled={!s.autoStartInstanceId}
                    onChange={() => s.setAutoRunOnLaunch(!s.autoRunOnLaunch)}
                  />
                </Row>
              </>
            )}
            <Row title="关闭窗口时保持运行" about="关闭窗口后，在系统托盘中继续运行。">
              <Switch
                on={s.minimizeToTray}
                label="关闭窗口时保持运行"
                onChange={() => s.setMinimizeToTray(!s.minimizeToTray)}
              />
            </Row>
          </>
        )}
        <Row title="画面刷新频率" about="「设备状态」中的画面多久更新一次，不影响任务运行。">
          <Select
            label="画面刷新频率"
            value={s.screenshotFrameRate}
            options={RATES}
            onChange={(rate) => s.setScreenshotFrameRate(rate as ScreenshotFrameRate)}
          />
        </Row>
        <Row title="打开时清理日志" about="每次打开 MaaDNA 时，删除旧的日志和调试文件。">
          <Switch
            on={s.autoClearLogsOnLaunch}
            label="打开时清理日志"
            onChange={() => s.setAutoClearLogsOnLaunch(!s.autoClearLogsOnLaunch)}
          />
        </Row>
      </div>
    </section>
  );
}
