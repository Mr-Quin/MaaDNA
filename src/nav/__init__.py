"""游戏界面导航：从任意界面走到指定界面，再把控制交还给调用的功能。

    from src.nav import Nav, Nightbook

    Nav(dev).go(Nightbook(65, row=2))

dev 是 src.device 的 Device，取画面、认文字和输入都通过它。
"""

from src.nav import edges, handlers  # noqa: F401  导入时登记内置的路线和界面处理方式
from src.nav.graph import LetterNotHeld, NavError, NoLetters, NoSuchEntry, NotOffered, WrongMission
from src.nav.nav import CACHE_PATH, Nav, State
from src.nav.targets import BookSection, CommissionTab, Letter, MainMenu, Menu, Mission, Nightbook, Page, Target, World

__all__ = [
    'CACHE_PATH',
    'NavError',
    'LetterNotHeld',
    'NoLetters',
    'NoSuchEntry',
    'NotOffered',
    'WrongMission',
    'Nav',
    'State',
    'Target',
    'World',
    'MainMenu',
    'Menu',
    'BookSection',
    'Page',
    'CommissionTab',
    'Mission',
    'Nightbook',
    'Letter',
]
