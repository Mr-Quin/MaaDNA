import { useEffect, useState } from 'react';
import { useAppStore } from '@/stores/appStore';
import type { SchedulePolicy } from '@/types/interface';

export const DAYS = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
/** 按周一到周日的顺序 */
export const WEEK = [1, 2, 3, 4, 5, 6, 0];

const daysOf = (days: number[]) => {
  if (days.length === 7) return '每天';
  if (days.length === 5 && !days.includes(0) && !days.includes(6)) return '工作日';
  if (days.length === 2 && days.includes(0) && days.includes(6)) return '周末';
  return WEEK.filter((day) => days.includes(day))
    .map((day) => DAYS[day])
    .join('、');
};

/** 「每天 05:10」。没有选择日期或时间时是空的 */
export const scheduleText = ({ weekdays, times }: SchedulePolicy) =>
  weekdays.length && times.length ? `${daysOf(weekdays)} ${times.join('、')}` : '';

export const activePolicy = (policies: SchedulePolicy[] = []) =>
  policies.find((policy) => policy.enabled && scheduleText(policy));

const two = (n: number) => String(n).padStart(2, '0');

export const clock = (date: Date) => `${two(date.getHours())}:${two(date.getMinutes())}`;

/** 「今天 05:10」 */
export function moment(date: Date) {
  const midnight = new Date().setHours(0, 0, 0, 0);
  const days = Math.round((midnight - new Date(date).setHours(0, 0, 0, 0)) / 86_400_000);
  const day = ['今天', '昨天'][days] ?? `${date.getMonth() + 1} 月 ${date.getDate()} 日`;
  return `${day} ${clock(date)}`;
}

export function duration(ms: number) {
  const seconds = Math.max(0, Math.round(ms / 1000));
  if (seconds < 60) return `${seconds} 秒`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} 分`;
  return `${Math.floor(minutes / 60)} 小时 ${minutes % 60} 分`;
}

/** 每秒变化的已用时间，「6:05」 */
export function ticking(ms: number) {
  const seconds = Math.max(0, Math.floor(ms / 1000));
  const [h, m, s] = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60];
  return h ? `${h}:${two(m)}:${two(s)}` : `${m}:${two(s)}`;
}

/** 估计的时间不精确到秒 */
export const about = (ms: number) =>
  ms < 60_000 ? '不到 1 分' : `约 ${duration(Math.round(ms / 60_000) * 60_000)}`;

/** 运行游戏的电脑现在的时间。步骤的时间都由那台电脑记录 */
export const hostNow = () => Date.now() + useAppStore.getState().clockOffset;

/** 那台电脑的时间换成这台电脑的 */
export const toLocal = (ms: number) => new Date(ms - useAppStore.getState().clockOffset);

/** 运行时每秒更新一次的 hostNow */
export function useNow(active: boolean) {
  const [now, setNow] = useState(hostNow);
  useEffect(() => {
    if (!active) return;
    setNow(hostNow());
    const timer = setInterval(() => setNow(hostNow()), 1000);
    return () => clearInterval(timer);
  }, [active]);
  return now;
}
