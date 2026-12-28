"""读「铸造」页：每一行铸造什么、要哪些材料、各有多少。

一行里从左到右是图标、名称、设计稿数量和已拥有的数量、最多四种材料（持有数/需要数）、铜币和时间、按钮。
"""

import re
from dataclasses import dataclass

import numpy as np

from src.nav import text_zh as T

WEAPONS, MATERIALS = '武器', '材料'
TABS = {WEAPONS: 0.184, MATERIALS: 0.268}
TAB_Y = 0.027
TAB_NAME = (0.1, 0.055, 0.45, 0.095)
TITLE = (0.04, 0, 0.12, 0.05)

START, PATH, HURRY = '开始铸造', '铸造路径', '加速铸造'
# 铸造完成后按钮上的字
CLAIM = '领取'
BUTTONS = (0.48, 0.225, 0.61, 0.775)
OWNED = re.compile(r'[拥押]有\D{0,2}(\d+)')
NEEDS = re.compile(r'([\d.]+)([kKmM万]?)/(\d+)')
UNITS = {'': 1, 'k': 1000, 'm': 1_000_000, '万': 10_000}
ENDLESS = -1

# 行的高度按按钮和「已拥有」所在的那条线算，其他内容离它的距离是固定的
SEEN = (0.262, 0.757)
PITCH = 0.102
# 列表在最上面时第一行的高度，在最下面时最后一行的高度
FIRST, LAST = 0.283, 0.732
NAME = (0.115, -0.046, 0.29, -0.015)
# 名称下面是两个小框：锤子图标和设计稿数量、「已拥有」。框的宽度跟着数字变
BOXES, BOX_UP, BOX_DOWN = (0.1345, 0.24), -0.015, 0.017
COINS = (0.505, -0.05, 0.55, -0.022)
SLOTS, SLOT = (0.3145, 0.3585, 0.4022, 0.446), (0.019, -0.002, 0.023)
ICON_UP = 0.013

# 列表下面的空白处，点它会关掉材料说明
BLANK = (0.3, 0.9)
# 点「开始铸造」用的横坐标。确认窗口弹出来以后，这里在「取消」和「确定」中间，多点一次也不会确认
OPEN_X = 0.5

ASK_TITLE, ASK_TEXT, ASK_BUTTONS = (0.24, 0.37, 0.4, 0.425), (0.26, 0.44, 0.74, 0.51), (0.3, 0.55, 0.7, 0.61)
ASKED = re.compile(r'要铸造(.+?)[x×X*]\s*(\d+)\D{0,3}$')
# 能一次做几个的材料，确认窗口大一些，可以调数量，右边的按钮是「开始铸造」
BATCH_TITLE, BATCH_NAME, BATCH_COUNT = (0.24, 0.255, 0.4, 0.305), (0.3, 0.345, 0.5, 0.376), (0.42, 0.42, 0.58, 0.465)
BATCH_BUTTONS = (0.3, 0.67, 0.7, 0.72)
BATCH_NAMED, BATCH_RUNS = re.compile(r'(.+?)[x×X*](\d+)'), re.compile(r'铸造数量\D{0,2}(\d+)/(\d+)')
MORE, LESS = (0.677, 0.489), (0.323, 0.489)
# 数量是 1 和最多时滑块的横坐标
SLIDER, SLIDER_Y = (0.3484, 0.6516), 0.489
# 正在铸造的行上剩余时间后面的「(0/2)」：做好几次，一共几次
DUE = re.compile(r'[(（](\d+)/(\d+)[)）]')


@dataclass(frozen=True)
class Cost:
    """一种材料。读不出来的数是 None。rough 是只显示到千位的，比如 161.9k。"""

    have: int | None
    need: int | None
    rough: bool = False

    @property
    def short(self):
        return None if None in (self.have, self.need) else self.have < self.need


@dataclass(frozen=True)
class Row:
    """plans 是设计稿的数量，ENDLESS 是不限次数。ready 是游戏自己给出的能不能铸造。"""

    name: str
    y: float
    batch: int
    plans: int | None
    owned: int | None
    costs: tuple
    coins: int | None
    ready: bool | None
    # 正在铸造或者等着领取，这时不显示材料
    making: bool = False
    # 正在铸造几次，没有读到时是 None
    due: int | None = None
    # 已经铸造完成，等着领取
    claim: bool = False

    @property
    def sound(self):
        read = None not in (self.plans, self.owned, self.ready) and all(c.short is not None for c in self.costs)
        return bool(self.name and self.costs) and read and not self.contradicts

    @property
    def contradicts(self):
        """按钮说能铸造，读到的数却不够。铜币不够时按钮也会变，所以只查这一个方向。"""
        return self.ready is True and (self.plans == 0 or any(c.short for c in self.costs))


@dataclass(frozen=True)
class Tip:
    """材料说明。"""

    name: str
    held: int | None
    sources: tuple


