"""功能可以请求到达的界面。

目标给导航器两样东西：goal（到达时界面应该是什么样）和 route（从大世界到它经过的节点）。
转成文字时是给用户看的名字。
"""

from dataclasses import dataclass

from src.nav import edges
from src.nav import text_zh as T


class Target:
    def goal(self):
        raise NotImplementedError

    def route(self):
        return edges.route(self.goal())


@dataclass(frozen=True)
class World(Target):
    def __str__(self):
        return '大世界'

    def goal(self):
        return {'screen': 'world'}


@dataclass(frozen=True)
class MainMenu(Target):
    def __str__(self):
        return '主菜单'

    def goal(self):
        return {'screen': 'main_menu'}


@dataclass(frozen=True)
class Menu(Target):
    """主菜单图标打开的界面，比如 Menu('背包')。"""

    name: str

    def __str__(self):
        return f'「{self.name}」'

    def goal(self):
        return {'screen': 'menu', 'name': self.name}


@dataclass(frozen=True)
class BookSection(Target):
    """手册顶栏的分区，比如 BookSection('梦魔残声')。"""

    name: str

    def __str__(self):
        return f'「{self.name}」'

    def goal(self):
        return {'screen': 'book', 'section': self.name}


@dataclass(frozen=True)
class Page(Target):
    """从手册分区进入的页面：'迷津' 或 'boss_map'。"""

    name: str

    def __str__(self):
        return f'「{T.PAGE_ENTRY[self.name][0]}」中的页面'

    def goal(self):
        return {'screen': 'page', 'name': self.name}


@dataclass(frozen=True)
class CommissionTab(Target):
    tab: str

    def __str__(self):
        return f'「{self.tab}」'

    def goal(self):
        return {'screen': 'commission', 'tab': self.tab}


@dataclass(frozen=True)
class Mission(Target):
    """委托页的卡片和等级，比如 Mission('扼守/无尽', lv=60)。"""

    mode: str
    lv: int | None = None

    def __str__(self):
        return f'「{self.mode}」委托' + (f' Lv.{self.lv}' if self.lv else '')

    def goal(self):
        return {'screen': 'start', 'via': T.TABS[0], 'mode': self.mode, 'lv': self.lv}


@dataclass(frozen=True)
class Nightbook(Target):
    """夜航手册的一行：等级页加行号（从上往下，0 起）或行名的一部分。

    给了 mode / lv 时会在开始界面上核对。
    """

    level: int
    row: int | str = 0
    mode: str | None = None
    lv: int | None = None

    def __str__(self):
        return f'夜航手册 Lv.{self.level} ' + (f'第 {self.row + 1} 个关卡' if isinstance(self.row, int) else f'「{self.row}」')

    def goal(self):
        return {'screen': 'start', 'via': T.TABS[1], 'book': self.level, 'row': self.row, 'mode': self.mode, 'lv': self.lv}


@dataclass(frozen=True)
class Letter(Target):
    """委托密函里的一个委托，可以限定栏位：'角色'、'武器' 或 '魔之楔'。"""

    mode: str
    column: str | None = None

    def __str__(self):
        return f'「{self.column}」密函' if self.column else '委托密函'

    def goal(self):
        return {'screen': 'start', 'via': T.TABS[2], 'mode': self.mode, 'lv': None, 'column': self.column}
