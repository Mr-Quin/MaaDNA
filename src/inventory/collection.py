"""把「魔之楔图鉴」的五个分类逐格看一遍的每一步。只点格子、换分类和滚动。

步骤名和 assets/resource/base/pipeline/Inventory/Wedges.json 里各节点的参数对应。
"""

import time

from src.inventory import wedges as W
from src.inventory.browse import CALM, Browse
from src.inventory.craft import one_off
from src.inventory.errand import Wrong
from src.inventory.grid import alike
from src.inventory.match import core

CENTER = (0.5, 0.5)
# 点了以后说明还没换，过这么久再点一次
OPEN_WAIT = 1.5
OPENS = 4
# 说明没有读全的、名称和格子上的对不上的，最多这么多个
DOUBTS = 12


class Moved(Exception):
    """格子里不是以前读到的那个，这个分类要从头看。"""


class Collection:
    def __init__(self, tabs=tuple(W.TABS), now=time.monotonic, known=None):
        """known 是 {分类: (总数, 以前读到的全部, 要看的是第几个)}：总数没有变的只看这几个，变了的位置也变了，整个重看。"""
        self.tabs, self.now, self.known = list(tabs), now, dict(known or {})
        # 看完的分类：分类 -> (总数, 内容)。只看了几个的在 partly 里：分类 -> {第几个: 内容}
        self.done, self.partly, self.problem = {}, {}, None
        self.last, self.doubts, self.whole = None, [], len(self.tabs)
        self.fresh()

    def fresh(self):
        self.list, self.found = Browse(W.GRID, self.now), {}
        self.asking, self.opens, self.opened = None, 0, 0
        self.total, self.since = None, 0

    def progress(self):
        """从外到内：(看完了几个, 一共几个, 单位)。"""
        parts = [(self.whole - len(self.tabs), self.whole, '类')]
        return parts + [(len(self.found), self.list.walk.total, '个')] if self.list.walk else parts

    def step(self, page):
        """(步骤, 点的位置)。这一帧还不能判断时返回 None。同一帧可以问很多次。"""
        if self.problem:
            return 'stop', CENTER
        if not page:
            return None
        if not self.tabs:
            return 'finish', CENTER
        tab = self.tabs[0]
        if page.tab and page.tab != tab:
            return 'tab', (W.TABS[tab][0], W.TAB_Y)
        if not page.tab or not page.total:
            return None
        try:
            return self.look(page)
        except Moved:
            return None
        except Wrong as e:
            self.problem = f'{tab}分类：{e}'
            return 'stop', CENTER

    def look(self, page):
        tab = self.tabs[0]
        if tab in self.known:
            # 刚换分类时，总数可能还是上一个分类的
            if page.total != self.total:
                self.total, self.since = page.total, self.now()
            if self.now() - self.since < CALM:
                return None
            if page.total != self.known[tab][0]:
                del self.known[tab]
            elif not self.known[tab][2]:
                return 'next', CENTER
        seen = self.list.see(page.lines, page.total[1])
        if seen is not True:
            return (seen, CENTER) if seen else None
        self.settle(page.detail)
        n = self.following(page)
        if n is None:
            return 'next', CENTER
        spot = self.list.walk.spot(n, self.list.placed)
        if not spot:
            return ('scroll', CENTER) if self.list.can_roll() else None
        if self.asking is not None and self.now() - self.opened < OPEN_WAIT:
            return None
        if self.opens >= OPENS:
            raise Wrong(f'点击第 {n + 1} 个后，说明没有变化')
        return 'cell', (spot[0], spot[1] - W.ICON_UP)

    def following(self, page):
        """接下来看第几个，都看过了时返回 None。"""
        known = self.known.get(self.tabs[0])
        return next((n for n in (sorted(known[2]) if known else range(page.total[1])) if n not in self.found), None)

    def settle(self, detail):
        """正在看的这一格的说明出来了就记下。"""
        n, known = self.asking, self.known.get(self.tabs[0])
        if n is None or not detail or not known and not detail.differs(self.last):
            return
        if known and which(detail, known[1]) != [n]:
            # 可能还没显示完，也可能点到了旁边。再点一次还是这样，就是位置变了
            if self.opens < 2 or self.now() - self.opened < CALM:
                return
            del self.known[self.tabs[0]]
            self.fresh()
            raise Moved
        title = self.list.walk.name(n)
        if not detail.whole or title and not alike(title, detail.name.split('之', 1)[-1]):
            # 可能还没显示完，也可能点到了旁边。再点一次还是这样，就以说明为准
            if self.opens < 2 or self.now() - self.opened < CALM:
                return
            self.doubts.append((title, detail))
            if len(self.doubts) > DOUBTS:
                raise Wrong(f'{len(self.doubts)} 个魔之楔的说明未能读全或名称不一致')
        self.found[n], self.last, self.asking, self.opens = detail, detail, None, 0

    def take(self, step, page):
        """这一步马上要做，记下来。"""
        if step == 'cell':
            self.asking, self.opened, self.opens = self.following(page), self.now(), self.opens + 1
        elif step in ('scroll', 'top'):
            self.list.roll()
        elif step == 'next':
            tab, collected = self.tabs.pop(0), page.total[0]
            items = {n: entry(tab, detail, n < collected) for n, detail in sorted(self.found.items())}
            if tab in self.known:
                before = self.known[tab][1]
                self.partly[tab] = {n: i if self.found[n].whole else {**before[n], **read(i)} for n, i in items.items()}
            else:
                self.done[tab] = page.total, list(items.values())
            self.fresh()


def which(detail, items):
    """说明可能是 items 里的第几个。名称都不一样时，差一个字的也算；没读出来的不比。"""
    named = [n for n, i in enumerate(items) if core(i['name']) == core(detail.name)]
    named = named or [n for n, i in enumerate(items) if one_off(i['name'], detail.name)]
    agree = lambda a, b: not a or not b or core(a) == core(b)
    return [n for n in named if agree(detail.color, items[n]['color']) and agree(detail.kind, items[n]['kind'])]


def read(item):
    return {key: value for key, value in item.items() if value not in (None, [])}


def entry(tab, detail, seen):
    fields = ('name', 'color', 'kind', 'stat', 'cap', 'held')
    routes = {'craft': detail.craft, 'letters': detail.letters, 'from': list(detail.sources)}
    return {'tab': tab, **{f: getattr(detail, f) for f in fields}, 'seen': seen, **routes}
