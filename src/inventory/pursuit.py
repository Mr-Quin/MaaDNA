"""获取角色和武器：先铸造或解锁已经集齐的，再用密函刷还缺的，每打完一局重新核对一次。

步骤名和 assets/resource/base/pipeline/Mission/Goal.json 里各节点的参数对应。
"""

from dataclasses import dataclass

from src.inventory.catalog import corrected, listed, recipe, weapon
from src.inventory.goals import arms_of, character_goals, people_of, weapon_goals
from src.inventory.match import near, pair
from src.inventory.needs import Limits
from src.inventory.smith import Smith
from src.inventory.unlock import TOP, title

CHARACTERS, WEAPONS = 'characters', 'weapons'
# 到哪里核对和领取
PLACES = {WEAPONS: 'forge', CHARACTERS: 'loadout'}
# 没有读到还差几样的武器排在后面
UNKNOWN = 99
# 自动选择时，商店里接连找不到这么多种密函就停下，不再一种一种地找
MISSES = 3
# 不能推进的原因里，这两种另外说明
MAKING, SHORT = '正在铸造或待领取', '线索不足'


@dataclass(frozen=True)
class Target:
    section: str
    name: str
    owned: bool | None
    level: int | None
    # 商店里的写法，没有这种密函时是 None
    letter: str | None
    # 上次更新密函清单时有几张
    letters: int | None = None


class Unknown(Exception):
    """填写的名称认不出是哪个角色或武器。"""


def targets(data, sections=(CHARACTERS, WEAPONS), names=()):
    """(要完成的, 填写了但是已经完成的名称)。自动选择时，武器只要没有的，商店里没有密函的也留着，可能已经集齐。"""
    data = corrected(data, shop=False)
    goals = {CHARACTERS: character_goals(data), WEAPONS: weapon_goals(data)}
    found = [target(section, goal) for section in goals for goal in goals[section] if goal['short'] != 0 and goal.get('to_get') != 0]
    if not names:
        found = [t for t in found if t.section in sections and (t.section == CHARACTERS or t.owned is False)]
        return sorted(found, key=lambda t: (t.owned is not False, -(t.level or 0))), []
    every = [{'name': i['name']} for i in [*people_of(data)[0], *arms_of(data)] if i['name']]
    asked = {name: listed(name) or name for name in names}
    known = pair(asked.values(), every)
    if missing := [name for name, real in asked.items() if not known.get(real)]:
        raise Unknown('、'.join(missing))
    wanted = [known[real]['name'] for real in asked.values()]
    by_name = {t.name: t for t in found}
    return [by_name[n] for n in dict.fromkeys(wanted) if n in by_name], [n for n in dict.fromkeys(wanted) if n not in by_name]


def target(section, goal):
    way = next((way for way in goal['ways'] if way['do'] == 'letters'), None)
    return Target(section, goal['name'], goal['owned'], goal['have'], way and way['name'], way and way['held'])


class Commission(Smith):
    """铸造和准备共用材料合计不超过 most 把。还缺设计稿或专用部件的要先刷密函，不为它们准备材料。

    unowned 为真时，清单里没有、游戏里已经有的不再铸造。started 是之前已经为它们开始铸造材料的武器，也算在 most 里。
    """

    def __init__(self, unowned=False, started=(), **options):
        super().__init__(**options)
        self.unowned, self.started = unowned, set(started)

    def asked_for(self, row):
        return super().asked_for(row) and (not self.unowned or row.owned == 0)

    @property
    def finished(self):
        return self.full if self.starts is None else super().finished

    @property
    def room(self):
        return self.most - len(self.started | {weapon(r.name) or r.name for r in self.made})

    @property
    def full(self):
        return self.room <= 0

    def targets(self):
        ready = lambda row: not any(c.need == 1 and c.short for c in row.costs)
        return [(real, row) for real, row in super().targets() if real not in self.started and ready(row)]


