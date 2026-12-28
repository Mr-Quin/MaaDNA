"""在密函商店里读清单、买密函的每一步。

每来一帧画面回答现在该做哪一步、点哪里，点击由流水线的节点去做。步骤名和
assets/resource/base/pipeline/Inventory/Letters.json 里各节点的参数对应。
"""

import time

from src.inventory import letters as L
from src.inventory.needs import Order, quantity
from src.nav.text_zh import han

SECTIONS = {L.CHARACTERS: 'characters', L.WEAPONS: 'weapons'}
CENTER = (0.5, 0.55)
# 滚动以后连着这么多次还是同样的卡片，才算到底：偶尔有一次滚动没有生效
STILL = 2
# 点了同一个地方这么多次画面都没有变化时停下
TRIES = 8
# 调整数量后过这么久数字还没变，当作那一次没点上，再点一次
RETRY = 1.5
# 最后一次调整数量后至少等这么久才能付款。补点过的要等更久：前一次可能只是画面还没更新
SETTLE, SETTLE_AGAIN = 0.5, 3
# 点了卡片以后至少等这么久，窗口还没出来才再点一次
OPEN_WAIT = 3
# 购买窗口里的数量读不出来时最多等这么久
READ_WAIT = 2
# 一张订单最多调整这么多次数量
CLICKS = 40


class Wrong(Exception):
    """不能再继续，内容是告诉用户的原因。"""


class Pass:
    """把一个页签的列表从头到尾看一遍。

    unfinished 是只看还没升满的，read 是每张都打开看，orders 是要买的。
    """

    def __init__(self, tab, unfinished, read=False, orders=()):
        self.tab, self.unfinished, self.read, self.orders = tab, unfinished, read, list(orders)
        # names 是整个列表从头到现在的名字，opened 是打开过的第几个
        self.top, self.names, self.opened = False, [], set()
        self.before, self.scrolls, self.moved = None, 0, False

    def place(self, cards):
        """这一页的第一张在整个列表里是第几个。翻页前后总有重复的行。"""
        page = [c.name for c in cards]
        for start in range(len(self.names)):
            pairs = list(zip(self.names[start:], page))
            # 一行里可能有一两个名字两次读得完全不同
            if sum(L.alike(a, b) for a, b in pairs) >= len(pairs) * 0.75:
                return start
        return len(self.names)

    def pick(self, cards):
        """下一张要打开的。"""
        start = self.place(cards)
        wanted = (c for n, c in enumerate(cards, start) if n not in self.opened)
        return next((c for c in wanted if self.read or any(L.same(o.name, c.name) for o in self.orders)), None)

    def noted(self, cards):
        start = self.place(cards)
        names = [c.name for c in cards]
        for n, name in enumerate(names[: len(self.names) - start], start):
            self.names[n] = self.names[n] or name
        self.names += names[len(self.names) - start :]
        return start

    def scrolled(self, cards):
        start = self.noted(cards)
        self.moved = self.moved or self.before not in (None, start)
        self.before, self.scrolls = start, self.scrolls + 1 if start == self.before else 1

    def at_end(self, cards):
        if self.scrolls < STILL or self.place(cards) != self.before:
            return False
        # 不满三行时游戏也会补上空格子，所以有两行就一定能滚动
        if not self.moved and len(cards) > L.COLUMNS:
            raise Wrong('密函列表未能滚动')
        return True


