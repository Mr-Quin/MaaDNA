"""在格子列表里从头看到尾：等画面停稳、对上是第几行、滚动。看什么由用它的一方决定。"""

import time

from src.inventory.errand import Wrong
from src.inventory.grid import Walk

# 画面停下来这么久才算停稳，不然会点到旁边的格子
CALM = 0.2
# 停着的画面，两帧之间文字的高度最多差这么多
JITTER = 0.003
# 滚动以后至少等这么久，还在原处才再滚一次
ROLL_WAIT = 1.2
ROLLS = 5
DRIFT_WAIT = 5
# 接不上时，最多这么多次回到顶部重新往下找
RETURNS = 3


class Browse:
    def __init__(self, grid, now=time.monotonic):
        self.grid, self.now = grid, now
        self.walk, self.view, self.since, self.lost = None, [], 0, None
        self.rolls, self.rolled, self.placed = 0, 0, None
        # 有没有往上滚过，和是不是已经从顶部开始数
        self.topped = self.started = False
        self.returns = 0

    def see(self, lines, total):
        """停稳并且知道在第几行时返回 True，placed 是 {第几行: Line}。还没滚到顶时返回 'top'。"""
        view = [line.y for line in lines]
        if len(view) != len(self.view) or any(abs(a - b) > JITTER for a, b in zip(view, self.view)):
            self.view, self.since = view, self.now()
        if not lines or self.now() - self.since < CALM:
            return False
        if self.rolls and not self.started and self.now() - self.rolled < ROLL_WAIT:
            return False
        if self.walk and total != self.walk.total:
            raise Wrong('总数读取前后不一致')
        if not self.started:
            # 停在中间某一行时，高度可能和顶部的差不多，所以开始前总要往上滚一次
            if not self.topped or abs(lines[0].y - self.grid.first) > 0.01:
                return 'top' if self.can_roll() else False
            self.walk, self.rolls = Walk(self.grid, total, self.walk and self.walk.titles), 0
            self.started = True
        before, self.placed = self.walk.above, self.walk.locate(lines)
        if not self.placed:
            self.lost = self.lost or self.now()
            if self.now() - self.lost > DRIFT_WAIT:
                self.start_over()
            return False
        self.lost = None
        if abs(self.walk.above - before) > 0.1:
            self.rolls = 0
        return not self.rolls or self.now() - self.rolled >= ROLL_WAIT

    def start_over(self):
        """一下滚过两页，前后就接不上了，只能从头再读。读到过的名称留着，用来核对。"""
        if self.returns >= RETURNS:
            raise Wrong('翻页后无法与前一页对应')
        self.returns += 1
        self.topped = self.started = False
        self.rolls, self.lost = 0, None

    def can_roll(self):
        if self.rolls >= ROLLS:
            raise Wrong('列表未能滚动')
        return True

    def roll(self):
        self.rolls, self.rolled = self.rolls + 1, self.now()
        if self.started:
            self.walk.scrolled()
        else:
            self.topped = True
