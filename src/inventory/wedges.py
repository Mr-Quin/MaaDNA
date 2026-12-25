"""读「魔之匣」里的「魔之楔图鉴」：左边是格子列表，右边是选中的那个的说明。

列表里已收集的在前，没收集的是暗的，排在后面，所以第几个就能看出收集过没有。
右边的获取途径不能点：有的会直接打开购买窗口。
"""

import re
from dataclasses import dataclass

import cv2
import numpy as np

from src.inventory.grid import Grid, read_lines
from src.nav.text_zh import han

# 名称 -> (中心的 x, 没选中时的亮度)
TABS = {
    '角色': (0.204, 23.4),
    '近战武器': (0.351, 32.3),
    '远程武器': (0.499, 32.9),
    '近战同律武器': (0.646, 40.8),
    '远程同律武器': (0.795, 41.6),
}
TAB_Y = 0.204
BOOK, BOOK_AT = '魔之楔图鉴', (0.448, 0.133)
GRID = Grid(
    left=0.1318, step=0.0583, columns=10, pitch=0.1349, first=0.359, last=0.6605, names=(0.25, 0.672), clear=(0.325, 0.672), jump=1.53
)
LABELS = (0.1, 0.25, 0.685, 0.672)
# 点图标，不点名称：鼠标会挡住字
ICON_UP = 0.065
TOTAL = (0.55, 0.76, 0.69, 0.8)
DETAIL = (0.695, 0.25, 0.89, 0.752)
TITLE = (0.703, 0.255, 0.86, 0.288)
# 说明里一行字的左右两边
ROW = (0.703, 0.87)
# 同一行字的高度最多差这么多
SAME_ROW = 0.01
# 一个获取途径分成两行时的行距
WRAP = 0.0236
CAP = (0.84, 0.35, 0.89, 0.385)

# 持有数那一行。下面的「密函」途径里也有「持有数」，不能认错
HELD_ROW = (0.695, 0.292, 0.89, 0.324)
HELD, KIND, WAYS = '持有数', '适用类型', '获取途径'
COUNT = re.compile(r'持有数\D{0,2}(\d+)')
SUITS = re.compile(r'适用类型\W*(\w.*)')
CRAFT = re.compile(r'铸造.*?(\d+)')
LETTERS = re.compile(r'^密函.*?有数\D{0,2}(\d+)')
LEVEL = re.compile(r'\s*[Ll][Vv]\.?\s*(\d+)')
# 属性里会有的字以外的都是图案
MARKS = re.compile(r'^[^\w【（]+')
# 常被读错的字
MISREAD = {'素乱': '紊乱', '亲乱': '紊乱', '只灼': '炽灼', '湿槃': '涅槃'}
COLORS = (('金', 26), ('绿', 77), ('蓝', 103), ('紫', 152))


@dataclass(frozen=True)
class Detail:
    """说明里的内容，没读出来的是 None。craft 和 letters 是可铸造的数量和密函的持有数，没有这种途径时也是 None。"""

    name: str
    color: str | None
    kind: str | None
    stat: str | None
    cap: int | None
    held: int | None
    craft: int | None
    letters: int | None
    sources: tuple
    # 说明那块画面，用来看换了没有
    look: np.ndarray

    @property
    def whole(self):
        return None not in (self.color, self.kind, self.stat, self.held)

    def differs(self, other):
        """说明换过了。只差一个字的两种，这块画面也会差出几十个点。"""
        return other is None or np.count_nonzero(cv2.absdiff(self.look, other.look) > 60) > 25


@dataclass(frozen=True)
class Page:
    tab: str | None
    # (已收集, 一共)
    total: tuple | None
    lines: list
    detail: Detail | None


def read_page(scr, line=None):
    """不在图鉴这一页时返回 None。line(区域, …) 把一小块或者从左到右接起来的几小块放大再读一次，整屏读时漏掉的数字用它补。"""
    if not scr.first(BOOK, (0.36, 0.1, 0.54, 0.16)) or not scr.items_in((0.1, 0.185, 0.89, 0.225), lambda i: '同律' in i['t']):
        return None
    labels = scr.items_in(LABELS, lambda i: han(i['t']))
    return Page(selected(scr), total(scr), read_lines(labels, GRID), read_detail(scr, line))


def selected(scr):
    lit = {tab: scr.brightness(x - 0.055, 0.19, x + 0.055, 0.222) / dark for tab, (x, dark) in TABS.items()}
    best = max(lit, key=lit.get)
    return best if lit[best] > 1.5 and sum(v > 1.5 for v in lit.values()) == 1 else None


