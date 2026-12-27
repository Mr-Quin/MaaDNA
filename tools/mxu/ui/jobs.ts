/** 读取一个步骤的选项。没有保存过的，返回默认值 */
export interface Values {
  /** 单选项选中的名称 */
  pick(option: string): string;
  /** 单选项选中的显示名称 */
  label(option: string): string;
  /** 填写的内容 */
  text(option: string, input: string): string;
  /** 勾选了哪些，以及一共有哪些 */
  ticked(option: string): { names: string[]; labels: string[]; all: boolean };
}

export interface Tag {
  text: string;
  /** 会消耗物品 */
  spends?: true;
}

export interface Job {
  /** 添加步骤时显示的一句说明，完整说明在 assets/tasks 中 */
  about: string;
  /** 卡片上用一句话说明当前的选项 */
  says: (v: Values) => string;
  tag?: (v: Values) => Tag | undefined;
  /** 运行前会消耗什么，显示在运行按钮下面 */
  spends?: (v: Values) => string;
  /** 不会自行结束的原因 */
  endless?: (v: Values) => string;
  /** 运行前要先由玩家打开对应的界面，只能作为第一步 */
  first?: true;
  /** 使用「战斗设置」 */
  fights?: true;
  /** 不在「添加步骤」中显示 */
  hidden?: true;
}

const readOnly = () => ({ text: '只查看' });
const rounds = (v: Values, option: string) => `每局 ${v.text(option, 'rounds')} 轮`;
const list = (names: string) =>
  names
    .trim()
    .split(/[、,，\s]+/)
    .filter(Boolean)
    .join('、');
const runs = (v: Values) =>
  v.pick('RunLimit') === '不限局数' ? '不限局数' : `${v.text('RunCount', 'runs')} 局`;
const endlessRuns = (v: Values) =>
  v.pick('RunLimit') === '不限局数' ? '未限制局数，后面的步骤可能不会运行' : '';

