"""在「地图」里找到传送点并传送。每来一帧画面回答现在该做哪一步、点哪里，点击由流水线的节点去做。

区域地图缩到最小以后，点一个传送点，地图会以它为中心，关掉说明以后也不动。points.json 里记着各区域传送点之间的相对位置，用来先猜要找的
是哪一个；猜错了就从近到远一个个点开看名称。

步骤名和 assets/resource/base/pipeline/Play/Teleport.json 里各节点的参数对应。
"""

import json
import re
import time
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

import cv2
import numpy as np

AREAS = json.loads(Path(__file__).with_name('points.json').read_text('utf-8'))
REGIONS = tuple(dict.fromkeys(a['region'] for a in AREAS.values()))

# 位置都按 1280×720 记，返回的时候再换成比例
WIDE, HIGH = 1280, 720
MIDDLE = (640, 360)
CENTER = (0.5, 0.5)
TAB = (0.32, 0.027)
TABS = (0.1, 0, 0.45, 0.05)
HINTS = (0.68, 0.95, 0.94, 0.99)
LABEL = (0.87, 0.85, 1, 0.9)
LIST_TITLE = (0.74, 0.01, 0.8, 0.06)
LIST = (0.77, 0.09, 0.9, 0.93)
PANEL = (0.75, 0.25, 0.97, 0.83)
PANEL_BUTTON = (0.8, 0.82, 0.92, 0.9)
MARKER = (0.75, 0.88, 0.95, 0.98)
# 缩放滑块，缩到最小时在最下面
SLIDER = (268, 450, 41, 46)
KNOB, FAR = 60, 425
# 传送点的蓝色。未解锁的是灰白色的
BLUE = (105, 110, 110), (125, 255, 255)
# 盖在地图上面、点了会有别的反应的地方
COVERED = (
    (0, 0, 1280, 52),
    (0, 668, 1280, 720),
    (0, 590, 245, 720),
    (0, 225, 72, 490),
    (1070, 45, 1280, 105),
    (1220, 310, 1280, 410),
    (1090, 600, 1280, 720),
)

NEAR, SAME = 12, 8
# 传送点的底部离中心多远
FOOT = 9
CALM, OPEN_WAIT = 0.5, 3
TRIES = 6
LOOKS, SWITCHES = 40, 3


@dataclass(frozen=True)
class Page:
    """kind 是 map、world、list、panel、marker、choice 或 other。"""

    kind: str
    area: str = ''
    far: bool = False
    towers: tuple = ()
    # list 和 choice 里的 (文字, 横向位置, 高度)
    rows: tuple = ()
    # 说明上的名称；有「传送」按钮；写着「尚未记录当前地点」
    name: str = ''
    ready: bool = False
    locked: bool = False


def read_page(scr, line=None):
    text = lambda region: ''.join(i['t'] for i in sorted(scr.items_in(region), key=lambda i: i['x']))
    if '选择区域' in text(LIST_TITLE):
        return Page('list', rows=rows(scr, LIST))
    if '确认标记' in text(MARKER) or '已标记' in text(PANEL):
        return Page('marker')
    if not ('世界地图' in text(TABS) and '区域地图' in text(TABS)):
        ready = '传送' in text(PANEL_BUTTON)
        found = rows(scr, PANEL)
        back = 'ESC' in text((0.92, 0.95, 1, 0.99)).upper()
        locked = '尚未记录' in text((0.72, 0.6, 1, 0.9))
        return Page('panel', name=found[0][0] if found else '', ready=ready, locked=locked) if ready or (found and back) else None
    if '缩放' in text(HINTS) or '添加标记' in text(HINTS):
        return Page('map', area=closest(chinese(text(LABEL)), AREAS), far=zoomed_out(scr), towers=towers(scr))
    listed = rows(scr, (0, 0.06, 1, 0.85))
    if sum(any(alike(name, region) for region in REGIONS) for name, *_ in listed) >= 2:
        return Page('world')
    return Page('choice', rows=rows(scr, (0.2, 0.06, 0.9, 0.94))) if listed else None


