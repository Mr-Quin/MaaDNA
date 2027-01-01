import { openPath, openUrl } from '@tauri-apps/plugin-opener';
import { useAppStore } from '@/stores/appStore';
import { isTauri, joinPath } from '@/utils/paths';
import { openPage } from './ui';

const store = () => useAppStore.getState();
const NOTICE = 'NOTICE.md';
const noticePage = (github: string) => `${github}/blob/master/${NOTICE}`;

/** 打开程序文件夹里的声明。没有程序可以打开 .md 时，在浏览器中查看 */
export const openNotice = () =>
  openPath(joinPath(store().basePath, NOTICE)).catch(() =>
    openUrl(noticePage(store().projectInterface?.github ?? '')),
  );

/** 「关于」中的版本和链接 */
export function AboutLinks() {
  const { version, github } = useAppStore((s) => s.projectInterface) ?? {};
  if (!github) return null;
  return (
    <p className="row wrap s" style={{ justifyContent: 'center', marginTop: 4 }}>
      <span className="dim">{version}</span>
      <button type="button" className="link" onClick={() => openPage('guide')}>
        开始使用
      </button>
      <a className="link" href={`${github}/releases`} target="_blank" rel="noopener noreferrer">
        查看所有版本
      </a>
      <a className="link" href={github} target="_blank" rel="noopener noreferrer">
        源代码
      </a>
      {isTauri() ? (
        <button type="button" className="link" onClick={() => void openNotice()}>
          声明和许可
        </button>
      ) : (
        <a className="link" href={noticePage(github)} target="_blank" rel="noopener noreferrer">
          声明和许可
        </a>
      )}
    </p>
  );
}
