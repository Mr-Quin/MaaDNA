"""读「商店 → 委托密函」：列表里有哪些密函，购买窗口里写着什么。

列表上的名字小，罗马数字和「一」常常读错，只用来认位置；名称以购买窗口的标题为准。
"""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from src.nav import text_zh as T

CHARACTERS, WEAPONS, WEDGES = T.LETTER_COLUMNS
PRICE = 10
# 购买窗口里出现这些字时，要付的不是委托密函线索
OTHER_CURRENCY = re.compile('月石|晶胚|充值|[￥¥]')

COLUMNS, FIRST, GAP = 8, 0.116, 0.1089
# 名字在这个范围里，卡片才点得到
LIST = (0.235, 0.80)
TABS = {CHARACTERS: 0.139, WEAPONS: 0.243, WEDGES: 0.347}
TAB_Y = 0.19
# 右下角的「只显示未达到最终根源的角色」「只显示未达到五级熔炼的武器」。打钩时框里有亮色的钩
UNFINISHED = (0.806, 0.856)
NO_LETTERS = (0.910, 0.856)
BOX = (0.005, 0.009)

TITLE = (0.3, 0.29, 0.75, 0.335)
FACTS = (0.33, 0.337, 0.72, 0.377)
# FACTS 里只有持有数的一段，截两次。连名称一起放大时，两个底框之间的缝会被读成 1
HELD = ((0.33, 0.337, 0.4, 0.377), (0.335, 0.34, 0.4, 0.374))
COST = (0.45, 0.635, 0.55, 0.685)
COUNT = (0.38, 0.525, 0.62, 0.565)
DIALOG = (0.25, 0.28, 0.75, 0.77)
# 购买窗口里数量按钮和「购买」所在的高度，两边多留了一点
DANGER = ((0.56, 0.645), (0.68, 0.775))
BUTTONS = (0.3, 0.69, 0.7, 0.76)
STEPS = {10: (0.723, 0.602), 1: (0.673, 0.602), -1: (0.326, 0.602), -10: (0.277, 0.602)}

ROMAN = {'0': 0, 'I': 1, 'II': 2, 'III': 3, 'IV': 4, 'V': 5, 'VI': 6, 'VII': 7}
LOOKALIKE = str.maketrans(
    {'Ⅰ': 'I', 'Ⅱ': 'II', 'Ⅲ': 'III', 'Ⅳ': 'IV', 'Ⅴ': 'V', 'Ⅵ': 'VI', 'Ⅶ': 'VII', 'l': 'I', '1': 'I', '|': 'I', 'O': '0', 'o': '0'}
)


@dataclass(frozen=True)
class Card:
    name: str
    x: float
    y: float


@dataclass(frozen=True)
class Page:
    tab: str
    unfinished: bool | None
    no_letters: bool
    cards: tuple


@dataclass(frozen=True)
class Offer:
    """购买窗口。读不出来的数是 None，不能当成 0。"""

    name: str
    owned: bool | None
    held: int | None
    level: int | None
    count: int | None
    most: int | None
    cost: int | None
    buy: tuple | None
    cancel: tuple
    strange: bool = False


def spot(item):
    return item['x'], item['y']


def ticked(scr, at):
    return scr.lit(at[0] - BOX[0], at[1] - BOX[1], at[0] + BOX[0], at[1] + BOX[1], 150) > 0.03


def read_page(scr):
    """当前在密函列表时返回 Page。"""
    if not scr.find(T.SHOP, (0, 0, 0.16, 0.055)) or not scr.find(WEDGES, (0.3, 0.17, 0.4, 0.21)):
        return None
    if scr.find(T.AMOUNT):
        return None
    tab = max(TABS, key=lambda t: scr.lit(TABS[t] - 0.028, 0.175, TABS[t] + 0.028, 0.21))
    return Page(tab, None if tab == WEDGES else ticked(scr, UNFINISHED), ticked(scr, NO_LETTERS), tuple(cards(scr)))


def cards(scr):
    """看得全的卡片，从上到下、从左到右。同一张卡的名字可能被读成几段，或者分两行。"""
    inside = scr.items_in((0.06, LIST[0], 0.94, LIST[1] + 0.03), lambda i: not i['t'].isdigit())
    rows = []
    for y in sorted(i['y'] for i in inside if T.LETTER in i['t'] and i['y'] <= LIST[1]):
        if not rows or y - rows[-1] > 0.05:
            rows.append(y)
    found = []
    for y in rows:
        names = {}
        for column in range(COLUMNS):
            parts = [i for i in inside if abs(i['x'] - FIRST - GAP * column) < GAP / 2 and -0.012 <= i['y'] - y <= 0.03]
            if any(T.LETTER in i['t'] for i in parts):
                parts.sort(key=lambda i: (i['y'] - y > 0.012, i['x']))
                names[column] = titled(''.join(i['t'] for i in parts))
        # 中间没读出名字的也要占一个位置，不然后面的都会错开
        last = max(names) if y == rows[-1] else COLUMNS - 1
        found += [Card(names.get(n, ''), FIRST + GAP * n, y) for n in range(last + 1)]
    return found


