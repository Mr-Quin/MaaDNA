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
  /** 按现在的选项能否使用「战斗设置」中的委托手册 */
  manual?: (v: Values) => boolean;
  /** 一直运行到玩家停止 */
  endless?: true;
  /** 按现在的选项能否中途中止。没有写的都可以 */
  abortable?: (v: Values) => boolean;
  /** 中止后留在关卡中，要先运行 AbortCleanup 退出 */
  leaves?: true;
  /** 关卡会被认成大世界，所以失败后也要先运行 AbortCleanup，再运行后面的步骤 */
  strands?: true;
  /** agent 用 message.result 报告的结果，都属于正常结束 */
  results?: Record<string, string>;
}

/** 任务选项以外的特点。名称、说明和选项都在 assets/tasks 中，任务名由 tools/check.py 检查 */
export const JOBS: Record<string, Job> = {
  Letters: {
    fights: true,
    manual: () => true,
    leaves: true,
    uses: () => ['密函'],
    results: { no_mission: '没有合适的委托', no_letters: '没有可用的密函' },
  },
  Farm: {
    fights: true,
    manual: () => true,
    leaves: true,
    results: { nothing: '没有需要刷取的魔之楔' },
  },
  Goal: {
    fights: true,
    manual: (v) => v.pick('GoalMode') === '直接执行',
    leaves: true,
    uses: (v) =>
      v.pick('GoalMode') === '直接执行'
        ? ['线索', '密函', '材料', '设计稿', '铜币', '思绪片段']
        : [],
    abortable: (v) => v.pick('GoalMode') === '只列出计划',
    results: {
      nothing: '没有需要获取的目标',
      waiting: '材料或武器制作中',
      limit: '已达局数上限，未获得',
      short: '线索不足或已限购',
      no_mission: '没有合适的委托',
      stuck: '目标无法继续',
      plan: '已列出计划',
    },
  },
  Nightbook: { fights: true, manual: () => true, leaves: true },
  Commission: { fights: true, manual: () => true, leaves: true },
  Theatre: { first: true, fights: true, leaves: true, strands: true },
  MoonHunter: { first: true, fights: true, leaves: true, strands: true, uses: () => ['门票'] },
  Fishing: { first: true, leaves: true, uses: () => ['鱼饵'] },
  Claim: { uses: (v) => (v.ticked('ClaimPages').includes('ClaimRenown') ? ['惠赠物品'] : []) },
  LetterBuy: {
    uses: (v) => (v.pick('LetterBuyMode') === '直接购买' ? ['线索'] : []),
    abortable: (v) => v.pick('LetterBuyMode') === '只列出计划',
    results: { nothing: '无需购买', short: '线索不足或已限购', plan: '已列出计划' },
  },
  ForgeMake: {
    uses: (v) => (v.pick('ForgeMakeMode') === '直接铸造' ? ['材料', '设计稿', '铜币'] : []),
    abortable: (v) => v.pick('ForgeMakeMode') === '只列出计划',
    results: { nothing: '没有可铸造的武器', waiting: '材料制作中', plan: '已列出计划' },
  },
  Unlock: {
    uses: (v) =>
      v.pick('UnlockMode') === '直接解锁' && v.ticked('UnlockKinds').length ? ['思绪片段'] : [],
    abortable: (v) => v.pick('UnlockMode') === '只列出计划',
    results: { nothing: '没有可解锁的内容', plan: '已列出计划' },
  },
  Assist: { endless: true },
  Session: { endless: true },
};

/** 决定是否消耗物品的选项，默认都是「只列出计划」 */
export const MODES = ['LetterBuyMode', 'ForgeMakeMode', 'UnlockMode', 'GoalMode'];

/** 不写在 jobs 中的结果。完成时任务可以报告自己的结果，其他的由运行器决定 */
export const RESULTS: Record<string, string> = {
  done: '已完成',
  failed: '失败',
  skipped: '已跳过',
  aborted: '已中止',
  blocked: '不满足运行条件',
  stopped: '已停止',
};

/** 界面自带的步骤中，只有等待的会检查是否要停止，其他的不能中止 */
export const WAITS = ['__MXU_SLEEP__', '__MXU_WAITUNTIL__'];

/** 选中后可能一直运行的选项 */
export const ENDLESS = ['不限局数', '不限层数', '一直等待'];

/** 界面自带的步骤的说明 */
export const ABOUT: Record<string, string> = {
  __MXU_SLEEP__: '等待一段时间后继续。',
  __MXU_WAITUNTIL__: '到指定时间后继续，最长等待 24 小时。',
  __MXU_LAUNCH__: '运行指定的程序或脚本。',
  __MXU_KILLPROC__: '关闭 MaaDNA 或指定的程序，例如游戏。',
  __MXU_NOTIFY__: '在运行游戏的电脑上显示系统通知。',
  __MXU_WEBHOOK__: '访问指定的网址，可用来通知其他程序。',
  __MXU_POWER__: '关机、睡眠、关闭屏幕或静音，请放在最后一步。',
};

/** 「更新清单」中的任务 */
export const LIST_GROUP = 'Lists';
/** 在「工具」页运行，不能添加到工作流 */
export const TOOL_GROUP = 'Tools';
