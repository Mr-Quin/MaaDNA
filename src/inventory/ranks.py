"""读金色魔之楔的增幅：在「整备」的魔之楔界面逐个点开，数右边说明里亮了几个菱形。

一个金色的强化到 +5 以后，每用掉一些同名的就亮一个菱形，等级上限加一，亮满五个是 +10。
同名的可以有好几个，各有各的等级，这里只记最高的。

列表只列出当前角色或武器能用的，所以每种属性要各看一个角色。金色的排在最前面，等级高的在前，
看到没有强化过的就不用往后看了。已经装备上的不在列表里，要点装备的位置。

只左键点卡片，不点说明下面的按钮：「卸下」「快捷装配」「增幅」都会改动玩家的装备。
"""

import re
import time
from collections import Counter
from dataclasses import dataclass, replace
from types import SimpleNamespace

import cv2
import numpy as np

from src.inventory import wedges as W
from src.inventory.catalog import element
from src.inventory.collection import which
from src.inventory.errand import Wrong
from src.inventory.match import near

# 不亮菱形时最高 +5，一共五个菱形
BASE = TOP = 5
# 亮起第一个到第五个菱形各用掉几个同名的。来自攻略，没有在游戏里核对过
COSTS = (1, 1, 2, 2, 3)
# 从零到满级一共要几个，包括被增幅的那一个
FULL = 1 + sum(COSTS)
GENERAL = '角色'
ELEMENTS = {'水': 0.218, '火': 0.313, '风': 0.411, '雷': 0.508, '光': 0.604, '暗': 0.702}
CENTER = (0.5, 0.5)

CAST_BUTTON, FIRST, ELEMENT_X = (0.042, 0.847), (0.12, 0.17), 0.058
BUTTON = (0.75, 0.73, 0.8, 0.775)
# 说明里的五个菱形
PIPS_X, PIPS_Y = (0.8961, 0.9109, 0.9258, 0.9398, 0.9547), 0.2194
LIT = 180
TITLE = (0.768, 0.12, 0.935, 0.165)
LOOK = (0.77, 0.12, 0.965, 0.36)
# 列表里看得全的卡片
CARD_X, CARD_STEP, CARDS, CARD_Y = 0.0365, 0.0594, 15, 0.87
# 每个装备位置第一个菱形的中心，和从它到卡片中间的距离
SLOTS = (
    *((x, 0.3986) for x in (0.1676, 0.2723, 0.5199, 0.6238)),
    *((x, 0.6167) for x in (0.1371, 0.2410, 0.5512, 0.6551)),
    *((x, 0.5069) for x in (0.1684, 0.2723, 0.5223, 0.6262)),
    (0.3973, 0.5264),
)
TO_CARD = 0.019, -0.075
# 左边的角色和武器，等级写在头像下面
PORTRAITS, TO_FACE = (0, 0.16, 0.07, 0.7), -0.04
HIDING = (0.9755, 0.755, 0.9835, 0.77)

CALM = 0.35
# 点了以后画面没有变，过这么久再点
AGAIN = 2.5
# 打开界面的按钮点两次，第二次可能落在新打开的界面上，所以多等一会儿
OPEN_AGAIN = 6
TRIES = 5
OPEN_WAIT = 1.6
ROLLS = 12


def group(kind):
    """按适用类型分的组。看一个角色，读到的是「角色」和它那种属性两组。"""
    return element(kind) or re.split('[，,]', kind or '')[0]


def card(n):
    return CARD_X + CARD_STEP * n, CARD_Y


def title(group):
    return f'{group}属性角色' if group in ELEMENTS else group or '未知类型'


@dataclass(frozen=True)
class Panel:
    name: str
    color: str | None
    kind: str | None
    level: int | None
    rank: int | None
    look: np.ndarray

    def differs(self, other):
        return other is None or np.count_nonzero(cv2.absdiff(self.look, other.look) > 60) > 25


@dataclass(frozen=True)
class Page:
    # 整备、替换角色 或 魔之楔
    kind: str
    # 右边属性里写的，正在看的角色是哪种属性
    element: str | None = None
    # 「替换角色」里选中的属性
    picked: str | None = None
    button: tuple | None = None
    faces: tuple = ()
    title: str = ''
    slots: tuple = ()
    hiding: bool = False
    panel: Panel | None = None


