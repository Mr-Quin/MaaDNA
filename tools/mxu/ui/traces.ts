import { readLocalTextFile } from '@/services/contentResolver';
import type { RunHistoryRecord, RunHistoryTask } from '@/services/runHistoryService';
import { firstLine } from './progress';

/** agent/steps.py 为每个任务写一个文件夹，在 traces/index.json 中登记 */
export interface TraceEntry {
  folder: string;
  task: number;
  /** 秒 */
  began: number;
}

export interface Line {
  at?: Date;
  text: string;
  bad?: boolean;
  /** 图片相对于程序目录的路径 */
  picture?: string;
}

export async function loadIndex(): Promise<TraceEntry[]> {
  try {
    return JSON.parse(await readLocalTextFile('traces/index.json')) as TraceEntry[];
  } catch {
    return [];
  }
}

/** 重新打开界面后，任务编号会从头数起，所以还要看开始时间 */
export function folderOf(index: TraceEntry[], record: RunHistoryRecord, task: RunHistoryTask) {
  if (task.maaTaskId === undefined) return undefined;
  const [from, to] = [record.startedAt, record.endedAt].map((at) => Date.parse(at) / 1000);
  return index
    .filter(({ task: id, began }) => id === task.maaTaskId && began >= from - 2 && began <= to + 5)
    .pop()?.folder;
}

/** 只取文字和图片的文件名，不使用页面中的 HTML */
export function parseTrace(page: string, folder: string): Line[] {
  const lines: Line[] = [];
  const body = new DOMParser().parseFromString(page, 'text/html').body;
  for (const element of body.querySelectorAll('p, figure')) {
    if (element.tagName === 'P') {
      const time = element.querySelector('time');
      const seconds = Number(time?.getAttribute('datetime'));
      time?.remove();
      lines.push({
        at: seconds ? new Date(seconds * 1000) : undefined,
        // 这些是写给开发者的，界面中只显示随后的图片
        text: element.className === 'log' ? '' : (element.textContent ?? ''),
        bad: element.className === 'bad',
      });
      continue;
    }
    const file = element.querySelector('img')?.getAttribute('src') ?? '';
    const last = lines[lines.length - 1];
    if (last && /^\d+\.jpg$/.test(file)) last.picture = `traces/${folder}/${file}`;
  }
  return lines.filter((line) => line.text || line.picture);
}

export async function loadTrace(folder: string): Promise<Line[] | undefined> {
  try {
    return parseTrace(await readLocalTextFile(`traces/${folder}/trace.html`), folder);
  } catch {
    return undefined;
  }
}

/** 运行记录中的日志。有截图记录时，任务自己写的已经在里面，只补上界面写的警告和错误 */
export function logLines(
  { logs }: RunHistoryRecord,
  wanted: (taskId?: number) => boolean,
  traced?: boolean,
): Line[] {
  return logs
    .filter(({ taskId, type }) => wanted(taskId) && (!traced || /warning|error|agent/.test(type)))
    .map(({ timestamp, message, type }) => ({
      at: new Date(timestamp),
      text: firstLine(message),
      bad: type === 'error',
    }))
    .filter((line) => line.text);
}

export const inOrder = (lines: Line[]) =>
  [...lines].sort((a, b) => (a.at?.getTime() ?? 0) - (b.at?.getTime() ?? 0));