/** 与 assets/tasks 中的任务一一对应，由 tools/check.py 检查 */
export const JOBS: Record<string, Job> = {
  Letters: {
    about: '使用密函挑战无尽委托，密函用完后结束。',
    fights: true,
    tag: () => ({ text: '消耗密函', spends: true }),
    says: (v) => {
      const kind = v.pick('LettersColumn');
      const mode = v.pick('LettersMode');
      const names = list(v.text('LettersNames', 'names'));
      const use = {
        游戏内顺序: '按游戏内顺序使用',
        未满级优先: '未满级优先',
        指定名称优先: `优先使用${names}`,
        仅使用指定名称: `仅使用${names}`,
      }[v.pick('LettersUse')];
      return [
        (kind === '任意' ? '任意密函' : `${kind}密函`) + (mode === '任意' ? '' : `（${mode}）`),
        use,
        rounds(v, 'LettersCount'),
        `最多 ${v.text('LettersCount', 'runs')} 局`,
      ].join('，');
    },
    endless: (v) =>
      v.pick('LettersNone') === '一直等待'
        ? '没有合适的委托时会一直等待，后面的步骤可能不会运行'
        : '',
  },
  Farm: {
    about: '根据持有清单选择夜航手册关卡，刷到目标数量后结束。',
    fights: true,
    says: (v) =>
      [
        v.pick('FarmTarget') === '指定名称'
          ? `目标为${list(v.text('FarmNames', 'names'))}`
          : '自动选择目标',
        `关卡不超过 ${v.pick('FarmLevel')}`,
        rounds(v, 'FarmCount'),
        `最多 ${v.text('FarmCount', 'runs')} 局`,
      ].join('，'),
  },
  Nightbook: {
    about: '挑战夜航手册中指定的关卡。',
    fights: true,
    says: (v) =>
      `${v.pick('NightbookLevel')} 第 ${v.text('NightbookCount', 'row')} 个关卡，${rounds(v, 'NightbookCount')}，${runs(v)}`,
    endless: endlessRuns,
  },
  Commission: {
    about: '不使用密函，挑战普通的扼守或探险委托。',
    fights: true,
    says: (v) => {
      const defence = v.pick('CommissionMode') === '委托 扼守';
      const level = v.pick(defence ? 'CommissionLevelDefence' : 'CommissionLevelExploration');
      const element = v.pick('CommissionElement');
      return [
        `${defence ? '扼守' : '探险'} ${level}`,
        ...(element === '不改' ? [] : [`${element}属性敌人`]),
        rounds(v, 'CommissionCount'),
        runs(v),
      ].join('，');
    },
    endless: endlessRuns,
  },
  Claim: {
    about: '依次打开有红点的界面，领取可领的奖励。',
    says: (v) => {
      const { labels, all } = v.ticked('ClaimPages');
      const names = labels.map((label) => label.replace(/（.*）/, ''));
      if (all) return `全部 ${names.length} 类奖励`;
      return names.join('、') || '尚未选择领取范围';
    },
    spends: (v) => (v.ticked('ClaimPages').names.includes('ClaimRenown') ? '会提交惠赠物品' : ''),
  },
  LetterBuy: {
    about: '用委托密函线索补充未拥有和未满级的密函，不会使用月石或付费。',
    tag: (v) =>
      v.pick('LetterBuyMode') === '直接购买'
        ? { text: '消耗线索', spends: true }
        : { text: '只列出计划' },
    says: (v) => {
      const named = v.pick('LetterBuyTarget') === '指定名称';
      const what = named
        ? list(v.text('LetterBuyNames', 'names'))
        : `${v.pick('LetterBuyKinds')}密函`;
      const stock = `每种补到 ${v.text('LetterBuyLimits', 'stock')} 张`;
      return v.pick('LetterBuyMode') === '直接购买'
        ? `${what}，${stock}，最多使用 ${v.text('LetterBuyLimits', 'spend')} 线索`
        : `列出${what}的购买计划，${stock}`;
    },
    spends: (v) =>
      v.pick('LetterBuyMode') === '直接购买'
        ? `最多使用 ${v.text('LetterBuyLimits', 'spend')} 委托密函线索`
        : '',
  },
  ForgeMake: {
    about: '铸造材料已齐的武器，也可以先铸造所缺的共用材料。',
    tag: (v) =>
      v.pick('ForgeMakeMode') === '直接铸造'
        ? { text: '消耗材料', spends: true }
        : { text: '只列出计划' },
    says: (v) => {
      const what =
        v.pick('ForgeMakeTarget') === '指定名称'
          ? list(v.text('ForgeMakeNames', 'names'))
          : '未拥有的武器';
      if (v.pick('ForgeMakeMode') !== '直接铸造') return `列出${what}的铸造计划`;
      return [
        what,
        `最多 ${v.text('ForgeMakeCount', 'most')} 把`,
        v.pick('ForgeMakeMaterials') === '跳过' ? '材料不足时跳过' : '材料不足时先铸造材料',
      ].join('，');
    },
    spends: (v) => (v.pick('ForgeMakeMode') === '直接铸造' ? '铸造会消耗材料和铜币' : ''),
  },
  Unlock: {
    about: '思绪片段足够时，解锁新角色和溯源。',
    tag: (v) =>
      v.pick('UnlockMode') === '直接解锁'
        ? { text: '消耗思绪片段', spends: true }
        : { text: '只列出计划' },
    says: (v) => {
      const what = v
        .ticked('UnlockKinds')
        .names.map((name) => (name === '追忆' ? '新角色' : '溯源'))
        .join('和');
      if (!what) return '尚未选择解锁内容';
      return v.pick('UnlockMode') === '直接解锁' ? `解锁${what}` : `列出可解锁的${what}`;
    },
    spends: (v) => (v.pick('UnlockMode') === '直接解锁' ? '解锁会消耗思绪片段' : ''),
  },
  Roster: {
    about: '读取角色和武器是否拥有，以及溯源和熔炼等级。',
    tag: readOnly,
    says: () => '读取全部角色和武器',
  },
  WedgeList: {
    about: '读取魔之楔的持有数、增幅和获取途径，需要 15 至 25 分钟。',
    tag: readOnly,
    says: (v) =>
      v.pick('WedgeScope') === '仅增幅' ? '只读取金色魔之楔的增幅' : '读取全部魔之楔和增幅',
  },
  ForgeList: {
    about: '读取武器和材料的配方，以及缺少的材料。',
    tag: readOnly,
    says: () => '读取武器和材料的配方',
  },
  Inventory: {
    about: '读取商店中各种密函的持有数。',
    tag: readOnly,
    says: () => '读取全部密函的持有数',
  },
  Teleport: {
    about: '打开地图，传送到已解锁的传送点。',
    says: (v) => {
      const area = v.pick('TeleportArea');
      return `${area}，${v.pick(`TeleportPoint_${area}`)}`;
    },
  },
  Theatre: {
    about: '请先打开「勇者征程」的阵容页。',
    first: true,
    fights: true,
    says: (v) =>
      v.pick('TheatreLimit') === '不限层数'
        ? '不限层数'
        : `挑战 ${v.text('TheatreFloors', 'floors')} 层`,
    endless: (v) =>
      v.pick('TheatreLimit') === '不限层数' ? '未限制层数，后面的步骤可能不会运行' : '',
  },
  MoonHunter: {
    about: '限时活动。请先打开「狩月人之阶」的阵容页。',
    first: true,
    fights: true,
    tag: () => ({ text: '消耗门票', spends: true }),
    says: runs,
    endless: endlessRuns,
    spends: () => '每局消耗门票',
  },
  Fishing: {
    about: '请先走到钓鱼点旁，出现「钓鱼」提示。',
    first: true,
    says: (v) => `钓 ${v.text('FishingCount', 'catches')} 次`,
  },
  Advice: {
    about: '根据已保存的清单给出建议，不操作游戏。',
    hidden: true,
    says: () => '根据已保存的清单给出建议',
  },
  Assist: {
    about: '在你操作游戏时自动执行所选操作。',
    hidden: true,
    says: (v) => v.ticked('AssistHelpers').labels.join('、') || '尚未选择辅助功能',
    endless: () => '会一直运行到你停止，后面的步骤不会运行',
  },
  Session: {
    about: '允许本机的智能体操作游戏。',
    hidden: true,
    says: () => '允许本机的智能体操作游戏',
    endless: () => '会一直运行到你停止，后面的步骤不会运行',
  },
  LiftStop: { about: '解除反作弊锁定。', hidden: true, says: () => '解除反作弊锁定' },
  TestNotice: { about: '发送一条测试通知。', hidden: true, says: () => '发送一条测试通知' },

  __MXU_SLEEP__: {
    about: '等待指定的时间后继续。',
    says: (v) => `等待 ${v.text('__MXU_SLEEP_OPTION__', 'sleep_time')} 秒`,
  },
  __MXU_WAITUNTIL__: {
    about: '到达指定时间后继续，最长 24 小时。',
    says: (v) => `等到 ${v.text('__MXU_WAITUNTIL_OPTION__', 'target_time')}`,
  },
  __MXU_LAUNCH__: {
    about: '运行你指定的程序或脚本。',
    says: (v) => {
      const program = v.text('__MXU_LAUNCH_OPTION__', 'program').split(/[\\/]/).pop();
      return program ? `运行 ${program}` : '尚未选择程序';
    },
  },
  __MXU_KILLPROC__: {
    about: '结束指定的程序，例如游戏。',
    says: (v) =>
      v.pick('__MXU_KILLPROC_SELF_OPTION__') === 'Yes'
        ? '关闭 MaaDNA'
        : `关闭 ${v.text('__MXU_KILLPROC_NAME_OPTION__', 'process_name') || '（尚未填写程序）'}`,
  },
  __MXU_NOTIFY__: {
    about: '在运行游戏的电脑上显示系统通知。',
    says: (v) => v.text('__MXU_NOTIFY_OPTION__', 'title') || '尚未填写通知内容',
  },
  __MXU_WEBHOOK__: {
    about: '访问你指定的网址，用来通知其他程序。',
    says: (v) => (v.text('__MXU_WEBHOOK_OPTION__', 'url') ? '访问指定的网址' : '尚未填写网址'),
  },
  __MXU_POWER__: {
    about: '请作为最后一步。也可以关闭屏幕或静音。',
    says: (v) => v.label('__MXU_POWER_OPTION__'),
  },
};

/** 「更新清单」一组可以一次全部添加 */
export const LIST_GROUP = 'Lists';
