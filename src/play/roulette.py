"""轮盘机关：外圈的节点要全部点亮。内圈的触角绕中心转，按一下就翻转它指着的节点。

角度从九点钟方向起，顺时针为正。
"""

import math
from collections import deque
from dataclasses import dataclass

import cv2
import numpy as np

# 轮盘在画面上的中心和半边长，半边长占画面高度
CENTRE = (0.75, 0.5)
HALF = 0.28
# 节点和触角各在哪一圈，占半边长
NODES_RING = (0.87, 0.96)
ARMS_RING = (0.67, 0.75)
# 下面几个尺寸按 1440 高的画面算
SAME_SPOT = 20
CLOSE_GAP = 30
WHITE_AREA = 444
NODE_AREA = 2000
WHITE, ARM_WHITE, BLACK = 200, 160, 55
NODES = range(3, 13)
# 离等分的位置偏出一格的这么多，就是没认对
OFF_BY = 0.2
# 触角离节点这么近时按
AIM = 5


@dataclass(frozen=True)
class Wheel:
    # 每个节点亮没亮
    lit: tuple
    # 各触角领先第一根几格
    arms: tuple

    def angle(self, node):
        return node * 360 / len(self.lit)


def ring(img, bounds):
    H, W = img.shape[:2]
    cx, cy, half = round(W * CENTRE[0]), round(H * CENTRE[1]), round(H * HALF)
    square = img[cy - half : cy + half, cx - half : cx + half, :3]
    mask = np.zeros(square.shape[:2], np.uint8)
    cv2.circle(mask, (half, half), math.ceil(half * bounds[1]), 255, -1)
    cv2.circle(mask, (half, half), math.floor(half * bounds[0]), 0, -1)
    return cv2.bitwise_and(square, square, mask=mask)


def angles(mask, min_area, scale):
    """mask 上每一块的角度，太小的不算，挨得太近的算一块。"""
    _, _, stats, centres = cv2.connectedComponentsWithStats(mask)
    middle, spots = mask.shape[0] / 2, []
    for (x, y), area in zip(centres[1:], stats[1:, cv2.CC_STAT_AREA]):
        if area >= min_area * scale**2 and all(math.hypot(x - a, y - b) >= SAME_SPOT * scale for a, b in spots):
            spots.append((x, y))
    return [math.degrees(math.atan2(middle - y, middle - x)) % 360 for x, y in spots]


def slot(angle, count):
    """在 count 等分里是第几格，不在等分的位置上时是 None。"""
    steps = angle / (360 / count)
    return round(steps) % count if abs(steps - round(steps)) <= OFF_BY else None


def arm_angles(img):
    """触角的角度，领头的排第一；一根或两根，认不出时是空的。"""
    scale = img.shape[0] / 1440
    white = cv2.inRange(ring(img, ARMS_RING), (ARM_WHITE,) * 3, (255,) * 3)
    size = max(1, round(CLOSE_GAP * scale))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (size, size))
    found = angles(cv2.morphologyEx(white, cv2.MORPH_CLOSE, kernel, iterations=2), WHITE_AREA, scale)
    if len(found) == 2 and (found[1] - found[0]) % 360 > 180:
        found.reverse()
    return found if len(found) <= 2 else []


def read(img):
    """认出轮盘现在的样子，和等分对不上时返回 None。"""
    scale, nodes = img.shape[0] / 1440, ring(img, NODES_RING)
    found = angles(cv2.bitwise_not(cv2.inRange(nodes, (0,) * 3, (BLACK,) * 3)), NODE_AREA, scale)
    count = len(found)
    if count not in NODES or {slot(a, count) for a in found} != set(range(count)):
        return None
    gray = cv2.cvtColor(nodes, cv2.COLOR_BGR2GRAY)
    # 白的是还没点亮的
    dark = {slot(a, count) for a in angles(cv2.inRange(gray, WHITE + 1, 255), WHITE_AREA, scale)}
    pointing = arm_angles(img)
    arms = [slot((a - pointing[0]) % 360, count) for a in pointing]
    if None in dark or None in arms or not arms or len(set(arms)) != len(arms):
        return None
    return Wheel(tuple(n not in dark for n in range(count)), tuple(arms))


def solve(wheel):
    """最少在哪几个节点上各按一次，先后不限；无解时返回 None。"""
    count, start = len(wheel.lit), wheel.lit
    paths, queue = {start: []}, deque([start])
    while queue:
        lit = queue.popleft()
        if all(lit):
            return paths[lit]
        for node in range(count):
            flipped = {(node + arm) % count for arm in wheel.arms}
            after = tuple(on != (n in flipped) for n, on in enumerate(lit))
            if after not in paths:
                paths[after] = [*paths[lit], node]
                queue.append(after)
    return None


def aimed(angle, wheel, nodes):
    """领头的触角指到了 nodes 里的哪个节点，都没指到时返回 None。"""
    return next((n for n in nodes if abs((angle - wheel.angle(n) + 180) % 360 - 180) < AIM), None)