def total(scr):
    text = ''.join(i['t'] for i in sorted(scr.items_in(TOTAL), key=lambda i: i['x']))
    found = re.search(r'(\d+)/(\d+)$', text)
    got = found and (int(found[1]), int(found[2]))
    return got if got and got[0] <= got[1] else None


def read_detail(scr, line=None):
    items = scr.items_in(DETAIL)
    at = {word: next((i['y'] for i in items if word in i['t']), None) for word in (KIND, WAYS)}
    title = [i['t'] for i in scr.items_in(TITLE)]
    if at[KIND] is None or not title:
        return None
    again = lambda y: line((ROW[0], y - 0.016, ROW[1], y + 0.016)) if line else ''
    twice = lambda pattern, text, y: pattern.search(text) or pattern.search(again(y))
    held = twice(COUNT, joined(scr.items_in(HELD_ROW)), sum(HELD_ROW[1::2]) / 2)
    kind = twice(SUITS, joined(i for i in items if abs(i['y'] - at[KIND]) < SAME_ROW), at[KIND])
    cap = scr.match(r'\+(\d+)/\1$', CAP)
    stats = [i for i in items if 0.385 < i['y'] < at[KIND] - SAME_ROW]
    stats = [joined(row) for row in split_rows(stats, SAME_ROW)]
    craft, letters, sources = None, None, []
    for text, y in ways(items, at[WAYS]):
        if line and re.search(r'^密函.*数\W*$', text) and y + WRAP < DETAIL[3] - 0.01:
            # 数字单独换到下一行时会漏掉或者读成句号，接在上一行末尾的「有数：」后面才认得出
            text += line((0.81, y - 0.014, 0.85, y + 0.014), (ROW[0], y + WRAP - 0.014, ROW[0] + 0.03, y + WRAP + 0.014))
        elif text.startswith(('铸造', '密函')) and not re.search(r'\d', text):
            text += again(y)
        if text.startswith('铸造') and (craft := number(CRAFT, text)) is not None:
            continue
        if text.startswith('密函') and (letters := number(LETTERS, text)) is not None:
            continue
        # 有这种途径但没读出数字的，留下途径的名称
        sources.append(text[:2] if text.startswith(('铸造', '密函')) else LEVEL.sub(r' Lv.\1', text))
    x0, y0, x1, y1 = DETAIL
    return Detail(
        name=right(''.join(title)),
        color=color(scr),
        kind=kind[1].replace(',', '，') if kind else None,
        stat=next((MARKS.sub('', t) for t in stats if re.search(r'\d', t) or t.startswith('效果')), None),
        cap=int(cap[1][1]) if cap else None,
        held=int(held[1]) if held else None,
        craft=craft,
        letters=letters,
        sources=tuple(sources),
        look=scr._crop(x0, y0, x1, y1),
    )


def ways(items, top):
    """每个获取途径的文字和最后一行的高度。长的分成两行，两行挨得比两个途径近。"""
    if top is None:
        return []
    items = [i for i in items if i['y'] > top + 0.02 and i['x'] < 0.865 and (han(i['t']) or re.search(r'\d', i['t']))]
    texts = [(''.join(joined(line) for line in split_rows(row, SAME_ROW)), row[-1]['y']) for row in split_rows(items, 0.035)]
    return [(text, y) for text, y in texts if len(han(text)) > 1]


def split_rows(items, gap):
    """从上到下分成几行，和上一个差不到 gap 的算同一行。"""
    rows = []
    for item in sorted(items, key=lambda i: i['y']):
        if rows and item['y'] - rows[-1][-1]['y'] < gap:
            rows[-1].append(item)
        else:
            rows.append([item])
    return rows


def joined(row):
    """同一行字有时会读成左右几段。"""
    return ''.join(i['t'] for i in sorted(row, key=lambda i: i['x']))


def right(name):
    for wrong, word in MISREAD.items():
        name = name.replace(wrong, word)
    return name


def number(pattern, text):
    found = pattern.search(text)
    return int(found[1]) if found else None


def color(scr, title=TITLE):
    h, w = scr.img.shape[:2]
    x0, y0, x1, y1 = title
    hsv = cv2.cvtColor(scr.img[round(y0 * h) : round(y1 * h), round(x0 * w) : round(x1 * w), :3], cv2.COLOR_BGR2HSV).reshape(-1, 3)
    text = hsv[hsv[:, 2] > 150]
    if len(text) < 60:
        return None
    hue, saturation, _ = np.median(text, axis=0)
    if saturation < 12:
        return '白'
    name, center = min(COLORS, key=lambda c: abs(c[1] - hue))
    return name if abs(center - hue) < 12 else None
