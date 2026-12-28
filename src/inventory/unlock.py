"""「整备」左边的角色一列：给有「!」的角色解锁追忆（获得角色）和溯源的第一到第六根源。

头像上的「!」表示思绪片段够解锁追忆或下一个根源。第七根源还要几种共用的材料，留给用户自己决定。
步骤名和 assets/resource/base/pipeline/Inventory/Unlock.json 里各节点的参数对应。
"""

import re
import time
from dataclasses import dataclass
from difflib import SequenceMatcher

import cv2
import numpy as np

from src.inventory import roster
from src.inventory.errand import TRIES, Wrong
from src.inventory.match import near

CENTER = (0.5, 0.5)
TITLE = (0.04, 0, 0.1, 0.05)
NAME = (0.115, 0.125, 0.25, 0.17)
STATS, SOURCE = '属性', '溯源'
TABS = {STATS: 0.209, SOURCE: 0.356}
TAB_X = 0.2
# 选中的那一栏是白底
TAB_LIT = 170
LEVEL = (0.2557, 0.358)
BUTTON = (0.86, 0.81, 0.97, 0.87)
PIECES = (0.74, 0.815, 0.83, 0.865)

# 头像一列。「!」在头像的右上角
STRIP = (0.053, 0.125, 0.0605, 0.765)
TO_FACE = 0.028
FACES = (0.033, 0.13, 0.051, 0.79)
FACE_X = 0.0422
# 选中的头像外面白边的半径，避开下面的等级和右上角的「!」
RING = 26
RING_ANGLES = np.deg2rad([a for a in range(0, 360, 6) if not 20 < a < 160 and not 285 < a < 345])
TAB_MARK = (0.261, 0.27)

# 获得角色后的立绘：左边是名称，右下角是「Esc 返回」
PORTRAIT_NAME = (0.12, 0.38, 0.32, 0.44)
PORTRAIT_BACK = (0.93, 0.95, 1, 0.99)

PANEL_TITLE = (0.8, 0.1, 0.94, 0.145)
PANEL_BUTTON = (0.76, 0.925, 0.98, 0.98)
PANEL_COSTS = (0.745, 0.815, 0.99, 0.855)
COUNT = re.compile(r'(\d+)/(\d+)')
NUMERALS = '一二三四五六七'
TOP = 6
# 每个根源的位置。打开说明以后画面整体左移
NODES = ((0.63, 0.29), (0.722, 0.38), (0.857, 0.435), (0.857, 0.613), (0.723, 0.665), (0.627, 0.755))
SHIFT = -0.26

SAME = 6
# 缩小以后的头像一列里，最下面一个头像占的行数
LAST_FACE = 12
OPEN_WAIT, OPENS = 2.5, 3
# 选中角色以后右边的内容晚一点才出来
MARK_WAIT = 1
CALM = 0.4
# 获得角色有一段演出
RESULT_WAIT = 25


@dataclass(frozen=True)
class Panel:
    """一个根源的说明。button 是下面的按钮上的字，costs 是 [(持有, 需要)]。"""

    number: int
    button: str
    costs: tuple


@dataclass(frozen=True)
class Page:
    name: str = ''
    tab: str | None = None
    # 追忆的 (持有, 需要)，没有这个按钮时是 None
    recall: tuple | None = None
    # 右下角是「出战」，说明已拥有
    owned: bool = False
    level: int | None = None
    growing: bool = False
    # 有「!」的头像和选中的头像的高度
    marked: tuple = ()
    picked: float | None = None
    faces: np.ndarray | None = None
    panel: Panel | None = None
    # 获得角色后的立绘上的名称
    portrait: str = ''


def read_page(scr, line=None):
    """当前是「整备」的角色页，或者打开了一个根源的说明时返回 Page。"""
    if panel := read_panel(scr, line):
        return Page(panel=panel)
    if not scr.find('整备', TITLE) and (portrait := read_portrait(scr)):
        return Page(portrait=portrait)
    if not scr.find('整备', TITLE) or not all(scr.find(tab, (0.115, y - 0.02, 0.18, y + 0.02)) for tab, y in TABS.items()):
        return None
    button = ''.join(i['t'] for i in scr.items_in(BUTTON))
    return Page(
        name=read_name(scr),
        tab=next((tab for tab, y in TABS.items() if shade(scr, (TAB_X - 0.01, TAB_X + 0.03), y, 0.02) > TAB_LIT), None),
        recall=counts(scr, PIECES, line)[0] if '追忆' in button and counts(scr, PIECES, line) else None,
        owned='出战' in ''.join(i['t'] for i in scr.items_in((0.74, 0.81, 0.97, 0.87))),
        level=roster.level(scr, *LEVEL, TOP),
        growing=bool(marks(scr, (TAB_MARK[0], TABS[SOURCE] - 0.035, TAB_MARK[1], TABS[SOURCE] - 0.01))),
        marked=tuple(y + TO_FACE for y in marks(scr, STRIP)),
        picked=picked(scr),
        faces=faces(scr),
    )


