"""在「铸造」的武器分类里从头到尾看一遍，把材料已齐的武器逐把开始铸造，再为其余的武器铸造缺少的共用材料。

游戏会在按钮上写明能不能铸造。每开始一把，共用的材料就少一份，所以后面的行都按新的画面判断。
「材料」分类要看两遍：第一遍读持有数，由 src/inventory/tree.py 算出要铸造什么，第二遍开始铸造。
材料要一段时间才能做好，用它们的武器等下次运行时再铸造。
步骤名和 assets/resource/base/pipeline/Inventory/ForgeMake.json 里各节点的参数对应。
"""

import time

from src.inventory import forge as F
from src.inventory.catalog import letter_among, material, recipe, weapon
from src.inventory.errand import CLICKS, RETRY, SETTLE, SETTLE_AGAIN, Wrong
from src.inventory.survey import CALM, CENTER, Survey
from src.inventory.tree import Plan, Shelf, costs_of

OPEN_WAIT, OPENS = 2.5, 3
# 按钮是「开始铸造」但有数字没读到的行，多读这么久
READ_WAIT = 2
RESULT_WAIT = 10
# 数量差得多时点滑块，最多点这么多次，剩下的用加减按钮
FAR, SLIDES = 5, 2


def matches(a, b):
    """两次读到的是不是同一个名称，可以读错一个字。「告谕圣言」和「告谕圣音」这样只差一个字的两把武器不算。"""
    return bool(a and b) and letter_among(a, [b]) not in (None, -1)


class Dial:
    """材料的确认窗口里选的铸造次数。"""

    def __init__(self, now):
        self.now, self.at = now, now()
        # 上次调整之前显示的次数，调整了几次，其中几次点的是滑块
        self.before, self.clicks, self.slides, self.settle = None, 0, 0, SETTLE

    def step(self, shown, want, most):
        """要点的位置。返回 None 时先等一等，返回 True 时已经调好。"""
        waited, diff = self.now() - self.at, want - shown
        if not diff:
            return waited >= self.settle or None
        # 点了以后数字过一会儿才变，没变之前再点就会多加
        if waited < (self.settle if self.settle > SETTLE else RETRY if shown == self.before else SETTLE):
            return None
        if self.clicks >= CLICKS:
            raise Wrong(f'无法将铸造数量调整为 {want}')
        if abs(diff) > FAR and self.slides < SLIDES:
            return F.slider(want, most)
        return F.MORE if diff > 0 else F.LESS

    def turned(self, shown, spot):
        if shown == self.before:
            self.settle = SETTLE_AGAIN
        self.before, self.at, self.clicks = shown, self.now(), self.clicks + 1
        self.slides += spot not in (F.MORE, F.LESS)