def read_page(scr, line=None):
    title = ''.join(i['t'] for i in scr.items_in((0.04, 0, 0.2, 0.05)))
    found = scr.match(r'^([光暗水火雷风])属性攻击', (0.74, 0.17, 0.86, 0.28))
    button = scr.first('魔之楔', BUTTON)
    seen = {'element': found[1][1] if found else None, 'button': (button['x'], button['y']) if button else None}
    if title.startswith('替换角色'):
        picked = scr.match('^([光暗水火雷风])属性$', (0.14, 0.05, 0.22, 0.09))
        return Page('替换角色', picked=picked[1][1] if picked else None, **seen)
    if title.startswith('魔之楔/'):
        faces = tuple(i['y'] for i in scr.items_in(PORTRAITS, lambda i: re.search(r'[VvYy]\W*\d', i['t'])))
        slots = tuple(n for n, (x, y) in enumerate(SLOTS) if lit(scr, x, y))
        # 有说明时，属性被挡住了
        panel = read_panel(scr)
        hiding = scr.brightness(*HIDING) > 110
        return Page('魔之楔', element=seen['element'], faces=faces, title=title[4:], slots=slots, hiding=hiding, panel=panel)
    if '整备' in title and scr.first('角色', (0.12, 0.06, 0.165, 0.09)):
        return Page('整备', **seen)
    return None


def glow(scr, x, y):
    """一个菱形正中间最亮的地方。亮的部分只有三四个像素宽，取平均会被黑边拉低。"""
    return int(scr._crop(x - 0.0016, y - 0.0014, x + 0.0024, y + 0.0028).max())


def lit(scr, x, y):
    """装备位置的第一个菱形亮着。没有菱形的卡片整片都亮，菱形两边是黑的。"""
    row = scr._crop(x - 0.0045, y, x + 0.0045, y + 0.0014)
    return glow(scr, x, y) > LIT and int(row.min()) < 60


def read_panel(scr):
    if not scr.items_in((0.77, 0.22, 0.85, 0.25), lambda i: '耐受值' in i['t']):
        return None
    name = W.right(''.join(i['t'] for i in scr.items_in(TITLE)))
    kind = scr.match(W.SUITS, (0.77, 0.26, 0.97, 0.5))
    level = scr.match(r'\+(\d+)', (0.92, 0.225, 0.966, 0.252))
    color, level = W.color(scr, TITLE), int(level[1][1]) if level else None
    return Panel(name, color, kind[1][1] if kind else None, level, rank_of(scr, level) if color == '金' else None, scr._crop(*LOOK))


def rank_of(scr, level):
    """亮了几个菱形。和等级对不上时是 None。"""
    on = [glow(scr, x, PIPS_Y) > LIT for x in PIPS_X]
    rank = sum(on)
    return rank if on == sorted(on, reverse=True) and level is not None and level <= BASE + rank else None


