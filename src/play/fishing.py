"""溜鱼：右侧竖条上，让白色的进度条跟住鱼。按住空格时进度条上升，松开时下降。"""

import time
from dataclasses import dataclass

import cv2

TRACK = (0.873, 0.302, 0.890, 0.674)
BRIGHT = 200
# 轮廓面积，720p 画面上的像素
BAR_AREA = 533
# 进度条两头的花纹最多 21，鱼最少 28
FISH_AREA = (24, 178)
# 进度条消失这么久算溜鱼结束
GONE = 2.5
LONGEST = 60


@dataclass
class Bar:
    top: int
    bottom: int
    middle: float
    # 进度条占整个竖条的比例，条越长，两头要留得越多
    share: float
    # 鱼的位置，和进度条连成一片时为 None
    fish: float | None


def middle(contour):
    m = cv2.moments(contour)
    return m['m01'] / m['m00']


def find_bar(img):
    """没有进度条时返回 None。"""
    H, W = img.shape[:2]
    x0, y0, x1, y1 = TRACK
    track = cv2.cvtColor(img[round(y0 * H) : round(y1 * H), round(x0 * W) : round(x1 * W)], cv2.COLOR_BGR2GRAY)
    _, bright = cv2.threshold(track, BRIGHT, 255, cv2.THRESH_BINARY)
    # 鱼在进度条里面时是一个洞，所以里外的轮廓都要
    contours, _ = cv2.findContours(bright, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    shapes = sorted(((cv2.contourArea(c), c) for c in contours), key=lambda s: s[0], reverse=True)
    if not shapes or shapes[0][0] <= BAR_AREA:
        return None
    area, bar = shapes[0]
    fish = next((middle(c) for a, c in shapes[1:] if FISH_AREA[0] < a < FISH_AREA[1]), None)
    _, top, _, height = cv2.boundingRect(bar)
    return Bar(top, top + height, middle(bar), area / track.size, fish)


def reel_in(dev, longest=LONGEST, clock=time.monotonic):
    """溜鱼直到进度条消失，返回 True；太久没结束返回 False。"""
    held, last = False, None
    seen = began = clock()

    def hold(want):
        nonlocal held
        if want and not held:
            # 先记下再按，按键中途出错时最后也会松开
            held = True
            dev.key_down('space')
        elif held and not want:
            dev.key_up('space')
            held = False

    try:
        while clock() - began < longest:
            bar, now = find_bar(dev.frame()), clock()
            if bar is None:
                hold(False)
                if now - seen >= GONE:
                    return True
                last = None
                continue
            seen = now
            if bar.fish is None:
                # 刚连成一片时按鱼最后在哪一边处理，之后保持不动
                if last is not None:
                    hold(last < 0)
                last = None
                continue
            last = bar.fish - bar.middle
            margin = (bar.bottom - bar.top) * bar.share
            if bar.fish < bar.top + margin:
                hold(True)
            elif bar.fish > bar.bottom - margin:
                hold(False)
        return False
    finally:
        if held:
            dev.key_up('space')