@dataclass(frozen=True)
class Ask:
    """「确定要铸造某某×1吗？」的窗口。没有读到的按钮是 None。

    batch 是能调数量的那种窗口，times 是现在选的次数，most 是最多能选几次，count 是一共做出几个。
    """

    name: str
    count: int | None
    ok: tuple | None
    cancel: tuple | None
    batch: bool = False
    times: int | None = None
    most: int | None = None


@dataclass(frozen=True)
class Page:
    tab: str | None
    rows: tuple
    tip: Tip | None
    ask: Ask | None = None


def read_page(scr, line=None):
    """当前是「铸造」列表时返回 Page。line(范围) 把一小块画面放大再读。"""
    if ask := read_ask(scr):
        return Page(None, (), None, ask)
    if not scr.find('铸造', TITLE) or scr.find(PATH, (0.04, 0.16, 0.16, 0.21)):
        return None
    tab = read_tab(scr, line)
    tip = read_tip(scr, line)
    return Page(tab, () if tip else tuple(read_row(scr, y, line) for y in lines(scr)), tip)


def read_tab(scr, line):
    """分类名称的字很小，后面是会动的场景，灯光正好在字后面时整屏读不出来。"""
    if found := next((t for t in TABS if scr.first(t, TAB_NAME, exact=True)), None):
        return found
    return next((t for t, x in TABS.items() if line and line((x - 0.025, 0.062, x + 0.025, 0.09)) == t), None)


def read_ask(scr):
    plain = lambda region: text(scr, region).replace(' ', '')
    spot = lambda word, region: (at['x'], at['y']) if (at := scr.first(word, region, exact=True)) else None
    if scr.find('铸造确认', BATCH_TITLE):
        said, times = BATCH_NAMED.fullmatch(plain(BATCH_NAME)), BATCH_RUNS.search(plain(BATCH_COUNT))
        return Ask(
            *((tidy(said[1]), int(said[2])) if said else ('', None)),
            ok=spot(START, BATCH_BUTTONS),
            cancel=spot('取消', BATCH_BUTTONS),
            batch=True,
            times=int(times[1]) if times else None,
            most=int(times[2]) if times else None,
        )
    if not scr.find('铸造确认', ASK_TITLE):
        return None
    said = ASKED.search(plain(ASK_TEXT))
    return Ask(*((tidy(said[1]), int(said[2])) if said else ('', None)), spot('确定', ASK_BUTTONS), spot('取消', ASK_BUTTONS))


def slider(times, most):
    """把数量调到 times 时点滑块上的哪里。"""
    left, right = SLIDER
    return left + (right - left) * (times - 1) / max(most - 1, 1), SLIDER_Y


def lines(scr):
    """看得全的每一行的高度。"""
    marks = [i['y'] for i in scr.items_in((0.12, SEEN[0], 0.24, SEEN[1]), lambda i: re.search('[拥押]有', i['t']))]
    marks += [i['y'] for i in scr.items_in((BUTTONS[0], SEEN[0], BUTTONS[2], SEEN[1]), lambda i: '铸造' in i['t'])]
    found = []
    for y in sorted(marks):
        if not found or y - found[-1][-1] > 0.03:
            found.append([])
        found[-1].append(y)
    return [sum(group) / len(group) for group in found]


def around(region, y):
    x0, up, x1, down = region
    return x0, y + up, x1, y + down


def slot(n, y):
    wide, up, down = SLOT
    return SLOTS[n] - wide, y + up, SLOTS[n] + wide, y + down


def icon(row, n):
    """第 n 种材料图标的位置。"""
    return SLOTS[n], row.y - ICON_UP


def on_button(x, y):
    """在每一行右边的按钮上。那里是「开始铸造」。"""
    return x > BUTTONS[0] - 0.02 and BUTTONS[1] - 0.02 < y < BUTTONS[3] + 0.06


def text(scr, region):
    return ''.join(i['t'] for i in sorted(scr.items_in(region), key=lambda i: i['x']))


def read_row(scr, y, line=None):
    plain = lambda region: text(scr, region)
    fine = line or plain
    read = lambda parse, region: agreed(parse, plain, fine, region)
    title = plain(around(NAME, y)) or fine(around(NAME, y))
    batch = re.search(r'[x×X]\s*(\d+)\D?$', title)
    name = title[: batch.start()] if batch else title
    plans, held = boxes(scr, y) or (None, None)
    button = plain((BUTTONS[0], y - 0.02, BUTTONS[2], y + 0.02))
    making = HURRY in button or CLAIM in button
    # 正在铸造的行在材料的位置显示剩余时间
    slots = [] if making else [slot(n, y) for n in range(len(SLOTS)) if filled(scr, n, y)]
    return Row(
        name=tidy(name),
        y=y,
        batch=int(batch.group(1)) if batch else 1,
        plans=None if not plans else 0 if red(scr, plans) else ENDLESS if endless(scr, plans) else read(whole, plans),
        owned=read(owned_in, held) if held else None,
        costs=tuple(read(cost_in, s) or Cost(None, None) for s in slots),
        coins=read(whole, around(COINS, y)),
        ready=True if START in button else False if PATH in button else None,
        making=making,
        due=due_in(plain((0.3, y - 0.035, 0.46, y + 0.02))) if making else None,
        claim=CLAIM in button,
    )


