"""界面上表示可以领取的红点和「!」。"""

import cv2
import numpy as np

# 2560 宽时红点直径约 23 像素
DOT_SIZE = (0.006, 0.013)


def red_dots(scr, region=(0, 0, 1, 1)):
    """region 里小红点的中心（比例坐标），从上到下、从左到右。"""
    h, w = scr.img.shape[:2]
    x0, y0, x1, y1 = int(region[0] * w), int(region[1] * h), int(region[2] * w), int(region[3] * h)
    b, g, r = [c.astype(int) for c in cv2.split(scr.img[y0:y1, x0:x1])]
    mask = ((r > 180) & (g < 90) & (b < 90)).astype(np.uint8)
    n, _, stats, centers = cv2.connectedComponentsWithStats(mask)
    lo, hi = DOT_SIZE[0] * w, DOT_SIZE[1] * w
    dots = []
    for (_, _, bw, bh, area), (cx, cy) in zip(stats[1:], centers[1:]):
        if lo <= bw <= hi and lo <= bh <= hi and area >= 0.6 * bw * bh:
            dots.append(((x0 + cx) / w, (y0 + cy) / h))
    return sorted(dots, key=lambda d: (round(d[1], 2), d[0]))


def nearest_text(scr, x, y, within=0.05):
    near = [i for i in scr.items if abs(i['x'] - x) <= within and abs(i['y'] - y) <= within]
    return min(near, key=lambda i: (i['x'] - x) ** 2 + (i['y'] - y) ** 2)['t'] if near else ''


def badges(scr, region):
    """region 里中间有白色「!」的红点；活动插画里零散的红色不算。"""
    h, w = scr.img.shape[:2]
    found = []
    for x, y in red_dots(scr, region):
        r = max(2, int(0.003 * w))
        cx, cy = int(x * w), int(y * h)
        patch = scr.img[max(0, cy - 2 * r) : cy + 2 * r, max(0, cx - r) : cx + r]
        if patch.size and (cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY) > 200).mean() > 0.05:
            found.append((x, y))
    return found
