"""把「陈列室」的角色、近战武器和远程武器看一遍的每一步。只进出这三页和滚动。

步骤名和 assets/resource/base/pipeline/Inventory/Roster.json 里各节点的参数对应。
"""

import time

from src.inventory import roster as R
from src.inventory.browse import Browse
from src.inventory.errand import Wrong

CENTER = (0.5, 0.5)


class Gallery:
    def __init__(self, kinds=tuple(R.KINDS), now=time.monotonic):
        self.kinds, self.now = list(kinds), now
        # 看完的种类：种类 -> (总数, 内容)
        self.done, self.problem, self.whole = {}, None, len(self.kinds)
        self.fresh()

    def fresh(self):
        self.list, self.levels = Browse(R.GRID, self.now), {}

    def progress(self):
        """从外到内：(看完了几个, 一共几个, 单位)。"""
        parts, walk = [(len(self.done), self.whole, '类')], self.list.walk
        return parts + [(min(len(self.levels) * R.GRID.columns, walk.total), walk.total, '个')] if walk else parts

    def step(self, page):
        """(步骤, 点的位置)。这一帧还不能判断时返回 None。同一帧可以问很多次。"""
        if self.problem:
            return 'stop', CENTER
        if not page:
            return None
        if not self.kinds:
            return 'finish', CENTER
        kind = self.kinds[0]
        if page.kind != kind:
            return ('back', CENTER) if page.kind else ('enter', R.KINDS[kind])
        if not page.total:
            return None
        try:
            return self.look(page)
        except Wrong as e:
            self.problem = f'{kind}：{e}'
            return 'stop', CENTER

    def look(self, page):
        seen = self.list.see(page.lines, page.total[1])
        if seen is not True:
            return (seen, CENTER) if seen else None
        rows = {line.y: levels for line, levels in zip(page.lines, page.levels)}
        for n, line in self.list.placed.items():
            if self.list.walk.clear(line):
                self.levels.setdefault(n, rows[line.y])
        if set(self.levels) == set(range(R.GRID.lines(page.total[1]))):
            if unread := sum(not self.list.walk.name(n) for n in range(page.total[1])):
                raise Wrong(f'{unread} 个名称未能读取')
            return 'next', CENTER
        return ('scroll', CENTER) if self.list.can_roll() else None

    def take(self, step, page):
        """这一步马上要做，记下来。"""
        if step in ('scroll', 'top'):
            self.list.roll()
        elif step == 'next':
            kind, (owned, count) = self.kinds.pop(0), page.total
            self.done[kind] = page.total, [self.entry(kind, n, n < owned) for n in range(count)]
            self.fresh()

    def entry(self, kind, n, owned):
        row, column = divmod(n, R.GRID.columns)
        return {'kind': kind, 'name': self.list.walk.name(n), 'owned': owned, 'level': self.levels[row][column]}