class Smith(Survey):
    """names 里没有名称时只铸造还没有的武器。rehearse 时打开确认窗口核对后点「取消」。

    materials 为真时铸造缺少的共用材料。
    """

    def __init__(self, names=(), most=5, rehearse=True, known=lambda *_: None, now=time.monotonic, materials=False):
        super().__init__((F.WEAPONS, F.MATERIALS) if materials else (F.WEAPONS,), known, now)
        self.names, self.most, self.rehearse = list(names), most, rehearse
        # 正在开始铸造的那一行、它在清单里的条目，是不是已经点了「确定」
        self.order, self.entry, self.paid = None, None, False
        self.acted, self.tries = 0, 0
        self.made = []
        # 要铸造的材料和次数 {名称: 次数}，还没有算出来时是 None；已经开始的 {名称: 次数}
        self.starts, self.batches = None, {}
        self.dial, self.times = None, 0
        # 等材料做好就能铸造的武器；缺少的东西没法靠铸造补齐的武器 [(名称, {材料: 个数})]；是不是铜币不足
        self.waiting, self.lacking, self.poor = [], [], False
        # 一共要铸造的材料，包括要等前面的做好才能开始的；做好了还没有领取、数量也没读到的
        self.orders, self.unclaimed = {}, []
        # 确认窗口里的内容和预想的不一样，从什么时候开始的
        self.doubted = None
        # 「材料」第一遍读到的配方，写进清单的样子
        self.material_recipes = []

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
        if self.finished:
            return 'finish', CENTER
        found = super().step(page)
        if found and found[0] in ('scroll', 'next') and (row := self.wanted_row(page.rows)):
            return ('open', (F.OPEN_X, row.y)) if self.now() - self.since >= CALM else None
        if found and found[0] in ('scroll', 'next') and any(self.unclear(r) for r in page.rows) and self.now() - self.since < READ_WAIT:
            return None
        return found

    def progress(self):
        """要铸造几个材料算出来以后才有总数。武器能铸造几把，看完列表才知道，所以没有。"""
        pieces = lambda batches: sum(times * recipe(name).batch for name, times in batches.items())
        return [(pieces(self.batches), pieces(self.starts), '个')] if self.starts else []

    @property
    def full(self):
        return len(self.made) >= self.most

    @property
    def room(self):
        """最多为几把武器准备共用材料。"""
        return self.most

    @property
    def finished(self):
        if self.starts is not None:
            return self.starts.keys() <= self.batches.keys()
        return self.full and F.MATERIALS not in self.tabs

    @property
    def on_materials(self):
        return self.tabs[:1] == [F.MATERIALS]

    def unnamed(self, rows):
        return None

    def wanted_row(self, rows):
        if self.on_materials:
            left = {*(self.starts or ())} - {*self.batches}
            return next((r for r in rows if r.ready and material(r.name) in left), None)
        if self.full:
            return None
        return next((r for r in rows if r.ready and r.sound and self.asked_for(r) and not self.done(r)), None)

    def done(self, row):
        return any(matches(row.name, r.name) for r in self.made)

    def unclear(self, row):
        """能铸造，但是有数字没读到，不能确定该不该铸造。"""
        if self.on_materials:
            return False
        asked = self.asked_for(row) or not self.names and row.owned is None
        return bool(row.ready and not row.sound and asked and not self.done(row))

    def asked_for(self, row):
        return any(matches(row.name, n) for n in self.names) if self.names else row.owned == 0

    def at_ask(self, ask):
        waited = self.now() - self.acted
        if not self.order:
            done = self.made or self.batches
            # 刚点了「取消」，窗口还没关掉
            if self.rehearse and done and waited < RESULT_WAIT:
                return None
            raise Wrong('铸造确认窗口没有关闭' if done else '没有点击「开始铸造」却出现了确认窗口')
        if self.paid:
            if waited > RESULT_WAIT:
                raise Wrong(f'确定铸造「{self.order.name}」后，确认窗口没有关闭，可能是铜币不足')
            return None
        # 一共做出几个应当是次数的整倍数，对不上就是有一个读错了
        unread = ask.batch and (None in (ask.times, ask.most) or ask.count != ask.times * self.batch_of(ask))
        if None in (ask.ok, ask.cancel, ask.count) or not ask.name or unread:
            if self.now() - max(self.acted, self.dial.at) > RESULT_WAIT:
                raise Wrong('无法读取铸造确认窗口的内容')
            return None
        agrees = self.agrees(ask)
        # 可能只是这一帧读错了
        if not self.settled(not agrees or ask.batch and ask.most < self.starts[material(self.order.name)]):
            return None
        if not agrees:
            return 'cancel', ask.cancel
        if ask.batch:
            spot = self.dial.step(ask.times, self.wanted_times(ask), ask.most)
            if spot is not True:
                return spot and ('adjust', spot)
        return ('cancel', ask.cancel) if self.rehearse else ('start' if ask.batch else 'pay', ask.ok)

    def settled(self, doubt):
        if not doubt:
            self.doubted = None
            return True
        self.doubted = self.now() if self.doubted is None else self.doubted
        return self.now() - self.doubted >= READ_WAIT

    def batch_of(self, ask):
        known = recipe(material(ask.name))
        return known.batch if known else self.order.batch

    def agrees(self, ask):
        if self.on_materials:
            return ask.batch and material(ask.name) == material(self.order.name)
        return not ask.batch and matches(ask.name, self.order.name) and ask.count == self.order.batch

    def wanted_times(self, ask):
        return min(self.starts[material(self.order.name)], ask.most)

    def is_order(self, row):
        if self.on_materials:
            return material(row.name) == material(self.order.name) is not None
        return matches(row.name, self.order.name)

    def at_order(self, rows):
        row = next((r for r in rows if r.name == self.order.name), None) or next(
            (r for r in rows if self.is_order(r) and abs(r.y - self.order.y) < 0.03), None
        )
        waited = self.now() - self.acted
        if self.paid:
            if row and row.making:
                return 'made', CENTER
            if waited > RESULT_WAIT:
                raise Wrong(f'确定铸造「{self.order.name}」后，这一行没有显示为正在铸造')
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
            self.acted, self.dial, self.doubted = self.now(), Dial(self.now), None
        elif step == 'adjust':
            self.dial.turned(page.ask.times, spot)
        elif step in ('pay', 'start'):
            self.paid, self.acted, self.times = True, self.now(), page.ask.times
        elif step == 'cancel':
            if self.agrees(page.ask):
                self.record(page.ask.times)
            else:
                self.problem = f'要铸造的是「{self.order.name}」，确认窗口显示的是「{page.ask.name}」×{page.ask.count}，已取消'
            self.order, self.acted = None, self.now()
        elif step == 'made':
            # 正在铸造的那一行不再显示材料，换掉旧的才能和下一页接上
            self.entry.row = next(r for r in page.rows if r.making and self.is_order(r))
            self.record(self.times)
            self.order, self.paid = None, False
        elif step == 'next' and self.tabs == [F.MATERIALS] and not (self.targets() or self.rehearse and self.made):
            self.tabs = []
        elif step == 'next' and not self.tabs and self.starts is None and self.found.get(F.MATERIALS):
            self.arrange()

    def record(self, times):
        if self.on_materials:
            self.batches[material(self.order.name)] = times
        else:
            self.made.append(self.order)

    def targets(self):
        """还没有铸造的武器 [(图鉴里的名称, 那一行)]，设计稿和材料的数量都读到了。"""
        rows = [r for r in self.weapon_rows if self.asked_for(r) and not r.making and r.plans and not self.done(r)]
        return [(weapon(r.name), r) for r in rows if costs_of(r, weapon(r.name)) and all(c.short is not None for c in r.costs)]

    def arrange(self):
        """「材料」看完第一遍，算出要铸造什么，再从头看第二遍。"""
        weapons = [(weapon(r.name), r) for r in self.weapon_rows if weapon(r.name)]
        shelf = Shelf.read([e.row for e in self.found[F.MATERIALS]], weapons)
        plan, self.poor, self.starts = Plan(shelf), shelf.poor, {}
        rows = [e.row for e in self.found[F.MATERIALS]]
        self.unclaimed = [material(r.name) for r in rows if r.claim and material(r.name) in shelf.vague]
        if self.poor:
            return
        if self.rehearse:
            # 没有真的铸造，材料还在
            for real, row in weapons:
                if self.done(row):
                    plan.add(recipe(real))
        planned = 0
        for real, row in self.targets():
            if planned >= self.room:
                break
            before = dict(plan.orders)
            if lacks := plan.add(recipe(real)):
                self.lacking.append((real, lacks))
                continue
            planned += 1
            if not row.ready or plan.orders != before:
                self.waiting.append(real)
        self.orders, self.starts, self.material_recipes = plan.orders, plan.now(), self.result(F.MATERIALS)
        if self.starts:
            self.tabs, self.found[F.MATERIALS] = [F.MATERIALS], []
            self.fresh()

    def recipe(self, tab, entry):
        told = super().recipe(tab, entry)
        real = (material if tab == F.MATERIALS else weapon)(told['name'])
        # 开始铸造以后按图鉴里的名称找这一行
        told['name'] = real if real and tab == F.MATERIALS else told['name']
        for cost, (name, *_) in zip(told['costs'], costs_of(entry.row, real) or ()):
            cost.setdefault('name', name)
        return told

    @property
    def weapon_rows(self):
        return [e.row for e in self.found[F.WEAPONS]]

    def skipped(self):
        """看到了但没有铸造的：[(名称, 原因)]。"""
        for row in self.weapon_rows:
            if self.unclear(row):
                yield row.name, '有数字未能读取'
            elif self.done(row) or not self.asked_for(row):
                continue
            elif row.making:
                yield row.name, '正在铸造或待领取'
            elif weapon(row.name) in {*self.waiting, *(name for name, _ in self.lacking)}:
                continue
            elif self.names and row.ready is not True:
                yield row.name, '未能读取' if row.ready is None else '材料或铜币不足'

    def unfound(self):
        return [n for n in self.names if not any(matches(r.name, n) for r in self.weapon_rows)]
