"""图鉴和背包里的格子列表：每行格数固定，一次只看得到几行。

Walk 记住看到了第几行。每次滚动都到不了整数行，所以先按行距算出大概滚到了哪里，再和上次看到的名称核对。
"""

import math
from collections import Counter
from dataclasses import dataclass

from src.nav.text_zh import han

# 同一行的文字高度最多差这么多
LEVEL = 0.007
# 估计的位置和看到的最多差这么多行
SLACK = 0.35
# 没有滚动时，同一行两次读到的高度最多差这么多
STILL = 0.003
# 没有滚动时，位置最多差这么多行。一下滚过两页时差 0.06 行，不能当成没滚
UNMOVED = 0.04


@dataclass(frozen=True)
class Grid:
    """坐标都是占画面的比例。y 指的是名称最下面一行字的高度。"""

    left: float
    step: float
    columns: int
    pitch: float
    # 滚到顶时第一行、滚到底时最后一行的高度
    first: float
    last: float
    # 名称会出现的高度，和整格都露出来时名称的高度
    names: tuple
    clear: tuple
    # 滚动一次经过几行。要比看得到的行数少，前后才接得上
    jump: float

    def lines(self, total):
        return math.ceil(total / self.columns)

    def end(self, total):
        """滚到底时，上面滚过去了几行。"""
        return max(0, self.lines(total) - 1 - (self.last - self.first) / self.pitch)

    def at(self, n):
        """第 n 列的中心。"""
        return self.left + self.step * n

    def column(self, x):
        n = round((x - self.left) / self.step)
        return n if 0 <= n < self.columns and abs(x - self.at(n)) < self.step * 0.45 else None


@dataclass(frozen=True)
class Line:
    """画面上的一行，没读到名称的格子是空字符串。"""

    y: float
    names: tuple


def read_lines(items, grid):
    """画面上的各行，从上到下。鼠标和图案有时会被读成字，不在行的高度上的都不要。"""
    seen = [(i, grid.column(i['x'])) for i in items if grid.names[0] <= i['y'] <= grid.names[1] and i['t'].strip()]
    seen = [(i, n) for i, n in seen if n is not None]
    if not seen:
        return []
    near = lambda y: [i for i, _ in seen if abs(away(i['y'], y, grid.pitch)) < LEVEL]
    base = max((i['y'] for i, _ in seen), key=lambda y: len(near(y)))
    offset = sum(away(i['y'], base, grid.pitch) for i in near(base)) / len(near(base))
    top = grid.names[0] + (base + offset - grid.names[0]) % grid.pitch
    lines = []
    for k in range(int((grid.names[1] - top) / grid.pitch + 1.01)):
        y, cells = top + k * grid.pitch, [''] * grid.columns
        # 长的名称分成两行，上面那行也算进来。同一行字偶尔会读成左右两段
        for item, n in sorted(seen, key=lambda s: (s[0]['y'] - y > -LEVEL, s[0]['x'])):
            if -0.03 < item['y'] - y < LEVEL:
                cells[n] += item['t']
        if any(cells):
            lines.append(Line(y, tuple(cells)))
    return lines


def away(y, base, pitch):
    """离最近的一行差多少。"""
    return (y - base + pitch / 2) % pitch - pitch / 2


def alike(a, b):
    """同一个格子两次读到的名称。偶尔读错字，所以有一半的字相同就算。"""
    a, b = han(a) or a, han(b) or b
    return bool(a and b) and sum((Counter(a) & Counter(b)).values()) * 2 >= max(len(a), len(b))


class Walk:
    """把 total 个格子从上到下看一遍。"""

    def __init__(self, grid, total, titles=None):
        self.grid, self.total = grid, total
        self.titles, self.view = titles or {}, []
        # 上面滚过去了几行，和滚动以后应该到哪里
        self.above = self.expected = 0

    def scrolled(self):
        self.expected = min(self.above + self.grid.jump, self.grid.end(self.total))

    def locate(self, lines):
        """{第几行: Line}。接不上时返回 None：可能还在滚动。滚动没有生效时按原来的位置算。

        很多魔之楔的名称是一样的，光看名称分不出滚没滚。高度没有变的先当作没滚，再滚一次就知道了。
        """
        if not lines:
            return None
        view = [line.y for line in lines]
        still = len(view) == len(self.view) and all(abs(a - b) <= STILL for a, b in zip(view, self.view))
        whole = (self.grid.first - lines[0].y) / self.grid.pitch
        for guess in (self.above, self.expected) if still else (self.expected, self.above):
            above = whole + round(guess - whole)
            if abs(above - guess) > (SLACK if guess == self.expected else UNMOVED):
                continue
            start = round(above + (lines[0].y - self.grid.first) / self.grid.pitch)
            placed = {start + n: line for n, line in enumerate(lines)}
            if start >= 0 and max(placed) < self.grid.lines(self.total) and self.fits(placed):
                # 滚动可能只是还没开始，expected 要留着
                self.expected = above if guess == self.expected else self.expected
                self.above, self.view = above, view
                for n, line in placed.items():
                    self.titles.setdefault(n, [Counter() for _ in line.names])
                    for title, name in zip(self.titles[n], line.names):
                        title[name] += bool(name)
                return placed
        return None

    def fits(self, placed):
        known = [(title, name) for n, line in placed.items() if n in self.titles for title, name in zip(self.titles[n], line.names)]
        pairs = [(self.most(title), name) for title, name in known if name and self.most(title)]
        if not pairs:
            return not self.titles
        return sum(alike(a, b) for a, b in pairs) >= len(pairs) * 0.7

    @staticmethod
    def most(title):
        return max(title, key=lambda t: (title[t], len(t)), default='')

    def name(self, n):
        """第 n 格的名称，取看到最多次的。"""
        line = self.titles.get(n // self.grid.columns)
        return self.most(line[n % self.grid.columns]) if line else ''

    def spot(self, n, placed):
        """第 n 格名称的位置，没有完整露出来时返回 None。"""
        line = placed.get(n // self.grid.columns)
        return (self.grid.at(n % self.grid.columns), line.y) if line and self.clear(line) else None

    def clear(self, line):
        return self.grid.clear[0] <= line.y <= self.grid.clear[1]