def read_portrait(scr):
    back = ''.join(i['t'] for i in scr.items_in(PORTRAIT_BACK)).upper()
    names = [re.sub(r'[^一-鿿·]', '', i['t']) for i in scr.items_in(PORTRAIT_NAME)]
    return max(names, key=len, default='') if 'ESC' in back or '返回' in back else ''


def read_panel(scr, line=None):
    title = re.search(rf'第([{NUMERALS}])根源', ''.join(i['t'] for i in scr.items_in(PANEL_TITLE)))
    if not title:
        return None
    button = ''.join(i['t'] for i in sorted(scr.items_in(PANEL_BUTTON), key=lambda i: i['x']))
    # 按钮左边的圆圈会读成字母 O
    return Panel(NUMERALS.index(title[1]) + 1, re.sub(r'[^一-鿿]', '', button), tuple(counts(scr, PANEL_COSTS, line)))


def counts(scr, region, line=None):
    seen = [COUNT.search(i['t'].replace(' ', '')) for i in sorted(scr.items_in(region), key=lambda i: i['x'])]
    if not any(seen) and line:
        seen = [COUNT.search(line(region).replace(' ', ''))]
    return [(int(m[1]), int(m[2])) for m in seen if m]


def read_name(scr):
    names = [re.sub(r'[^\w·]', '', i['t']) for i in scr.items_in(NAME)]
    return max(names, key=len, default='')


def shade(scr, across, y, high):
    h, w = scr.gray.shape
    return float(np.median(scr.gray[round((y - high) * h) : round((y + high) * h), round(across[0] * w) : round(across[1] * w)]))


def marks(scr, region):
    """region 里「!」的高度。头像上的比主菜单里的小，中间的「!」又把红色切开，所以不用 src/run/marks.py 的。"""
    h, w = scr.img.shape[:2]
    x0, y0, x1, y1 = round(region[0] * w), round(region[1] * h), round(region[2] * w), round(region[3] * h)
    part = scr.img[y0:y1, x0:x1, :3].astype(int)
    b, g, r = part[..., 0], part[..., 1], part[..., 2]
    red = ((r > 150) & (r - g > 90) & (r - b > 80)).astype(np.uint8)
    size = max(3, round(0.004 * w)) | 1
    whole = cv2.morphologyEx(red, cv2.MORPH_CLOSE, np.ones((size, size), np.uint8))
    found = []
    _, _, stats, centers = cv2.connectedComponentsWithStats(whole)
    for (left, top, wide, tall, area), (_, cy) in zip(stats[1:], centers[1:]):
        inside = part[top : top + tall, left : left + wide].min(axis=2)
        if 0.004 * w <= wide and 0.006 * w <= tall <= 0.013 * w and area > 0.55 * wide * tall and (inside > 150).sum() >= 3:
            found.append((y0 + cy) / h)
    return sorted(found)


def picked(scr):
    """选中的头像的高度，没有时是 None。

    选中的头像有一圈白边。后面那块亮的底不能用，鼠标停在别的头像上也有，背景亮的时候也分不出来。
    """
    h, w = scr.gray.shape
    lowest = scr.img[..., :3].min(axis=2)
    heights = np.arange(round(FACES[1] * h), round(FACES[3] * h))
    x = FACE_X * w
    ring = np.zeros((len(heights), len(RING_ANGLES)), np.uint8)
    for radius in (RING - 1, RING, RING + 1):
        dx, dy = radius * w / 1280 * np.cos(RING_ANGLES), radius * w / 1280 * np.sin(RING_ANGLES)
        rows = np.clip(np.rint(heights[:, None] + dy).astype(int), 0, h - 1)
        ring = np.maximum(ring, lowest[rows, np.rint(x + dx).astype(int)])
    white = (ring > 200).mean(axis=1)
    best = float(white.max())
    return float(heights[white == best].mean() / h) if best > 0.75 else None


def faces(scr):
    h, w = scr.gray.shape
    x0, y0, x1, y1 = FACES
    return cv2.resize(scr.gray[round(y0 * h) : round(y1 * h), round(x0 * w) : round(x1 * w)], (8, 80), interpolation=cv2.INTER_AREA)


def same_faces(a, b):
    return a is not None and b is not None and np.abs(a.astype(int) - b.astype(int)).mean() < SAME