def chinese(text):
    return re.sub(r'[^一-鿿]', '', text)


def rows(scr, region):
    """region 里从上到下的 (文字, 横向位置, 高度)。只有一个字的多半是把图标读成了字。"""
    found = sorted(scr.items_in(region), key=lambda i: i['y'])
    return tuple((i['t'].strip(), i['x'], i['y']) for i in found if len(chinese(i['t'])) > 1)


def closest(name, names):
    if not name:
        return ''
    score, best = max((SequenceMatcher(None, name, n).ratio(), n) for n in names)
    return best if score >= 0.6 else ''


def alike(a, b):
    a, b = chinese(a), chinese(b)
    return a == b or len(a) == len(b) > 2 and SequenceMatcher(None, a, b).ratio() > 0.7


def is_point(text, name, others):
    """text 是不是传送点 name。

    有些传送点只差一两个字，比如「冰湖城外围广场」和「冰湖城外围城门」，所以读错了字时还要比 others 里的都像。
    """
    text = chinese(text)
    score = lambda n: SequenceMatcher(None, text, n).ratio()
    return text == name or alike(text, name) and all(score(name) > score(other) for other in others if other != name)


def zoomed_out(scr):
    h, w = scr.gray.shape
    y0, y1, x0, x1 = SLIDER
    column = scr.gray[y0 * h // HIGH : y1 * h // HIGH, x0 * w // WIDE : x1 * w // WIDE].mean(1)
    smooth = np.convolve(column, np.ones(7) / 7, 'valid')
    return bool(smooth.min() < KNOB) and y0 + (int(smooth.argmin()) + 3) * HIGH / h > FAR


def towers(scr):
    """传送点的位置。站在传送点上时会被自己的箭头挡住。"""
    img = scr.img if scr.img.shape[:2] == (HIGH, WIDE) else cv2.resize(scr.img, (WIDE, HIGH), interpolation=cv2.INTER_AREA)
    blue = cv2.inRange(cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2HSV), *BLUE)
    _, _, stats, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(blue, cv2.MORPH_CLOSE, np.ones((9, 3), np.uint8)))
    return tuple((int(x + w / 2), int(y + h / 2)) for x, y, w, h, area in stats[1:] if area > 35 and 14 < h < 32 and 4 < w < 18)


def open_at(spot):
    x, y = spot
    return 0 <= x < WIDE and 0 <= y < HIGH and not any(x0 <= x < x1 and y0 <= y < y1 for x0, y0, x1, y1 in COVERED)


def apart(a, b):
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def offset(seen, spots, hint=None):
    """看得到的传送点 seen 加上多少，和记着的 spots 对得上的最多。对得上的不到两个时返回 None。

    hint 是估计的结果，差不多一样好的时候取离它最近的。
    """
    fits = lambda d: [(k, s) for s in seen for k in spots if apart((s[0] + d[0], s[1] + d[1]), k) <= SAME]
    ways = [(k[0] - s[0], k[1] - s[1]) for s in seen for k in spots]
    best = max(ways, key=lambda d: (len(fits(d)), -apart(d, hint) if hint else 0), default=None)
    if hint and best and len(fits(hint)) >= len(fits(best)):
        best = hint
    if not best or len(fits(best)) < 2:
        return None
    pairs = fits(best)
    return tuple(round(sum(k[n] - s[n] for k, s in pairs) / len(pairs)) for n in (0, 1))


def guess(seen, known, name):
    """按记着的相对位置推算 name 在哪里。"""
    way = name in known and offset(seen, list(known.values()))
    return (known[name][0] - way[0], known[name][1] - way[1]) if way else None