class Pursuit:
    """每次先核对，再决定刷哪一种密函。real 为假时只核对和列出计划，不打关卡。

    clues 是最多使用的线索，reserve 是要保留的线索，rounds 是每局轮次，也是每种密函补到的张数。
    """

    def __init__(self, wanted, named=False, real=False, most=1, runs=5, rounds=10, clues=200, reserve=0, patient=False):
        self.wanted, self.named, self.real, self.most = list(wanted), named, real, most
        self.most_runs, self.rounds, self.clues, self.reserve, self.patient = runs, rounds, clues, reserve, patient
        self.runs, self.spent, self.bought, self.misses = 0, 0, 0, 0
        # 还没有核对的地方
        self.visits = {PLACES[t.section] for t in wanted}
        # 完成的 [说明]；等共用材料的武器；不再考虑的 {名称: 原因}；武器还差几样只有密函能给的东西
        self.done, self.waiting, self.dropped, self.needs = [], [], {}, {}
        # 为等材料的武器开始铸造的 {材料: 次数}
        self.batches = {}
        # 正在刷的，手上有几张它的密函；没有补过的是 None
        self.target, self.held = None, None
        # 现在没有合适委托的部分，是不是已经等过一次
        self.closed, self.waited = set(), False
        # 线索不够了，只能用手上还有的密函
        self.short = False
        # 不能再继续的原因：limit 是打够了，unfound 是接连找不到密函
        self.why = None

    def step(self):
        """现在该做的事。同一时刻可以问很多次。"""
        if self.left <= 0:
            return 'finish'
        if self.visits:
            return 'forge' if PLACES[WEAPONS] in self.visits else 'loadout'
        if self.why:
            return 'finish'
        self.choose()
        if not self.target:
            return 'wait' if self.closed and self.patient and not self.waited else 'finish'
        if self.held is None:
            return 'buy'
        return 'play' if self.real else 'finish'

    @property
    def left(self):
        return self.most - len(self.done) - len(self.waiting)

    def pending(self, section):
        """还可以铸造或解锁的。"""
        return [t for t in self.wanted if t.section == section and t.name not in self.dropped]

    def options(self):
        """还能靠密函推进的，先刷的在前。"""
        able = [t for t in self.wanted if t.letter and t.name not in {*self.dropped, *self.waiting} and self.missing(t) != 0]
        if self.short:
            able = [t for t in able if t is self.target or t.letters or self.named and t.letters is None]
        return able if self.named else sorted(able, key=lambda t: (t.owned is not False, self.missing(t)))

    def missing(self, target):
        """武器还差几样只有密函能给的东西。角色的思绪片段攒够以前都要刷。"""
        return self.needs.get(target.name, UNKNOWN) if target.section == WEAPONS else UNKNOWN

    def choose(self):
        able = [t for t in self.options() if t.section not in self.closed]
        if self.target not in able:
            self.target, self.held = able[0] if able else None, None

    def forged(self, smith):
        """看过铸造页了。"""
        self.visits.discard(PLACES[WEAPONS])
        self.done += [f'{"开始铸造" if self.real else "可以铸造"}「{weapon(r.name) or r.name}」' for r in smith.made]
        made = {weapon(r.name) or r.name for r in smith.made}
        self.waiting = [name for name in self.waiting if name not in made]
        if {*(smith.starts or ())} <= {*smith.batches}:
            self.waiting += [name for name in smith.waiting if name not in self.waiting]
            self.batches.update(smith.batches)
        else:
            self.dropped.update(dict.fromkeys(smith.waiting, '未能开始铸造共用材料，请在游戏中确认'))
        raw, rows = dict(smith.lacking), {weapon(r.name) or r.name: r for r in smith.weapon_rows}
        for t in self.pending(WEAPONS):
            row = rows.get(t.name)
            if t.name in made:
                self.dropped[t.name] = None
            elif row and row.making:
                self.dropped[t.name] = MAKING
            elif row and row.owned and not self.named:
                self.dropped[t.name] = '已拥有'
            elif t.name in raw:
                self.dropped[t.name] = lacks(raw[t.name], smith.unclaimed)
            elif t.name not in self.waiting:
                self.needs[t.name] = needs(t.name, row)
                if self.needs[t.name] is None:
                    self.dropped[t.name] = '有数字未能读取'
                elif not self.needs[t.name] and self.left > 0:
                    self.dropped[t.name] = '铜币不足' if smith.poor else '材料不足或共用材料的数量未能读取'

    def unlocked(self, job):
        """看过「整备」了。recalled 是新的角色，grown 是 [(角色, 第几根源)]。"""
        self.visits.discard(PLACES[CHARACTERS])
        verb = '解锁' if self.real else '可以解锁'
        self.done += [f'{verb}角色「{name}」' for name, _ in job.recalled]
        self.done += [f'{verb}「{name}」的{title(number)}' for name, number in job.grown]
        finished = [name for name, number in job.grown if number == TOP]
        for t in self.pending(CHARACTERS):
            if any(near(t.name, name) for name in finished):
                self.dropped[t.name] = None
            elif any(near(t.name, name) for name in job.unread):
                self.dropped[t.name] = '思绪片段的数量未能读取'

    def order(self):
        """这一次买密函的上限。"""
        return Limits(self.rounds, self.clues - self.spent, self.reserve)

    def stocked(self, errand):
        """看过商店了。"""
        name = self.target.letter
        self.spent += errand.spent if self.real else 0
        count = sum(b[2] for b in errand.bought) + sum(r[2] for r in errand.rehearsed)
        self.bought += count
        self.held = errand.held.get(name)
        if name in errand.unfound:
            self.misses += 1
            self.drop('密函商店中没有找到这种密函')
            if not self.named and self.misses >= MISSES:
                self.why = 'unfound'
        elif self.held is None or not self.held and errand.unsure:
            self.drop('密函的持有数未能读取，或未能完成购买')
        elif not self.held and not count:
            self.short = True
            self.drop(SHORT)

    def drop(self, why):
        self.dropped[self.target.name], self.target, self.held = why, None, None

    def played(self, spent=1):
        self.runs, self.waited, self.held = self.runs + spent, False, None
        self.visits.add(PLACES[self.target.section])
        if self.runs >= self.most_runs:
            self.why = 'limit'

    def unusable(self):
        """商店里显示有，进入委托时却选不到。"""
        self.drop('委托的密函列表中没有找到这种密函')

    def no_mission(self):
        self.closed.add(self.target.section)
        self.target, self.held = None, None

    def refreshed(self):
        self.closed, self.waited = set(), True

    @property
    def busy(self):
        return [name for name, why in self.dropped.items() if why == MAKING]

    def blocked(self):
        """不能推进的 [(名称, 原因)]。自动选择时，商店里没有密函的不用说。"""
        unsold = [t for t in self.wanted if self.named and not t.letter and t.name not in {*self.dropped, *self.waiting}]
        found = [(name, why) for name, why in self.dropped.items() if why and why not in (MAKING, SHORT)]
        return found + [(t.name, '商店中没有这种密函') for t in unsold if self.missing(t)]


def lacks(materials, unclaimed):
    """共用材料没法补齐的原因。materials 是 {名称: 差几个}，没有读出来的是 None。"""
    if done := [name for name in materials if name in unclaimed]:
        return f'共用材料「{"、".join(done)}」已铸造完成，尚未领取'
    if unread := [name for name, count in materials.items() if count is None]:
        return f'共用材料「{"、".join(unread)}」的数量未能读取'
    return f'缺少无法铸造的共用材料：{"、".join(materials)}'


def needs(name, row):
    """这把武器还差几样只有密函能给的东西。铸造列表里没有的，说明一样都没有。没读出来的是 None。"""
    if row:
        own = [c for c in row.costs if c.need == 1]
        return None if row.plans is None or any(c.short is None for c in row.costs) else (not row.plans) + sum(c.short for c in own)
    known = recipe(name)
    return 1 + sum(need == 1 for _, need in known.costs) if known else UNKNOWN
