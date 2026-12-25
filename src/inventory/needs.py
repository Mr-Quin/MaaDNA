"""决定买哪些密函、各买多少。只看数据，不碰画面。"""

from dataclasses import dataclass

from src.inventory.letters import PRICE, same


@dataclass(frozen=True)
class Limits:
    """每种密函补到 stock 张，这次最多花 spend 个线索，至少留下 reserve 个。"""

    stock: int
    spend: int
    reserve: int = 0


@dataclass(frozen=True)
class Order:
    section: str
    name: str
    count: int


def quantity(held, most, spent, limits):
    """在购买窗口里按当时的数字算该买几张。most 是线索够买的张数。有一个数没读出来就不买。"""
    if held is None or most is None:
        return 0
    affordable = (most * PRICE - limits.reserve) // PRICE
    return max(0, min(limits.stock - held, (limits.spend - spent) // PRICE, affordable))


def plan(sections, limits, clues, new_only=(), missing=None):
    """按清单 {部分: {名称: 信息}} 排出订单，只买还没升满的。没有的优先，其次是等级高的：离升满最近。

    new_only 里的部分只买没有的。missing 是没有的武器还差几样只有密函能给的东西：0 的不用买，少的先买，没写的排在后面。
    """
    wanted = [(section, name, facts) for section, items in sections.items() for name, facts in items.items() if not facts['finished']]
    wanted = [w for w in wanted if w[0] not in new_only or w[2]['owned'] is False]
    missing = missing or {}
    left = lambda w: missing.get(w[1], 99) if w[0] == 'weapons' and w[2]['owned'] is False else None
    wanted = [w for w in wanted if left(w) != 0]
    wanted.sort(key=lambda w: (w[2]['owned'] is not False, -(w[2]['level'] or 0), left(w) or 0))
    orders, spent = [], 0
    for section, name, facts in wanted:
        count = quantity(facts['letters'], None if clues is None else (clues - spent) // PRICE, spent, limits)
        if count:
            orders.append(Order(section, name, count))
            spent += count * PRICE
    return orders


def rank(name, wanted, items):
    """先用哪种密函，小的先用：先按 wanted 里的顺序，再按清单 items，没满级的在前，满级的在后。

    只读过没满级的时候，清单里没有的多半已经满级；没读出名称的也算不在清单里，都排在中间。
    """
    place = next((n for n, w in enumerate(wanted) if same(name, w)), len(wanted))
    known = [facts['finished'] for other, facts in items.items() if same(name, other)]
    return place, 1 if not known else 2 if any(known) else 0
