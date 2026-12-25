"""读「陈列室」的角色、近战武器和远程武器：有哪些、是否拥有、等级是多少。

已拥有的在前，没拥有的排在后面。名称上方的菱形里是溯源或熔炼的等级，满级时是金色的。
"""

import re
from dataclasses import dataclass

import cv2
import numpy as np

from src.inventory.grid import Grid, Line, read_lines

CHARACTERS = '角色'
# 种类 -> 陈列室首页上入口的位置
KINDS = {CHARACTERS: (0.490, 0.675), '近战武器': (0.27, 0.742), '远程武器': (0.224, 0.368)}
TOP_LEVEL = {CHARACTERS: 6}
WEAPON_TOP = 5
HALL_WORDS = ('物件', '敌人', '读物')
GRID = Grid(left=0.1, step=0.0985, columns=9, pitch=0.3045, first=0.3895, last=0.8035, names=(0.18, 0.815), clear=(0.25, 0.815), jump=0.984)
TITLE = (0.05, 0, 0.13, 0.05)
TOTAL = (0.05, 0.89, 0.2, 0.95)
# 名称占的地方：左右各一半、上、下
NAME = (0.045, 0.02, 0.02)
BADGE_UP = 0.0445
BADGE = (11, 13)
# 图案上的「New」标记有各种读法
NEW = re.compile(r'^[A-Za-z+\-/ ]{1,4}$')


@dataclass(frozen=True)
class Page:
    # 在陈列室首页时 kind 是 None
    kind: str | None
    total: tuple | None
    lines: list
    # 和 lines 一一对应，每行各格的等级，读不出来的是 None
    levels: list


def read_page(scr, line=None, known=()):
    """不在陈列室时返回 None。

    名称的字小，偶尔会读错。line(区域) 把一小块放大再读一次，两次不同时以 known 里有的为准。
    """
    if all(scr.first(word) for word in HALL_WORDS):
        return Page(None, None, [], [])
    title = ''.join(i['t'] for i in scr.items_in(TITLE))
    kind = next((k for k in KINDS if title.startswith(k)), None)
    counted = scr.match(r'^(\d+)/(\d+)$', TOTAL)
    if not kind or not counted:
        return None
    total = int(counted[1][1]), int(counted[1][2])
    lines = read_lines([i for i in scr.items if not NEW.match(i['t'].strip())], GRID)
    if line:
        lines = [finer(row, line, known) if GRID.clear[0] <= row.y <= GRID.clear[1] else row for row in lines]
    top = TOP_LEVEL.get(kind, WEAPON_TOP)
    levels = [tuple(level(scr, GRID.at(n), line.y - BADGE_UP, top) for n in range(GRID.columns)) for line in lines]
    return Page(kind, total if total[0] <= total[1] else None, lines, levels)


def finer(row, line, known):
    half, up, down = NAME
    names = list(row.names)
    for n, name in enumerate(names):
        if name and name not in known:
            again = line((GRID.at(n) - half, row.y - up, GRID.at(n) + half, row.y + down))
            names[n] = again if again in known else name
    return Line(row.y, tuple(names))


def level(scr, x, y, top):
    h, w = scr.img.shape[:2]
    across, up = round(BADGE[0] * w / 1280), round(BADGE[1] * h / 720)
    cx, cy = round(x * w), round(y * h)
    if cy < up:
        return None
    crop = scr.img[cy - up : cy + up, cx - across : cx + across, :3]
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    if np.median(gray[up // 2 : -(up // 2), across // 2 : -(across // 2)]) > 140:
        return top
    return numeral(gray)


def numeral(gray):
    """深色底上的罗马数字，按每一行有几笔来认。0 和 II 都是两笔，0 的两笔中间宽、两头窄。"""
    scale = 4
    big = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    # V 右边的一笔很细，亮度只有左边的一半
    dark, bright = np.median(big), np.percentile(big, 98)
    parts, marks, stats, _ = cv2.connectedComponentsWithStats((big > dark + (bright - dark) * 0.3).astype(np.uint8))
    h, w = big.shape
    kept = np.zeros(big.shape, bool)
    for n in range(1, parts):
        left, top, wide, tall, _ = stats[n]
        # 碰到边的是菱形外面的图案
        if left > 0 and top > 0 and left + wide < w and top + tall < h and tall > h * 0.25:
            kept |= marks == n
    rows = np.flatnonzero(kept.any(1))
    if not len(rows) or not 0.3 < len(rows) / h < 0.75:
        return None
    at = lambda part: strokes(kept[rows[0] + round((len(rows) - 1) * part)])
    upper, middle, lower = at(0.2), at(0.5), at(0.85)
    count = len(upper), len(lower)
    if count == (1, 1) and lower[0] - upper[0] > scale:
        return 5
    if count == (2, 2):
        return 0 if middle[-1] - middle[0] > (upper[-1] - upper[0]) * 1.15 else 2
    return {(1, 1): 1, (3, 3): 3, (3, 2): 4, (2, 1): 5}.get(count)


def strokes(row):
    """每一笔的中心。"""
    edges = np.flatnonzero(np.diff(np.r_[0, row.astype(int), 0]))
    return [(a + b) / 2 for a, b in zip(edges[::2], edges[1::2])]
