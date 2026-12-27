import { useEffect, useState } from 'react';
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

/** 运行时每秒更新一次的时间 */
export function useNow(active: boolean) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!active) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [active]);
  return now;
}