def safe_spot(card):
    """点开这张卡片的位置。画面慢时可能多点一次，这时窗口已经开了，所以不能点在窗口的按钮会出现的高度。"""
    # 两段按钮之间只空出 0.035，每次往上挪的距离要比它小
    heights = (card.y - 0.03 * n for n in range(5))
    return card.x, next(y for y in heights if not any(a <= y <= b for a, b in DANGER))


def titled(text):
    """「密函：煜明」里的名称。"""
    return re.sub(rf'{T.LETTER}\s*[:：]?\s*', '', text, count=1)


def same(a, b):
    """列表和购买窗口里的名字是不是同一个。列表里的字小，会丢字或者认错一个。"""
    a, b = T.han(a), T.han(b)
    return a == b or SequenceMatcher(None, a, b).ratio() >= 0.8


def alike(a, b):
    """同一个名字两次可能读得不同，比如「春玦戟」和「春块戟」。要和位置、顺序一起用。"""
    return SequenceMatcher(None, T.han(a), T.han(b)).ratio() >= 0.5


def read_offer(scr, line=None, icon=None):
    """打开了购买窗口时返回 Offer。line(范围) 把一小块画面放大再读，几次读到的张数对不上就不算数。

    icon() 按图标认等级，没有认出来时返回 None。
    """
    title = scr.first(T.LETTER, TITLE)
    buttons = {word: scr.first(word, BUTTONS, exact=True) for word in (T.BUY, T.CANCEL)}
    if not scr.first(T.AMOUNT) or not title or not buttons[T.CANCEL]:
        return None
    # 窗口淡入时字是暗的，这时读到的不全
    if scr.lit(*TITLE, 170) < 0.003:
        return None
    name = titled(''.join(i['t'] for i in sorted(scr.items_in(TITLE), key=lambda i: i['x'])))
    facts, amount = (''.join(i['t'] for i in sorted(scr.items_in(r), key=lambda i: i['x'])) for r in (FACTS, COUNT))
    held, level, chosen = held_in(facts), level_in(facts), amount_in(amount)
    read = [facts]
    if line:
        facts = line(FACTS)
        read.append(facts)
        held = agreed(held, *(held_in(line(region)) for region in HELD))
        chosen = chosen if chosen == amount_in(line(COUNT)) else None
        # 罗马数字只会漏读一竖，不会多读
        level = max((n for n in (level, level_in(facts)) if n is not None), default=None)
    owned = owned_in(*read)
    if icon:
        shown = icon()
        # 文字识别常把 II 读成 I。III、IV 和 VII 没有图标，只能用读到的
        level = level if level in (3, 4, 7) else shown
        owned = None if owned is False and shown is not None else owned
    cost = [i['t'] for i in scr.items_in(COST) if i['t'].isdecimal()]
    count, most = chosen or (None, None)
    return Offer(
        name=name,
        owned=owned,
        held=held,
        level=level,
        count=count,
        most=most,
        cost=int(cost[0]) if len(cost) == 1 else None,
        buy=spot(buttons[T.BUY]) if buttons[T.BUY] else None,
        cancel=spot(buttons[T.CANCEL]),
        strange=any(OTHER_CURRENCY.search(i['t']) for i in scr.items_in(DIALOG)),
    )


def amount_in(text):
    # 鼠标指针正好停在这一行，会被读成一个字母
    m = re.search(rf'{T.AMOUNT}\D*(\d+)\s*/\s*(\d+)', text)
    count, most = (int(n) for n in m.groups()) if m else (0, 0)
    # 线索不够买一张时上限是 0
    return (count, most) if m and count <= max(most, 1) and (count or not most) else None


def agreed(*reads):
    """至少两次读到，而且都一样。不放大时常常漏读，只漏一次不要紧。"""
    seen = [n for n in reads if n is not None]
    return seen[0] if len(seen) > 1 and len(set(seen)) == 1 else None


def held_in(text):
    m = re.search(rf'{T.HELD}\s*[:：]?\s*(\d+)', text)
    return int(m.group(1)) if m else None


def badge(text):
    """拥有的角色和武器，持有数后面会显示名称和等级。这里的名称可能更长：「耶尔」显示为「耶尔与奥利弗」。"""
    return text.partition(T.HELD)[2]


def owned_in(*texts):
    if any(T.han(badge(t)) for t in texts):
        return True
    return False if all(held_in(t) is not None for t in texts) else None


def level_in(text):
    """名称后面圆圈里的溯源或熔炼等级。"""
    after = badge(text)
    if not T.han(after):
        return None
    tail = after[max(i for i, c in enumerate(after) if '一' <= c <= '鿿') + 1 :]
    return ROMAN.get(re.sub(r'[^0IV]', '', tail.translate(LOOKALIKE)))
