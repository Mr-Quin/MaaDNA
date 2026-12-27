"""把「铸造」页的几个分类从头到尾看一遍的每一步。只翻页和查看材料说明，不会铸造。

步骤名和 assets/resource/base/pipeline/Inventory/Forge.json 里各节点的参数对应。
"""

import time
from collections import Counter
from dataclasses import replace
from difflib import SequenceMatcher
from itertools import pairwise

from src.inventory import forge as F
from src.inventory.errand import STILL, TRIES, Wrong

CENTER = (0.27, 0.5)
# 点了材料以后最多等这么久，说明还没出来就再点一次
OPEN_WAIT = 2
OPENS = 3
# 接不上前一页，或者中间有一行没读到时，可能只是还在滚动，过这么久还不行才停
DRIFT_WAIT = 4
# 少于这么多行时列表可能本来就不用滚动
FULL = 5
# 列表这么久没动过才点材料，不然会点到旁边的行
CALM = 0.3
# 行的高度可以差这么多
LOOSE = 0.012


class Entry:
    """一个配方。同一行在前后几页会看到几次，用数字读得全的那次，名称取看到最多次的。"""

    def __init__(self, row):
        self.row, self.titles = row, Counter([row.name])
        # 第几种材料 -> 材料说明；None 是没能读出来
        self.tips = {}

    def seen(self, row):
        self.titles[row.name] += 1
        if row.sound or row.making or not self.row.sound and unread(row) < unread(self.row):
            self.row = row

    @property
    def name(self):
        return max(self.titles, key=lambda t: (self.titles[t], len(t)))


def unread(row):
    return sum(v is None for v in (row.plans, row.owned, row.ready)) + sum(c.short is None for c in row.costs)


def view_of(rows):
    return [r.name for r in rows], rows[0].y if rows else None


def same_view(view, rows):
    names, y = view
    return bool(rows) and names == [r.name for r in rows] and abs(rows[0].y - y) < 0.01


def numbers(row):
    return row.batch, row.plans, row.owned, row.coins, *(v for c in row.costs for v in (c.have, c.need))


def likeness(a, b):
    """两行有多像，不可能是同一行时为 0。

    看的时候数量不会变，所以读错一个字的名称靠数字认，读错数字的靠名称认。只差一个字的两种材料数量不同。
    """
    if len(a.costs) != len(b.costs):
        return 0
    name = SequenceMatcher(None, a.name, b.name).ratio()
    pairs = [x == y for x, y in zip(numbers(a), numbers(b)) if None not in (x, y)]
    return (name + sum(pairs) / len(pairs)) / 2 if name >= 0.9 or name >= 0.5 and all(pairs) else 0