def agreed(parse, plain, fine, region):
    """数字小，单独一次可能读错，要有两次读到一样的才算。"""
    x0, y0, x1, y1 = region
    dx, dy = (x1 - x0) / 10, (y1 - y0) / 20
    narrow, low = (x0 + dx, y0, x1 - dx, y1), (x0, y0 + dy, x1, y1 - dy)
    seen = []
    for once, where in ((plain, region), (fine, region), (fine, narrow), (fine, low)):
        value = parse(once(where))
        if value is not None and value in seen:
            return value
        seen.append(value)
    return None


def boxes(scr, y):
    """两个小框里文字的范围。框之间的缝比框的底色暗。"""
    H, W = scr.gray.shape
    left, right = (round(x * W) for x in BOXES)
    dark = np.median(scr.gray[round((y + 0.003) * H) : round((y + 0.014) * H), left:right], axis=0) < 17
    edges = [n for n in range(1, len(dark) - 1) if dark[n] and dark[n + 1] and not dark[n - 1]]
    if len(edges) < 2:
        return None
    start = edges[0] + int(np.argmin(dark[edges[0] :]))
    between = lambda a, b: ((left + a) / W, y + BOX_UP, (left + b) / W, y + BOX_DOWN)
    return between(0, edges[0]), between(start, edges[1])


def red(scr, region):
    """不够的数是红色的。"""
    x0, y0, x1, y1 = region
    H, W = scr.gray.shape
    part = scr.img[round(y0 * H) : round(y1 * H), round(x0 * W) : round(x1 * W)].astype(int)
    return int((part[..., 2] - part[..., 1] > 70).sum()) > 8


def endless(scr, region):
    """「∞」会被读成 30。它比数字矮，而且宽。"""
    x0, y0, x1, y1 = region
    H, W = scr.gray.shape
    light = scr.gray[round(y0 * H) : round(y1 * H), round(x0 * W) : round(x1 * W)] > 120
    rows, columns = np.flatnonzero(light.any(axis=1)), np.flatnonzero(light.any(axis=0))
    return bool(rows.size) and np.ptp(rows) / H < 0.0125 and np.ptp(columns) / W > 0.0125


def filled(scr, n, y):
    """有材料的格子下面有一条写着数量的黑底，字是白色或红色的。空格子是暗的。"""
    x0, y0, x1, y1 = slot(n, y)
    return scr.lit(x0, y0, x1, y1, 110) > 0.02


def tidy(name):
    """名称里的「·」常被读成别的标点。"""
    return re.sub(r'\s*[・•‧．.,，:：]\s*', '·', name.strip()).strip('·+ —-')


def cost_in(read):
    m = NEEDS.fullmatch(read.replace(' ', ''))
    if not m or not int(m.group(3)):
        return None
    unit = m.group(2).lower()
    try:
        have = float(m.group(1)) * UNITS[unit]
    except ValueError:
        return None
    return Cost(round(have), int(m.group(3)), bool(unit))


def owned_in(read):
    m = OWNED.search(read)
    return int(m.group(1)) if m else None


def due_in(read):
    m = DUE.search(read.replace(' ', ''))
    return int(m[2]) if m else None


def held_in(read):
    m = re.search(r'\d+', read.partition(T.HELD)[2].replace(',', ''))
    return int(m.group()) if m else None


def whole(read):
    # 铜币后面的时钟图标会读成「①」
    digits = re.sub(r'[,.，\s①-⑳]', '', read)
    return int(digits) if digits.isdecimal() else None


def read_tip(scr, line=None):
    """材料说明盖在列表上，位置跟着点的图标走，所以从「持有数」找起。"""
    held = scr.first(T.HELD, (0.33, 0.1, 0.8, 0.9))
    # 说明的正文里也会有「通过特殊途径获取」
    ways = held and scr.items_in((0.33, held['y'], 0.8, 0.95), lambda i: re.fullmatch('.{0,2}途径', i['t'].strip()))
    if not ways:
        return None
    ways = min(ways, key=lambda i: i['y'])
    left = held['x'] - 0.05
    title, number = (left, held['y'] - 0.075, left + 0.2, held['y'] - 0.03), (left, held['y'] - 0.018, left + 0.12, held['y'] + 0.018)
    name, count = tidy(text(scr, title)), held_in(held['t'])
    if line:
        # 单独一个数字容易漏掉
        name, count = name or tidy(line(title)), held_in(line(number)) if count is None else count
    below = scr.items_in((left, ways['y'] + 0.02, left + 0.15, 0.91), lambda i: re.search('[一-鿿]', i['t']))
    return Tip(
        name=name,
        held=count,
        # 后面跟着会变的数量：「密函：薄暮契约 持有数：0」「铸造（可铸造：7）」
        sources=tuple(re.split(rf'\s*{T.HELD}|\s*[（(]可铸造', i['t'])[0].strip() for i in below),
    )