class Errand:
    """不给 limits 时只读清单；给了时读完清单，再由 buy() 排上要买的。

    给了 names 时不读清单，按这个顺序直接去找。rehearse 时照样打开购买窗口、调好数量，最后点「取消」。
    """

    def __init__(self, tabs, limits=None, names=(), rehearse=True, now=time.monotonic):
        self.limits, self.planned, self.rehearse, self.now = limits, bool(names), rehearse, now
        if names:
            self.passes = [Pass(tab, True, orders=[Order(SECTIONS[tab], name, limits.stock)]) for name in names for tab in tabs]
        else:
            self.passes = [Pass(tab, True, read=True) for tab in tabs]
        if not limits:
            self.passes += [Pass(tab, False) for tab in tabs]
        self.found = {SECTIONS[tab]: {} for tab in tabs}
        # 每个部分没升满的在列表里的名字
        self.listed = {}
        self.clues, self.spent, self.bought, self.problem = None, 0, [], None
        # 打开着的卡片、它在列表里是第几个、它的购买窗口；正在买的订单、张数，付款前的窗口
        self.card, self.index, self.offer = None, None, None
        self.order, self.count, self.paid_from = None, 0, None
        # 上次调整数量时显示的张数；付款后打开过、但不是这一张的卡片
        self.adjusted, self.clicked, self.others = None, 0, []
        self.settle, self.clicks, self.opened, self.waiting = SETTLE, 0, 0, False
        # 演练过的订单；还没找到的名称
        self.rehearsed, self.unfound = [], list(names)
        # 要买的现在各有几张，没读出来的是 None
        self.held = {}
        # 找到了但是不用买的，和原因
        self.skipped = []
        # 有想买但是线索不够的；有没能弄清要不要买的
        self.short = self.unsure = False
        # 最近一次看到购买窗口的时间
        self.seen = 0
        self.last, self.repeats = None, 0
        # 计划买几张，读完清单才知道
        self.wanted = 0

    def buy(self, orders):
        self.planned, self.wanted = True, sum(o.count for o in orders)
        for tab, section in SECTIONS.items():
            if mine := [o for o in orders if o.section == section]:
                self.passes.append(Pass(tab, True, orders=mine))

    def progress(self):
        if not self.planned:
            return [(sum(map(len, self.found.values())), None, '种')]
        done = sum(count for _, _, count, _ in self.bought) + sum(count for _, _, count in self.rehearsed)
        return [(done, self.wanted, '张')] if self.wanted else []

    def step(self, page, offer):
        """(步骤, 点的位置)。这一帧还不能判断时返回 None，等下一帧。同一帧可以问很多次。"""
        if self.problem:
            return 'stop', CENTER
        if offer:
            self.seen = self.now()
        try:
            return self.at_offer(offer) if offer else self.at_page(page) if page else None
        except Wrong as e:
            self.problem = str(e)
            return 'stop', CENTER

    def take(self, step, spot, page, offer):
        """这一步马上要做，记下来。"""
        todo = self.passes[0] if self.passes else None
        view = (offer.name, offer.count) if offer else (page.tab, page.unfinished, page.no_letters, page.cards) if page else None
        self.repeats = self.repeats + 1 if (step, spot, view) == self.last else 0
        self.last = step, spot, view
        if offer:
            self.waiting = False
        elif self.order and not self.paid_from:
            self.skipped.append((self.order.name, '未购买：购买窗口意外关闭'))
            self.unsure = True
            self.order = None
        if self.repeats >= TRIES:
            self.problem = '多次点击后画面没有变化'
        if step == 'top':
            todo.top = True
        elif step == 'scroll':
            todo.scrolled(page.cards)
        elif step == 'card':
            index = next(n for n, c in enumerate(page.cards) if L.safe_spot(c) == spot)
            self.index = todo.noted(page.cards) + index
            self.card, self.offer, self.adjusted, self.opened = page.cards[index], None, None, self.now()
            self.waiting = True
        elif step == 'count':
            if offer.count == self.adjusted:
                self.settle = SETTLE_AGAIN
            self.adjusted, self.clicked, self.clicks = offer.count, self.now(), self.clicks + 1
        elif step == 'read':
            self.read(offer)
        elif step == 'pay':
            # 同一张订单不会付第二次
            self.paid_from = offer
            self.spent += self.count * L.PRICE
        elif step == 'rehearse':
            self.spent += self.count * L.PRICE
            self.rehearsed.append((self.order.section, self.order.name, self.count))
            self.order = None
        elif step == 'checked':
            self.checked(offer)
        elif step == 'close' and self.paid_from:
            self.others.append(self.card.name)
        elif step == 'next':
            self.next_pass()

    def at_page(self, page):
        if not self.passes:
            return 'finish', CENTER
        # 刚点过一张，窗口可能还没出来
        if self.waiting and self.now() - self.opened < OPEN_WAIT:
            return None
        # 正在调整数量，可能只是这一帧没读到窗口
        if self.order and not self.paid_from and self.now() - self.seen < OPEN_WAIT:
            return None
        todo = self.passes[0]
        if page.tab != todo.tab:
            return 'tab', (L.TABS[todo.tab], L.TAB_Y)
        # 这一项只看手上没有密函的，不是没有角色和武器的
        if page.no_letters:
            return 'filter', L.NO_LETTERS
        if page.unfinished != todo.unfinished:
            return 'filter', L.UNFINISHED
        if self.paid_from:
            card = next((c for c in page.cards if L.same(c.name, self.order.name) and c.name not in self.others), None)
        elif todo.top:
            card = todo.pick(page.cards)
        else:
            return 'top', CENTER
        if card:
            return 'card', L.safe_spot(card)
        # 要买的都看过了，不用再往下翻
        if todo.orders == [] and not todo.read and todo.unfinished and not self.paid_from:
            return 'next', CENTER
        if not todo.at_end(page.cards):
            return 'scroll', CENTER
        if self.paid_from:
            raise Wrong(f'购买「{self.order.name}」后未能重新找到这张密函，无法核对持有数')
        return 'next', CENTER

    def at_offer(self, offer):
        if not self.card or not self.passes:
            return 'close', offer.cancel
        if self.paid_from:
            if han(offer.name) != han(self.paid_from.name):
                return 'close', offer.cancel
            return ('checked', offer.cancel) if self.verified(offer) else None
        if self.offer is None:
            # 窗口刚打开时可能还没显示完
            if None in (offer.held, offer.most) and self.now() - self.opened < READ_WAIT:
                return None
            return 'read', offer.cancel
        if not self.order:
            return 'close', offer.cancel
        if (offer.name, offer.held, offer.most) != (self.offer.name, self.offer.held, self.offer.most) or offer.count is None:
            return None
        waited = self.now() - self.clicked
        if offer.count != self.count:
            # 点了以后数字过一会儿才变，没变之前再点就会多加
            stuck = offer.count == self.adjusted
            if waited < (self.settle if self.settle > SETTLE else RETRY if stuck else 0):
                return None
            if self.clicks >= CLICKS:
                raise Wrong(f'无法将「{self.order.name}」的兑换数量调整为 {self.count}')
            diff = self.count - offer.count
            return 'count', L.STEPS[(1 if diff > 0 else -1) if stuck else toward(diff)]
        if offer.cost != offer.count * L.PRICE or not offer.buy or offer.strange or waited < self.settle:
            return None
        if offer.count > self.allowed(offer):
            return None
        return ('rehearse', offer.cancel) if self.rehearse else ('pay', offer.buy)

    def read(self, offer):
        """记下刚打开的购买窗口。要买的在这里按当时的数字定下张数。"""
        self.offer, self.settle, self.clicks, todo = offer, SETTLE, 0, self.passes[0]
        todo.opened.add(self.index)
        if offer.most is not None:
            self.clues = offer.most * L.PRICE
        if todo.read:
            facts = {'finished': False, 'owned': offer.owned, 'level': offer.level, 'letters': offer.held}
            self.found[SECTIONS[todo.tab]][offer.name] = facts
        elif order := next((o for o in todo.orders if han(o.name) == han(offer.name)), None):
            todo.orders.remove(order)
            self.held[order.name] = offer.held
            self.unfound = [n for n in self.unfound if n != order.name]
            self.passes = [p for p in self.passes if p is todo or [o.name for o in p.orders] != [order.name]]
            self.count = min(order.count, self.allowed(offer))
            self.order = order if self.count else None
            if not self.count:
                self.skipped.append((order.name, self.why_not(offer)))

    def allowed(self, offer):
        # 演练时没有真的花掉，窗口里的上限不会变少
        used = self.spent // L.PRICE if self.rehearse else 0
        return quantity(offer.held, None if offer.most is None else offer.most - used, self.spent, self.limits)

    def why_not(self, offer):
        if None in (offer.held, offer.most):
            self.unsure = True
            return '的数量未读出，已跳过'
        if offer.held >= self.limits.stock:
            return f'已有 {offer.held} 张，不需要购买'
        self.short = True
        return '未购买：线索不足，或已达到使用上限'

    def verified(self, offer):
        before = self.paid_from
        # 数字还没变，等一下
        if None in (offer.held, offer.most) or (offer.held, offer.most) == (before.held, before.most):
            return False
        if (offer.held, offer.most) != (before.held + self.count, before.most - self.count):
            raise Wrong(f'购买「{self.order.name}」后持有数由 {before.held} 变为 {offer.held}，预期增加 {self.count}')
        return True

    def checked(self, offer):
        self.bought.append((self.order.section, self.order.name, self.count, offer.held))
        self.clues, self.offer, self.held[self.order.name] = offer.most * L.PRICE, offer, offer.held
        self.order, self.paid_from, self.others = None, None, []

    def next_pass(self):
        """这一遍看完了。全部密函里比没升满的多出来的，就是已经升满的。"""
        done = self.passes.pop(0)
        self.unfound += [o.name for o in done.orders if o.name not in self.unfound]
        section = SECTIONS[done.tab]
        if done.read:
            self.listed[section] = done.names
        elif not done.unfinished:
            for name in extra(done.names, self.listed[section]):
                self.found[section][name] = {'finished': True, 'owned': True, 'level': None, 'letters': None}


def extra(names, known):
    """names 里比 known 多出来的。先去掉一样的，再去掉只是读得有点不同的，一个只抵一个。"""
    left, known = [], list(known)
    for name in names:
        if name in known:
            known.remove(name)
        elif name:
            left.append(name)
    for name in list(left):
        if like := next((k for k in known if L.alike(name, k)), None):
            known.remove(like)
            left.remove(name)
    return left


def toward(diff):
    """离目标差 diff 张时点哪个按钮。差 6 到 9 张时多加再减，点得更少。"""
    if abs(diff) >= 6:
        return 10 if diff > 0 else -10
    return 1 if diff > 0 else -1
