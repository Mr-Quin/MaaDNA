"""刷缺少的魔之楔：该刷夜航手册的哪个关卡，什么时候去魔之匣核对有没有刷到。

步骤名和 assets/resource/base/pipeline/Mission/Farm.json 里各节点的参数对应。
"""

from src.inventory.goals import craftable, section, stages, wedge_goals
from src.inventory.match import core
from src.nav.screens import LEVELS

# 没有写明是哪个关卡的，从第一个试起，最多试这么多个
ROWS = 5


class Farm:
    """data 都是 corrected() 改过名称的清单。"""

    def __init__(self, most, copies=1, names=(), top=None):
        """top 是最高打到哪个等级，不写就不限制。打输以后会降下来。"""
        self.most, self.copies, self.names = most, copies, names
        self.levels = LEVELS if top is None else [level for level in LEVELS if level <= number(top)]
        self.runs, self.losses, self.stage, self.row = 0, 0, None, 1
        # 上次打完以后核对过的魔之楔，和打不了的关卡
        self.sure, self.refused = set(), set()
        # 开始刷以前各有几个，和已经说过的个数。清单可能是旧的，核对过才记
        self.first, self.told = {}, {}

    def step(self, data):
        """现在该做的事。同一时刻可以问很多次。"""
        if self.stage and self.doubtful():
            return 'check'
        self.stage = self.choose(data) if self.runs < self.most else None
        if not self.stage:
            return 'finish'
        return 'check' if self.doubtful() else 'play'

    def doubtful(self):
        """正在刷的那些里还没有核对的。"""
        return {identity(w) for w in self.stage['wedges']} - self.sure

    def choose(self, data):
        """还有东西可刷就不换关卡。"""
        found = [s for s in self.options(data) if place(s) not in self.refused]
        same = (s for s in found if self.stage and place(s) == place(self.stage))
        chosen = next(same, found[0] if found else None)
        if chosen and self.stage and place(chosen) != place(self.stage):
            self.row = 1
        return chosen

    def options(self, data):
        """写明的关卡打不了时，只写了等级的那些还可以在同等级的其他关卡刷。"""
        found = [s for s in stages(data, self.copies, self.names) if number(s['level']) in self.levels]
        for level in sorted({level for level, enemy in self.refused if enemy}):
            wedges = {identity(w): w for s in found if s['level'] == level for w in s['wedges'] if not w['enemies']}
            if wedges:
                found.append({'level': level, 'enemy': None, 'wedges': list(wedges.values())})
        return found

    def visits(self, data):
        """{要核对的分类: 要逐个看持有数的是第几个}。从没收集过的不用看，收集数没有变就还是没有。"""
        wanted, found = self.doubtful(), {}
        for tab in sorted({tab for tab, *_ in wanted}):
            items = [i for i in section(data, 'wedges')['items'] if i['tab'] == tab]
            found[tab] = [n for n, item in enumerate(items) if item['seen'] is not False and identity(item) in wanted]
        return found

    def checked(self):
        self.sure |= self.doubtful()

    def start(self, data):
        """要打一局了。"""
        now = holdings(data)
        for key in map(identity, self.stage['wedges']):
            self.told.setdefault(key, self.first.setdefault(key, now[key]))

    def played(self):
        self.runs += 1
        self.sure.clear()

    def lost(self):
        """打输了，不算在局数里。同等级和更高等级的关卡都不再打，返回还剩下的最高等级，没有剩下的是 None。"""
        self.losses += 1
        self.sure.clear()
        self.levels = [level for level in self.levels if level < number(self.stage['level'])]
        return self.levels[-1] if self.levels else None

    def refuse(self):
        """这个关卡打不了。"""
        if not self.stage['enemy'] and self.row < ROWS:
            self.row += 1
        else:
            self.refused.add(place(self.stage))

    def news(self, data):
        """[(名称, 颜色, 多了几个)]，说过的不再说。"""
        gained, now = self.gained(data, self.told), holdings(data)
        self.told = {key: max(count, now.get(key, 0)) for key, count in self.told.items()}
        return gained

    def gained(self, data, since=None):
        now = holdings(data)
        since = self.first if since is None else since
        return [(key[1], key[2], now[key] - count) for key, count in since.items() if now.get(key, 0) > count]

    def left(self, data):
        """还缺少的：(还能刷的, 所在关卡都打不了的)。"""
        can, cannot = {}, {}
        for stage in self.options(data):
            for w in stage['wedges']:
                (cannot if place(stage) in self.refused else can)[identity(w)] = w
        above = {identity(w) for w in self.beyond(data)}
        return list(can.values()), [w for key, w in cannot.items() if key not in can and key not in above]

    def beyond(self, data):
        """等级限制以内没有关卡能刷，更高等级的关卡才掉落的。"""
        higher = [s for s in stages(data, self.copies, self.names) if number(s['level']) not in self.levels]
        within = {identity(w) for s in self.options(data) if place(s) not in self.refused for w in s['wedges']}
        return list({identity(w): w for s in higher for w in s['wedges'] if identity(w) not in within}.values())

    def ready(self, data):
        """刷过以后铸造就能补足的。关卡也会掉落铸造要用的东西。"""
        goals = [g for g in wedge_goals(data, self.copies) if identity(g) in self.first and g['short'] is not None]
        return [g for g in goals if (craftable(g) or 0) >= g['short']]


def number(level):
    return int(level.removeprefix('Lv.'))


def place(stage):
    return stage['level'], stage['enemy']


def identity(item):
    """清单里的条目和 goals.py 的结果，适用类型的键不一样。效果的文字每次读出来可能不同，不能用来认。"""
    return item['tab'], item['name'], item['color'], core(item['kind_of' if 'kind_of' in item else 'kind'] or '')


def holdings(data):
    return {identity(i): i['held'] or 0 for i in section(data, 'wedges').get('items') or []}


def filled(items, old):
    """重新读过一遍的 items 里没读出来的，用以前读到的。认不准以前是哪一个时不动。"""
    return [i if None not in (i['held'], i['kind'], i['stat']) else patched(i, old) for i in items]


def patched(item, old):
    same = [o for o in old if spelled(o)[:3] == spelled(item)[:3] and (not item['kind'] or spelled(o) == spelled(item))]
    known = same[0] if len(same) == 1 else {}
    return {**item, **{key: known.get(key) for key in ('held', 'kind', 'stat') if item[key] is None}}


def spelled(item):
    tab, name, *rest = identity(item)
    return tab, core(name), *rest
