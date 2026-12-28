"""持有清单页面和获取建议。"""

import hashlib
import os
import time
from pathlib import Path

from maa.custom_action import CustomAction
from steps import trace

from custom.message import say
from custom.mission import reported
from custom.settings import attach
from src.inventory import report
from src.inventory.advice import advice
from src.inventory.catalog import corrected
from src.inventory.ranks import ranked
from src.inventory.report import page
from src.inventory.store import Store
from src.run.job import Failed
from src.run.record import patiently

PAGE = 'inventory.html'
ROOT = Path(__file__).resolve().parent.parent.parent


def picture(name):
    """tools/icons.py 下载的图标，没有下载时是 None。"""
    for folder in (ROOT / 'icons', ROOT / 'assets' / 'icons'):
        if (file := folder / f'{name}.webp').is_file():
            return file.read_bytes()


def stamp():
    """写在网页末尾，更新程序后用来判断网页是不是旧样式的。"""
    return f'<!-- {hashlib.sha256(Path(report.__file__).read_bytes()).hexdigest()[:16]} -->'


def refresh(folder):
    """程序更新后，用保存的清单重新生成网页。"""
    path = Path(folder, PAGE)
    try:
        if path.is_file() and not path.read_text('utf-8').endswith(stamp()):
            publish(Store(str(path.with_name('inventory.json'))))
    except Exception as e:
        trace.line(f'未能重新生成持有清单页面：{e!r}')


def publish(store, copies=1):
    """把清单写成网页，和清单文件放在一起。返回写进去的建议。"""
    data = corrected(ranked(store.data))
    parts = advice(data, copies)
    path = os.path.join(os.path.dirname(store.path), PAGE)
    with open(path + '.new', 'w', encoding='utf-8') as f:
        f.write(page(data, time.time(), parts, picture) + stamp())
    patiently(lambda: os.replace(path + '.new', path))
    trace.line(f'持有清单页面已更新：{path}')
    return parts


class Advise(CustomAction):
    """只看已经保存的清单，不碰游戏。"""

    def __init__(self, data):
        super().__init__()
        self.path = os.path.join(data, 'inventory', 'inventory.json')

    @reported
    def run(self, context, argv):
        store = Store(self.path)
        if set(store.data) == {'version'}:
            raise Failed('还没有保存的清单。请先运行「更新角色和武器清单」和「更新魔之楔清单」')
        for title, lines in publish(store, attach(context, argv.node_name)['金色魔之楔']):
            for line in lines:
                say(context, f'{title}｜{line}')
        say(context, f'详细内容请查看「持有清单」页，也可以用浏览器打开「inventory/{PAGE}」')
        return True
