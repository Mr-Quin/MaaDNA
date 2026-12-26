"""在「铸造」的武器分类里从头到尾看一遍，把材料已齐的武器逐把开始铸造。

游戏会在按钮上写明能不能铸造。每开始一把，共用的材料就少一份，所以后面的行都按新的画面判断。
步骤名和 assets/resource/base/pipeline/Inventory/ForgeMake.json 里各节点的参数对应。
"""

import time

from src.inventory import forge as F
from src.inventory.catalog import letter_among
from src.inventory.errand import Wrong
from src.inventory.survey import CALM, CENTER, Survey

OPEN_WAIT, OPENS = 2.5, 3
# 按钮是「开始铸造」但有数字没读到的行，多读这么久
READ_WAIT = 2
RESULT_WAIT = 10


def matches(a, b):
    """两次读到的是不是同一个名称，可以读错一个字。「告谕圣言」和「告谕圣音」这样只差一个字的两把武器不算。"""
    return bool(a and b) and letter_among(a, [b]) not in (None, -1)


class Smith(Survey):
    """names 里没有名称时只铸造还没有的武器。rehearse 时打开确认窗口核对后点「取消」。"""

    def __init__(self, names=(), most=5, rehearse=True, known=lambda *_: None, now=time.monotonic):
        super().__init__((F.WEAPONS,), known, now)
        self.names, self.most, self.rehearse = list(names), most, rehearse
        # 正在开始铸造的那一行、它在清单里的条目，是不是已经点了「确定」
        self.order, self.entry, self.paid = None, None, False
        self.acted, self.tries = 0, 0
        self.made = []

    def step(self, page):
        if self.problem or not page:
            return super().step(page)
        try:
            if page.ask:
                return self.at_ask(page.ask)
            if self.order and not page.tip:
                return self.at_order(page.rows)
        except Wrong as e:
            self.problem = str(e)
            return 'stop', CENTER
        if len(self.made) >= self.most:
            return 'finish', CENTER
        found = super().step(page)
        if found and found[0] in ('scroll', 'next') and (row := self.wanted_row(page.rows)):
            return ('open', (F.OPEN_X, row.y)) if self.now() - self.since >= CALM else None
        if found and found[0] in ('scroll', 'next') and any(self.unclear(r) for r in page.rows) and self.now() - self.since < READ_WAIT:
            return None
        return found

    def unnamed(self, rows):
        return None

    def wanted_row(self, rows):
        return next((r for r in rows if r.ready and r.sound and self.asked_for(r) and not self.done(r)), None)

    def done(self, row):
        return any(matches(row.name, r.name) for r in self.made)

    def unclear(self, row):
        """能铸造，但是有数字没读到，不能确定该不该铸造。"""
        asked = self.asked_for(row) or not self.names and row.owned is None
        return bool(row.ready and not row.sound and asked and not self.done(row))

    def asked_for(self, row):
        return any(matches(row.name, n) for n in self.names) if self.names else row.owned == 0

    def at_ask(self, ask):
        waited = self.now() - self.acted
        if not self.order:
            # 刚点了「取消」，窗口还没关掉
            if self.rehearse and self.made and waited < RESULT_WAIT:
                return None
            raise Wrong('铸造确认窗口没有关闭' if self.made else '没有点击「开始铸造」却出现了确认窗口')
        if self.paid:
            if waited > RESULT_WAIT:
                raise Wrong(f'点击「确定」后，铸造「{self.order.name}」的确认窗口没有关闭')
            return None
        if None in (ask.ok, ask.cancel, ask.count) or not ask.name:
            if waited > RESULT_WAIT:
                raise Wrong('无法读取铸造确认窗口的内容')
            return None
        if self.rehearse or not self.agrees(ask):
            return 'cancel', ask.cancel
        return 'pay', ask.ok

    def agrees(self, ask):
        return matches(ask.name, self.order.name) and ask.count == self.order.batch

    def at_order(self, rows):
        row = next((r for r in rows if r.name == self.order.name), None) or next(
            (r for r in rows if matches(r.name, self.order.name) and abs(r.y - self.order.y) < 0.03), None
        )
        waited = self.now() - self.acted
        if self.paid:
            if row and row.making:
                return 'made', CENTER
            if waited > RESULT_WAIT:
                raise Wrong(f'点击「确定」后，「{self.order.name}」没有显示为正在铸造')
            return None
        if waited < OPEN_WAIT:
            return None
        if self.tries >= OPENS or not row or not row.ready:
            raise Wrong(f'点击「{self.order.name}」的「开始铸造」后没有出现确认窗口')
        return 'open', (F.OPEN_X, row.y)

    def take(self, step, spot, page):
        super().take(step, spot, page)
        if step == 'open':
            row = next(r for r in page.rows if r.y == spot[1])
            self.tries = self.tries + 1 if self.order else 1
            if not self.order:
                self.order, self.entry = row, self.noted(page.rows)[page.rows.index(row)]
            self.acted = self.now()
        elif step == 'pay':
            self.paid, self.acted = True, self.now()
        elif step == 'cancel':
            if self.agrees(page.ask):
                self.made.append(self.order)
            else:
                self.problem = f'要铸造的是「{self.order.name}」，确认窗口显示的是「{page.ask.name}」×{page.ask.count}，已取消'
            self.order, self.acted = None, self.now()
        elif step == 'made':
            # 正在铸造的那一行不再显示材料，换掉旧的才能和下一页接上
            self.entry.row = next(r for r in page.rows if r.making and matches(r.name, self.order.name))
            self.made.append(self.order)
            self.order, self.paid = None, False

    @property
    def rows(self):
        return [e.row for tab in self.found.values() for e in tab]

    def skipped(self):
        """看到了但没有铸造的：[(名称, 原因)]。"""
        for row in self.rows:
            if self.unclear(row):
                yield row.name, '有数字未能读取'
            elif self.done(row) or not self.asked_for(row):
                continue
            elif row.making:
                yield row.name, '正在铸造或待领取'
            elif self.names and row.ready is not True:
                yield row.name, '未能读取' if row.ready is None else '材料或铜币不足'

    def unfound(self):
        return [n for n in self.names if not any(matches(r.name, n) for r in self.rows)]