class Survey:
    """known(分类, 名称, 第几种, 需要数) 返回以前读过的材料说明，没有时为 None。"""

    def __init__(self, tabs=tuple(F.TABS), known=lambda *_: None, now=time.monotonic):
        self.tabs, self.known, self.now = list(tabs), known, now
        self.found, self.problem = {tab: [] for tab in tabs}, None
        self.last, self.repeats, self.whole = None, 0, len(self.tabs)
        # 现在的画面和它第一次出现的时间
        self.view, self.since = None, 0
        self.fresh()

    def fresh(self):
        # 上一次往上滚之前和往下滚之前的画面
        self.above, self.before = None, None
        self.scrolls, self.moved = 0, False
        # 正在查看的 (配方, 第几种)，点过几次，什么时候点的
        self.asking, self.opens, self.opened = None, 0, 0
        self.adrift = None
        # 上一页的第一行是第几个，有几行
        self.at, self.span = 0, 0

    def progress(self):
        # 一个分类有多少配方，看完才知道
        return [(self.whole - len(self.tabs), self.whole, '类')]

    @property
    def entries(self):
        return self.found[self.tabs[0]]

    def step(self, page):
        """(步骤, 点的位置)。这一帧还不能判断时返回 None。同一帧可以问很多次。"""
        if self.problem:
            return 'stop', CENTER
        if not page:
            return None
        if not self.tabs:
            return 'finish', CENTER
        if page.tip:
            return ('tip' if self.asking and self.right(page.tip) else 'close'), F.BLANK
        if page.tab != self.tabs[0]:
            return 'tab', (F.TABS[self.tabs[0]], F.TAB_Y)
        if not self.entries and not self.at_top(page.rows):
            return 'top', CENTER
        if page.rows and not (self.view and same_view(self.view, page.rows)):
            self.view, self.since = view_of(page.rows), self.now()
        if not page.rows or self.asking and self.now() - self.opened < OPEN_WAIT:
            return None
        try:
            if not self.joined(page.rows):
                return None
            if wanted := self.unnamed(page.rows):
                if self.now() - self.since < CALM:
                    return None
                return 'icon', F.icon(*wanted)
            return ('next' if self.at_end(page.rows) else 'scroll'), CENTER
        except Wrong as e:
            self.problem = str(e)
            return 'stop', CENTER

    def take(self, step, spot, page):
        """这一步马上要做，记下来。"""
        view = (page.tab, page.tip, page.ask, tuple((r.name, round(r.y, 2)) for r in page.rows)) if page else None
        self.repeats = self.repeats + 1 if (step, spot, view) == self.last else 0
        self.last = step, spot, view
        if self.repeats >= TRIES:
            self.problem = '多次点击后画面没有变化'
        if step == 'top':
            self.above = view_of(page.rows)
        elif step == 'scroll':
            self.noted(page.rows)
            self.moved = self.moved or self.before is not None and not same_view(self.before, page.rows)
            self.scrolls = self.scrolls + 1 if self.before is not None and same_view(self.before, page.rows) else 1
            self.before = view_of(page.rows)
        elif step == 'icon':
            row, n = self.unnamed(page.rows)
            entry = self.noted(page.rows)[page.rows.index(row)]
            self.opens = self.opens + 1 if self.asking == (entry, n) else 1
            self.asking, self.opened = (entry, n), self.now()
            if self.opens > OPENS:
                entry.tips[n], self.asking = None, None
        elif step == 'tip':
            entry, n = self.asking
            entry.tips[n], self.asking = page.tip, None
        elif step == 'next':
            self.noted(page.rows)
            self.tabs.pop(0)
            self.fresh()

    def right(self, tip):
        """说明里的持有数要和列表上的一样，不然可能是上一个还没关掉。"""
        entry, n = self.asking
        cost = entry.row.costs[n]
        return bool(tip.name) and (cost.rough or tip.held == cost.have)

    def at_top(self, rows):
        """又往上滚了一次还是同一个画面，而且第一行在顶上的位置。"""
        return bool(rows) and self.above is not None and same_view(self.above, rows) and abs(rows[0].y - F.FIRST) < LOOSE

    def at_end(self, rows):
        if self.scrolls < STILL or not same_view(self.before, rows):
            return False
        if len(rows) >= FULL and (not self.moved or abs(rows[-1].y - F.LAST) > LOOSE):
            raise Wrong('铸造列表未能滚动')
        return True

    def place(self, rows):
        """这一页的第一行在整个列表里是第几个。每次翻不到一页，所以就在上一页里找。"""
        best, found = 0, len(self.entries)
        for start in range(self.at, self.at + self.span):
            scores = [likeness(e.row, r) for e, r in zip(self.entries[start:], rows)]
            if min(scores) and sum(scores) / len(scores) > best:
                best, found = sum(scores) / len(scores), start
        return found

    def joined(self, rows):
        whole = all(abs(b.y - a.y - F.PITCH) < LOOSE for a, b in pairwise(rows))
        if whole and (not self.entries or self.place(rows) < len(self.entries)):
            self.adrift = None
            return True
        self.adrift = self.adrift or self.now()
        if self.now() - self.adrift > DRIFT_WAIT:
            raise Wrong('铸造列表翻页后与前一页没有重复的行，无法确认是否有遗漏' if whole else '铸造列表中有一行无法读取')
        return False

    def noted(self, rows):
        """记下这一页，返回每一行对应的配方。"""
        start, entries = self.place(rows), self.entries
        self.at, self.span = start, len(rows)
        for n, row in enumerate(rows, start):
            if n < len(entries):
                entries[n].seen(row)
            else:
                entries.append(Entry(row))
        return entries[start : start + len(rows)]

    def unnamed(self, rows):
        """下一种要点开看名称的材料，以前读过的不用再看。"""
        start = self.place(rows)
        for n, row in enumerate(rows):
            entry = self.entries[start + n] if start + n < len(self.entries) else None
            for k, cost in enumerate(row.costs):
                if entry and k in entry.tips or not self.wanted(row, cost):
                    continue
                if not self.known(self.tabs[0], row.name, k, cost.need):
                    return row, k
        return None

    def wanted(self, row, cost):
        """不够的材料要知道名称。没有的武器还要看共用的材料是哪一种，才知道够几把用。"""
        if self.tabs[0] == F.WEAPONS:
            # 专用部件每种只要一个，都来自这把武器的密函
            return cost.short is not None and cost.need > 1 and (cost.short or row.owned == 0)
        return cost.short

    def result(self, tab):
        """读到的配方，写进清单的样子。"""
        return [self.recipe(tab, e) for e in self.found[tab]]

    def recipe(self, tab, entry):
        row = replace(entry.row, name=entry.name)
        costs = []
        for n, cost in enumerate(row.costs):
            tip = entry.tips.get(n)
            told = {'name': tip.name, 'from': list(tip.sources)} if tip else self.known(tab, row.name, n, cost.need) or {}
            costs.append({'have': cost.have, 'need': cost.need, **told})
        return {
            'name': row.name,
            'batch': row.batch,
            'plans': 'unlimited' if row.plans == F.ENDLESS else row.plans,
            'owned': row.owned,
            'costs': costs,
            'coins': row.coins,
            'ready': None if row.contradicts else row.ready,
            **({'making': True} if row.making else {}),
        }