class Ranks:
    """看一遍要看的组。步骤名和 assets/resource/base/pipeline/Inventory/Ranks.json 里各节点的参数对应。"""

    def __init__(self, items, now=time.monotonic):
        # 没有持有的也要留着：清单可能是旧的，新得到的会被当成名称只差一个字的另一个
        self.items, self.now = [i for i in items if i['color'] == '金'], now
        self.wanted = {group(i['kind']) for i in self.items if i['held'] != 0}
        self.left = {*self.wanted}
        # 看完的组，和每个亮了菱形的魔之楔：在 items 里第几个 -> 亮了几个
        self.done, self.best = set(), {}
        self.problem, self.doubts = None, []
        # 看过了队伍里的角色和武器；没有角色可看的属性
        self.team, self.absent = False, set()
        self.asked, self.asks, self.asked_at, self.plan = None, 0, 0, None
        self.leave()

    def leave(self):
        self.title, self.since, self.face, self.faces = None, None, 0, ()
        self.fresh()

    def fresh(self):
        """换到另一个角色或武器。"""
        self.cards, self.slots, self.groups, self.unsure = 0, None, set(), set()
        self.lit, self.counted = Counter(), None
        self.rolls, self.seen, self.before, self.view = 0, [], [], None
        self.opening, self.opens, self.opened, self.last = None, 0, 0, None
        self.frame, self.frames, self.aside = None, 0, None

    def progress(self):
        """没有读全的组也不再看，所以按剩下的算。"""
        return [(len(self.wanted) - len(self.left), len(self.wanted), '类')]

    def step(self, page):
        """(步骤, 点的位置)。这一帧还不能判断时返回 None。同一帧可以问很多次。"""
        if self.problem:
            return 'stop', CENTER
        if not page:
            return None
        try:
            if page.kind == '魔之楔':
                return self.look(page)
            return self.route(page)
        except Wrong as e:
            self.problem = str(e)
            return 'stop', CENTER

    def element(self):
        """接下来看哪种属性的角色。只剩通用的没看时，随便一种都可以。"""
        rest = [e for e in ELEMENTS if e not in self.absent]
        found = next((e for e in rest if e in self.left), None)
        return found or (rest[0] if rest and GENERAL in self.left else None)

    def route(self, page):
        if self.title is not None:
            self.leave()
        element = self.element()
        if not self.left or self.team and not element:
            return 'finish', CENTER
        if page.kind == '整备':
            if self.team:
                return self.press('turn', '打开角色列表', CAST_BUTTON)
            return self.press('open', '打开魔之楔', page.button) if page.button else None
        if not self.team:
            return self.press('back', '返回整备', CENTER)
        if page.picked != element:
            return self.press('turn', f'选择{element}属性', (ELEMENT_X, ELEMENTS[element]))
        if page.element == element and page.button:
            return self.press('open', '打开魔之楔', page.button)
        if self.asked == f'选择{element}属性的角色' and self.asks >= 3 and self.now() - self.asked_at > AGAIN:
            self.absent.add(element)
            return None
        return self.press('turn', f'选择{element}属性的角色', FIRST)

    def press(self, step, what, spot):
        """点一个会换画面的地方。过一会儿还没有换才再点。"""
        if what == self.asked:
            if self.now() - self.asked_at < (OPEN_AGAIN if step == 'open' else AGAIN):
                return None
            if self.asks >= TRIES:
                raise Wrong(f'{what}时，画面未发生变化')
        self.plan = what
        return step, spot

    def look(self, page):
        if self.since is None and self.title is not None and near(page.title, self.title):
            return self.press('turn', f'查看左侧第 {self.face + 1} 个', self.portrait(self.face))
        if self.since is None:
            self.title, self.since = page.title, self.now()
        if self.now() - self.since < CALM:
            return None
        if page.hiding:
            raise Wrong('游戏中勾选了「隐藏冲突魔之楔」，列表不完整。请取消勾选后重试')
        self.faces = max(self.faces, page.faces, key=len)
        if self.slots is None and self.now() != self.counted:
            self.counted = self.now()
            self.lit.update(page.slots)
        if self.opening is not None and not self.settle(page):
            return ('card', self.spot()) if self.frames >= 2 and self.now() - self.opened > OPEN_WAIT else None
        if self.cards > CARDS and self.slots is None:
            # 背景里飘过的亮点只会亮一帧
            self.slots = sorted(n for n, seen in self.lit.items() if seen >= 2)
        if self.cards == CARDS:
            if self.rolls >= ROLLS:
                raise Wrong('列表过长，未能查看完整')
            return 'roll', CENTER
        if self.cards < CARDS or self.slots:
            return 'card', self.spot()
        return self.close()

    def portrait(self, n):
        return 0.042, self.faces[n] + TO_FACE

    def spot(self):
        if self.aside:
            return self.aside[0]
        if self.cards < CARDS:
            return card(self.cards)
        x, y = SLOTS[self.slots[0]]
        return x + TO_CARD[0], y + TO_CARD[1]

    def settle(self, page):
        """正在看的这一个的说明出来了就记下。返回 True 时可以点下一处。"""
        panel, now = page.panel, self.now()
        waited = now - self.opened
        # 同一帧里每个节点都会问一次，画面不动时下一帧又和这一帧完全一样，所以按时间分
        if now == self.frame or waited < CALM:
            return False
        self.frame, self.frames = now, self.frames + 1
        # 说明要两帧一样才算显示完
        still, self.view = panel and self.view and not panel.differs(self.view), panel
        changed, late = still and panel.differs(self.last), self.frames >= 2 and waited > OPEN_WAIT
        if self.aside:
            if changed:
                self.last, self.aside = panel, []
            elif late:
                self.aside.pop(0)
            else:
                return False
            self.opening, self.opens = None, 0
            return True
        clear = panel and panel.color and (panel.color != '金' or panel.rank is not None and panel.kind)
        if changed and (clear or self.opens >= 3):
            self.record(panel)
        elif late and still and not changed and self.opens >= 2 and self.aside is None:
            # 和上一个完全一样，可能是没有点中，也可能真的有两个一样的。先点开别的再回来，就能分清
            self.opening, self.opens, self.aside = None, 0, self.elsewhere()
        elif late and self.opens >= 3:
            self.record(None)
        else:
            return False
        return True

    def elsewhere(self):
        """列表里和刚才看的不一样的几张。没有的话试试最右边的，那里的等级最低。"""
        other = [card(n) for n, p in enumerate(self.seen) if p and p.differs(self.last)]
        return other[-2:] or [card(CARDS - 1), card(min(self.cards, CARDS - 2) + 1)]

    def record(self, panel):
        """panel 是 None 时没有读到。这一个角色或武器能用的都不能算看完了，否则会当成没有增幅。"""
        self.opening, self.opens, self.view, self.aside = None, 0, None, None
        if panel:
            self.last = panel
            self.keep(panel)
        if not panel or not panel.color:
            self.unsure = {*self.left}
        if self.cards >= CARDS:
            self.slots.pop(0)
            if panel and panel.color == '金' and not panel.rank:
                self.unsure = {*self.left}
            return
        plain = not panel or panel.color != '金' or panel.rank == 0 and (panel.level or 0) < BASE
        if panel and self.cards == 0 and self.rolls and not self.follows(panel):
            self.unsure, plain = {*self.left}, True
        self.seen.append(panel)
        self.cards = CARDS + 1 if plain else self.cards + 1

    def follows(self, panel):
        """滚动以后的第一张，应该是上一页里第一张后面的某一张。不是的话，没有滚动，或者滚过头了。"""
        return panel.differs(self.before[0]) and any(p and not panel.differs(p) for p in self.before[1:])

    def keep(self, panel):
        if panel.kind:
            self.groups.add(group(panel.kind))
        if panel.color != '金' or panel.rank == 0:
            return
        # 有些名称前面有个小图标，会被读成一个字
        found = which(panel, self.items) or which(replace(panel, name=panel.name[1:]), self.items)
        if panel.rank is None or len(found) != 1:
            self.doubts.append(panel)
            self.unsure = {*self.left}
            return
        self.best[found[0]] = max(panel.rank, self.best.get(found[0], 0))

    def close(self):
        """这一个看完了，换到左边的下一个，没有要看的了就返回。"""
        self.done |= (self.groups & self.left) - self.unsure
        rest = self.left - self.groups
        if self.face + 1 < len(self.faces) and rest - {*ELEMENTS, GENERAL}:
            return self.press('turn', f'查看左侧第 {self.face + 2} 个', self.portrait(self.face + 1))
        return self.press('back', '返回', CENTER)

    def take(self, step, page):
        """这一步马上要做，记下来。"""
        if step == 'card':
            self.opening, self.opened, self.opens = True, self.now(), self.opens + 1
            self.view, self.frames = None, 0
        elif step == 'roll':
            self.rolls, self.cards, self.before, self.seen = self.rolls + 1, 0, self.seen, []
        elif step in ('open', 'turn', 'back'):
            self.asks = self.asks + 1 if self.plan == self.asked else 1
            self.asked, self.asked_at = self.plan, self.now()
            if self.title is None:
                self.groups = {GENERAL, page.element} if step == 'open' and page.element else set()
                return
            # 离开这一个：看过的组不管读没读全，都不再看第二遍
            self.left -= self.groups
            self.team = True
            if step == 'turn' and self.asks == 1:
                self.face += 1
                self.fresh()
                self.since = None

    def found(self):
        """[(组, [{name, color, kind, group, rank}])]，只有看完的组。没有看到亮菱形的是 0。"""
        rows = [
            {**{f: i[f] for f in ('name', 'color', 'kind')}, 'group': group(i['kind']), 'rank': self.best.get(n, 0)}
            for n, i in enumerate(self.items)
            if i['held'] != 0 or n in self.best
        ]
        return [(g, [r for r in rows if r['group'] == g]) for g in sorted(self.done)]


def ranked(data):
    """给持有的金色魔之楔加上 rank：最高的那一个亮了几个菱形。没有读过的是 None。"""
    wedges = data.get('wedges') or {}
    items = [dict(i) for i in wedges.get('items') or []]
    gold = [i for i in items if i['color'] == '金']
    for item in gold:
        if item['held'] != 0:
            item['rank'] = None
    for known in (data.get('wedge_ranks') or {}).get('items') or []:
        # 重新读过清单以后，名称可能读得不一样
        found = which(SimpleNamespace(**known), gold)
        if len(found) == 1 and 'rank' in gold[found[0]]:
            gold[found[0]]['rank'] = known['rank']
    return {**data, 'wedges': {**wedges, 'items': items}} if items else data