class Unlock:
    """kinds 里有 STATS 时解锁追忆，有 SOURCE 时解锁溯源。rehearse 时只看材料够不够，不点解锁。

    给了 names 时只看这些角色。追忆和溯源合计最多解锁 most 项，不写就不限制。
    """

    def __init__(self, kinds=(STATS, SOURCE), rehearse=True, now=time.monotonic, names=(), most=None):
        self.kinds, self.rehearse, self.now, self.problem = kinds, rehearse, now, None
        self.names, self.most = names, most
        self.top, self.before, self.still, self.moved = False, None, 0, False
        self.view, self.since = None, 0
        # 这一屏里看过的头像的高度；看过的角色
        self.tried, self.seen = [], set()
        # 正在看的角色、他的头像、下一个根源；付过的是 ('recall', 角色) 或 ('unlock', 角色, 第几个)
        self.face, self.name, self.next, self.paid = None, None, None, None
        # 刚核对过的那一次；这个角色的溯源看过了
        self.paid_last, self.sourced = None, False
        self.at, self.clicks = 0, 0
        # [(角色, 追忆的 (持有, 需要) 或 None)] 和 [(角色, 第几个根源)]
        self.recalled, self.grown = [], []
        # 有「!」但是没能读出片段数量的角色
        self.unread = []
        self.last, self.repeats = None, 0

    def step(self, page):
        """(步骤, 点的位置)。这一帧还不能判断时返回 None。同一帧可以问很多次。"""
        if self.problem:
            return 'stop', CENTER
        if not page:
            return self.late() if self.paid else None
        try:
            if page.portrait:
                return self.at_portrait(page.portrait)
            return self.at_panel(page.panel) if page.panel else self.at_page(page)
        except Wrong as e:
            self.problem = str(e)
            return 'stop', CENTER

    @property
    def full(self):
        return self.most is not None and len(self.recalled) + len(self.grown) >= self.most

    def waited(self):
        return self.now() - self.at

    def late(self):
        if self.waited() > RESULT_WAIT:
            self.problem = f'点击解锁「{self.paid[1]}」后没有看到结果'
            return 'stop', CENTER
        return None

    def at_portrait(self, name):
        if not self.paid or self.paid[0] != 'recall' or not self.alike(name):
            return self.late() if self.paid else None
        return self.click('portrait', CENTER) if self.waited() > CALM else None

    def at_page(self, page):
        if self.paid:
            if self.paid[0] == 'recall' and page.tab == STATS and page.owned and not page.recall and self.alike(page.name):
                return 'recalled', CENTER
            return self.late()
        if self.next:
            return self.open_node(page)
        if self.full:
            return 'finish', CENTER
        if page.tab != STATS:
            return self.click('stats', (TAB_X, TABS[STATS]))
        if self.name:
            return self.at_character(page)
        if self.face is not None:
            return self.arrived(page)
        if not page.faces.any():
            return None
        if not self.top:
            if self.still >= 2 and same_faces(self.before, page.faces):
                return 'topped', CENTER
            return 'top', CENTER
        if not same_faces(self.view, page.faces):
            self.view, self.since = page.faces, self.now()
        if self.now() - self.since < CALM:
            return None
        if fresh := [y for y in page.marked if all(abs(y - t) > 0.03 for t in self.tried)]:
            return 'pick', (FACE_X, fresh[0])
        if self.still >= 2 and same_faces(self.before, page.faces):
            # 最下面的位置还有头像，说明一屏放不下
            if not self.moved and page.faces[-LAST_FACE:].std() > 5:
                raise Wrong('角色列表未能滚动')
            return 'finish', CENTER
        return 'scroll', CENTER

    def click(self, step, spot):
        """点了没有反应时过一会儿再点。"""
        if self.last and self.last[0] == step and self.waited() < OPEN_WAIT:
            return None
        return step, spot

    def arrived(self, page):
        """选中了刚点的头像，名称也读到了。"""
        if page.picked is not None and abs(page.picked - self.face) < 0.03 and page.name and self.waited() > CALM:
            return 'look', CENTER
        if self.waited() < OPEN_WAIT:
            return None
        if self.clicks >= OPENS:
            raise Wrong('点击角色头像后未能选中该角色')
        return 'pick', (FACE_X, self.face)

    def at_character(self, page):
        if not self.alike(page.name):
            if self.waited() < OPEN_WAIT:
                return None
            raise Wrong(f'查看「{self.name}」时显示的角色变了')
        if page.recall and STATS in self.kinds and self.name not in self.done(self.recalled):
            have, need = page.recall
            if have >= need > 0:
                return ('spare', CENTER) if self.rehearse else ('recall', centre(BUTTON))
        if page.growing and SOURCE in self.kinds and page.owned and not page.recall and not self.sourced:
            if page.level is None or page.level < TOP:
                return self.click('source', (TAB_X, TABS[SOURCE]))
        # 已拥有的显示「出战」，没有的显示「追忆」和片段数量，两样都没有就是还没读到
        if not page.owned and not page.recall:
            return None if self.waited() < OPEN_WAIT else ('leave', CENTER)
        if page.owned and SOURCE in self.kinds and not self.sourced and self.waited() < MARK_WAIT:
            return None
        return 'leave', CENTER

    def alike(self, name):
        """同一个名称偶尔会读错一个字。"""
        return SequenceMatcher(None, name, self.name).ratio() >= 0.5

    def open_node(self, page):
        if page.tab != SOURCE:
            return self.click('source', (TAB_X, TABS[SOURCE]))
        if self.last[0] != 'node' and self.waited() < 0.8:
            return None
        if self.next > TOP:
            return self.click('stats', (TAB_X, TABS[STATS]))
        return self.click('node', NODES[self.next - 1])

    def at_panel(self, panel):
        if not self.next:
            return self.click('back', CENTER)
        if self.paid:
            if panel.number == self.paid[2] and panel.button == '已解锁':
                return 'unlocked', CENTER
            return self.late()
        if self.next > TOP:
            return self.click('back', CENTER)
        if panel.number != self.next:
            x, y = NODES[self.next - 1]
            return self.click('node', (x + SHIFT, y))
        if self.waited() < CALM or not panel.button:
            return None
        if panel.button == '已解锁':
            return 'already', CENTER
        if panel.button == '解锁' and len(panel.costs) == 1:
            have, need = panel.costs[0]
            if have >= need > 0:
                return ('spare', CENTER) if self.rehearse else ('unlock', centre(PANEL_BUTTON))
        # 材料的数字可能还没显示出来
        return None if not panel.costs and self.waited() < OPEN_WAIT else self.click('back', CENTER)

    @staticmethod
    def done(results):
        return [r[0] for r in results]

    def take(self, step, page):
        """这一步马上要做，记下来。"""
        view = (page.name, page.tab, page.panel, page.picked and round(page.picked, 2)) if page else None
        moving = step in ('top', 'scroll')
        self.repeats = self.repeats + 1 if not moving and (step, view) == self.last else 0
        self.last, self.at = (step, view), self.now()
        if self.repeats >= TRIES:
            self.problem = '多次点击后画面没有变化'
        if moving:
            self.moved = self.moved or step == 'scroll' and self.before is not None and not same_faces(self.before, page.faces)
            self.still = self.still + 1 if same_faces(self.before, page.faces) else 1
            self.before, self.tried = page.faces, []
        elif step == 'topped':
            self.top, self.still, self.before = True, 0, None
        elif step == 'pick':
            again = self.face is not None
            if not again:
                self.face = next(y for y in page.marked if all(abs(y - t) > 0.03 for t in self.tried))
            self.clicks = self.clicks + 1 if again else 1
        elif step == 'look':
            self.tried.append(self.face)
            asked = not self.names or any(near(page.name, name) for name in self.names)
            self.face, self.name = None, page.name if asked and page.name not in self.seen else None
            self.seen.add(page.name)
            self.sourced = False
        elif step == 'source' and not self.next:
            # 等级读不出来就从第一个看起
            self.next, self.sourced = (page.level or 0) + 1, True
        elif step == 'recall':
            self.paid = 'recall', self.name
        elif step == 'recalled':
            self.recalled.append((self.name, None))
            self.paid_last, self.paid = self.paid, None
            # 解锁以后头像的顺序可能会变
            self.tried = []
        elif step == 'unlock':
            self.paid = 'unlock', self.name, self.next
        elif step in ('unlocked', 'already'):
            if step == 'unlocked':
                self.grown.append((self.name, self.next))
                self.paid_last, self.tried = self.paid, []
            self.paid, self.next = None, TOP + 1 if self.full else self.next + 1
        elif step == 'spare':
            self.spare(page)
        elif step == 'back':
            if self.next and page.panel.number == self.next and page.panel.button == '解锁' and len(page.panel.costs) != 1:
                self.unread.append(self.name)
            self.next = TOP + 1 if self.next else None
        elif step == 'stats':
            self.next = None
        elif step == 'leave':
            if not page.owned and not page.recall:
                self.unread.append(self.name)
            self.name = None

    def spare(self, page):
        """演练时记下能解锁什么。溯源按持有的片段算能连着解锁几个。"""
        if not page.panel:
            self.recalled.append((self.name, page.recall))
            return
        have, need = page.panel.costs[0]
        for number in range(self.next, min(TOP, self.next + have // need - 1) + 1):
            if not self.full:
                self.grown.append((self.name, number))
        self.next = TOP + 1


def title(number):
    return f'第{NUMERALS[number - 1]}根源'


def centre(region):
    x0, y0, x1, y1 = region
    return (x0 + x1) / 2, (y0 + y1) / 2