class Trip:
    def __init__(self, area, name, now=time.monotonic):
        self.area, self.name, self.now, self.problem = area, name, now, None
        # 地图从打开到现在移动了多少。place 都是加上它以后的位置
        self.moved, self.places, self.looked, self.names, self.located = (0, 0), [], [], {}, None
        # aim 是推算出来的位置，pick 是正要点的，aimed 是刚点的
        self.aim, self.tried_guess, self.pick, self.aimed = None, False, None, None
        # covered 是被别的图标挡住、要点下半部分再试一次的，low 是刚这样点过的
        self.covered, self.low, self.answered = None, None, []
        self.arranged, self.switches = False, 0
        self.at, self.last, self.repeats = 0, None, 0

    def step(self, page):
        """(步骤, 点的位置)。这一帧还不能判断时返回 None。"""
        if self.problem:
            return 'stop', CENTER
        if not page or self.now() - self.at < CALM:
            return None
        return getattr(self, f'at_{page.kind}')(page)

    def click(self, step, spot):
        """点了没有反应时过一会儿再点。"""
        if self.last and self.last[0] == step and self.now() - self.at < OPEN_WAIT:
            return None
        return step, spot

    def stop(self, why):
        self.problem = why
        return 'stop', CENTER

    def at_world(self, page):
        return self.click('tab', TAB)

    def at_marker(self, page):
        return self.click('back', CENTER)

    def at_list(self, page):
        if self.arranged:
            return self.click('back', CENTER)
        region = AREAS[self.area]['region']
        at = next((n for n, r in enumerate(page.rows) if alike(r[0], region)), None)
        if at is None:
            # 展开着的地区太长时，后面的会被挤到屏幕外，先把它收起来
            regions = [any(alike(r[0], name) for name in REGIONS) for r in page.rows]
            if long := next((r for r, here, after in zip(page.rows, regions, regions[1:]) if here and not after), None):
                return self.click('region', long[1:])
            return self.stop(f'区域列表中没有「{region}」') if self.now() - self.at > OPEN_WAIT else None
        inside = page.rows[at + 1 :]
        end = next((n for n, r in enumerate(inside) if any(alike(r[0], other) for other in REGIONS if other != region)), len(inside))
        spot = next(((x, y) for text, x, y in inside[:end] if alike(text, self.area)), None)
        if spot:
            return self.click('area', spot)
        return self.click('region', page.rows[at][1:])

    def at_map(self, page):
        if page.area != self.area:
            if not page.area and self.now() - self.at < OPEN_WAIT:
                return None
            if self.switches >= SWITCHES:
                return self.stop(f'未能切换到「{self.area}」的地图')
            self.arranged = False
            return self.click('list', ((LABEL[0] + LABEL[2]) / 2, (LABEL[1] + LABEL[3]) / 2))
        if not page.far:
            return self.click('zoom', CENTER)
        # 刚点过一个，说明还没出来
        if self.aimed and self.now() - self.at < OPEN_WAIT:
            return None
        return self.look(page)

    def look(self, page):
        if len(self.looked) >= LOOKS:
            return self.missing()
        if page is not self.located:
            self.locate(page)
        shown = lambda p: (p[0] - self.moved[0], p[1] - self.moved[1])
        left = [p for p in self.places if all(apart(p, q) > NEAR for q in self.looked)]
        # 站在要找的传送点上时，只看得到自己的箭头
        if self.aim and all(apart(self.aim, p) > NEAR for p in self.looked + left):
            left.append(self.aim)
        # 地图从角色所在的地方打开。传送点太少推算不出来时，看看是不是就站在上面
        if not left and not self.switches and all(apart(MIDDLE, p) > NEAR for p in self.looked):
            left.append(MIDDLE)
        middle = MIDDLE[0] + self.moved[0], MIDDLE[1] + self.moved[1]
        away, left = [p for p in left if not open_at(shown(p))], [p for p in left if open_at(shown(p))]
        # 剩下的都在屏幕外时，点一个离它更近的看过的，把地图移过去
        if away and not left:
            goal = min(away, key=lambda p: apart(p, middle))
            left = [
                p for p in self.answered if open_at(shown(p)) and self.looked.count(p) < 3 and apart(p, goal) < apart(middle, goal) - NEAR
            ]
            middle = goal
        # 点了没有打开的再点一次
        again = self.aimed if self.aimed and self.looked.count(self.aimed) < 2 else self.covered
        if not left and not again:
            return self.missing() if self.now() - self.at > 1 else None
        near = self.aim or middle
        self.pick = again or min(left, key=lambda p: apart(p, near))
        x, y = shown(self.pick)
        if again and again == self.covered:
            y += FOOT
        return 'look', (x / WIDE, y / HIGH)

    def locate(self, page):
        """地图移到边上就不再动，打开的是别的图标时也不动，所以用看得到的传送点核对一下。"""
        self.located = page
        self.moved = offset(page.towers, self.places, self.moved) or self.moved
        found = [(x + self.moved[0], y + self.moved[1]) for x, y in page.towers]
        self.places += [f for f in found if all(apart(f, p) > NEAR for p in self.places)]
        if not self.tried_guess:
            self.aim, self.tried_guess = guess(found, AREAS[self.area]['points'], self.name), True

    def missing(self):
        seen = f'已查看：{"、".join(self.names)}' if self.names else '没有找到已解锁的传送点'
        if dead := len({p for p in self.looked if p not in self.answered and p != MIDDLE}):
            seen += f'。另有 {dead} 个传送点点击后没有反应'
        return self.stop(f'在「{self.area}」未找到传送点「{self.name}」，可能尚未解锁。{seen}')

    def wanted(self, text):
        return is_point(text, self.name, AREAS[self.area]['points'])

    def at_choice(self, page):
        """几个图标叠在一起时，先选一个。"""
        found = next(((x, y) for text, x, y in page.rows if self.wanted(text)), None)
        if found:
            return self.click('choose', found)
        return self.click('back', CENTER)

    def at_panel(self, page):
        if not page.name:
            return None
        if not self.wanted(page.name):
            return self.click('back', CENTER)
        if page.locked:
            return self.stop(f'传送点「{self.name}」尚未解锁')
        if not page.ready:
            return None if self.now() - self.at < OPEN_WAIT else self.stop(f'「{self.name}」的说明中没有「传送」')
        return 'go', ((PANEL_BUTTON[0] + PANEL_BUTTON[2]) / 2, (PANEL_BUTTON[1] + PANEL_BUTTON[3]) / 2)

    def take(self, step, page):
        """这一步马上要做，记下来。"""
        view = page and (page.kind, page.area, page.far, page.name, self.pick if step == 'look' else None)
        self.repeats = self.repeats + 1 if self.last == (step, view) else 0
        if self.repeats >= TRIES:
            self.problem = '多次点击后画面没有变化'
        if self.aimed and step != 'look' and page and page.kind in ('panel', 'choice', 'marker'):
            self.opened(page)
        if step == 'area':
            self.switches += 1
            self.arranged, self.moved, self.places, self.looked, self.tried_guess = True, (0, 0), [], [], False
        elif step == 'zoom':
            self.moved, self.places, self.looked, self.tried_guess = (0, 0), [], [], False
        elif step == 'look':
            self.low, self.covered = self.covered, None
            self.aimed = self.pick
            self.looked.append(self.aimed)
        self.last, self.at = (step, view), self.now()

    def opened(self, page):
        """点开了一个。直接打开传送点的说明时，地图一般会以它为中心。"""
        again, self.low = self.low == self.aimed, None
        self.answered.append(self.aimed)
        if page.ready or page.locked:
            self.moved = self.aimed[0] - MIDDLE[0], self.aimed[1] - MIDDLE[1]
        if page.ready or page.locked or page.kind == 'choice':
            # 重叠的图标里还有「灵鸟回声·扼守（蒹葭浦）」这样的，不是传送点
            names = [page.name] if page.name else [text for text, *_ in page.rows if not re.search('[·（(]', text)]
            self.names.update(dict.fromkeys(names, self.aimed))
        elif not again:
            self.covered = self.aimed
        if self.aim and apart(self.aimed, self.aim) <= NEAR and not self.covered:
            self.aim = None
        self.aimed = None
