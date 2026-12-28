import { useEffect, useState } from 'react';
import { invoke } from '@tauri-apps/api/core';
import { KeyRound } from 'lucide-react';
import { apiGet, apiPost } from '@/utils/backendApi';
import { loggers } from '@/utils/logger';
import { isTauri } from '@/utils/paths';

/** 见 web_access.rs 的 Shown */
interface Access {
  code: string;
  link: string | null;
}

const load = () => (isTauri() ? invoke<Access>('web_access_code') : apiGet<Access>('/access/code'));
const reset = () =>
  isTauri() ? invoke<Access>('web_access_reset') : apiPost<Access>('/access/reset');

/** 其他设备登录网页界面用的访问码。服务器不会把它告诉其他设备，在那里不显示 */
export function WebAccess() {
  const [access, setAccess] = useState<Access>();
  const [said, setSaid] = useState('');

  useEffect(() => {
    load()
      .then(setAccess)
      .catch((e) => loggers.ui.debug('未显示访问码:', e));
  }, []);
  if (!access) return null;

  const copy = async (text: string, done: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setSaid(done);
    } catch {
      setSaid('复制失败，请手动复制访问码。');
    }
  };
  const change = async () => {
    try {
      setAccess(await reset());
      setSaid('访问码已重置，其他设备需要重新登录。');
    } catch (e) {
      loggers.ui.error('重置访问码失败:', e);
      setSaid('重置失败，访问码未更改。');
    }
  };

  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex items-center gap-3">
        <KeyRound className="w-5 h-5 text-accent" />
        <div>
          <span className="font-medium text-text-primary">访问码</span>
          <p className="text-xs text-text-muted mt-0.5">
            其他设备首次打开网页时需要输入。通过复制的链接打开时，无需手动输入。
          </p>
          {said && (
            <p className="text-xs text-text-muted mt-0.5" role="status">
              {said}
            </p>
          )}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <code className="font-mono select-text">{access.code}</code>
        {access.link ? (
          <button
            type="button"
            className="chip"
            onClick={() => void copy(access.link!, '链接已复制，请仅发送给自己的设备。')}
          >
            复制链接
          </button>
        ) : (
          <button
            type="button"
            className="chip"
            onClick={() => void copy(access.code, '访问码已复制。')}
          >
            复制
          </button>
        )}
        <button type="button" className="chip" onClick={() => void change()}>
          重置
        </button>
      </div>
    </div>
  );
}
