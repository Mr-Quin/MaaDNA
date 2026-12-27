/** 读取一个步骤的选项。没有保存过的，返回默认值 */
export interface Values {
  /** 单选项选中的名称 */
  pick(option: string): string;
  /** 勾选了哪些 */
  ticked(option: string): string[];
}

export interface Job {
  /** 按现在的选项运行会消耗什么，显示在卡片和运行按钮下面 */
  uses?: (v: Values) => string[];
  /** 运行前要先由玩家打开对应的界面，只能作为第一步 */
  first?: true;
  /** 使用「战斗设置」 */
  fights?: true;
  /** 可以使用「战斗设置」中的委托手册 */
  manual?: true;
  /** 一直运行到玩家停止 */
  endless?: true;
}

/** 任务选项以外的特点。名称、说明和选项都在 assets/tasks 中，任务名由 tools/check.py 检查 */
export const JOBS: Record<string, Job> = {
  Letters: { fights: true, manual: true, uses: () => ['密函'] },
  Farm: { fights: true, manual: true },
  Nightbook: { fights: true, manual: true },
  Commission: { fights: true, manual: true },
  Theatre: { first: true, fights: true },
  MoonHunter: { first: true, fights: true, uses: () => ['门票'] },
  Fishing: { first: true, uses: () => ['鱼饵'] },
  Claim: { uses: (v) => (v.ticked('ClaimPages').includes('ClaimRenown') ? ['惠赠物品'] : []) },
  LetterBuy: { uses: (v) => (v.pick('LetterBuyMode') === '直接购买' ? ['线索'] : []) },
  ForgeMake: {
    uses: (v) => (v.pick('ForgeMakeMode') === '直接铸造' ? ['材料', '设计稿', '铜币'] : []),
  },
  Unlock: {
    uses: (v) =>
      v.pick('UnlockMode') === '直接解锁' && v.ticked('UnlockKinds').length ? ['思绪片段'] : [],
  },
  Assist: { endless: true },
  Session: { endless: true },
};

/** 选中后可能一直运行的选项 */
export const ENDLESS = ['不限局数', '不限层数', '一直等待'];

/** 界面自带的步骤的说明 */
export const ABOUT: Record<string, string> = {
  __MXU_SLEEP__: '等待指定的时间后继续。',
  __MXU_WAITUNTIL__: '到达指定时间后继续，最长 24 小时。',
  __MXU_LAUNCH__: '运行指定的程序或脚本。',
  __MXU_KILLPROC__: '关闭 MaaDNA 或指定的程序，例如游戏。',
  __MXU_NOTIFY__: '在运行游戏的电脑上显示系统通知。',
  __MXU_WEBHOOK__: '访问指定的网址，用于通知其他程序。',
  __MXU_POWER__: '关机、睡眠、关闭屏幕或静音，请作为最后一步。',
};

/** 「更新清单」中的任务 */
export const LIST_GROUP = 'Lists';
/** 在「工具」页运行，不能添加到工作流 */
export const TOOL_GROUP = 'Tools';
