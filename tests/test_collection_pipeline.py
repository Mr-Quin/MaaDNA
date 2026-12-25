# 用真正的 MaaFramework 跑更新魔之楔清单和角色、武器清单的流水线。图鉴和陈列室是 test_collection.py 里那两个假的
import json
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from maa.resource import Resource
from maa.tasker import Tasker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402
import custom  # noqa: E402
from custom import collect, screen  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.inventory import wedges as W  # noqa: E402
from tests.test_collection import Book, book, hall, item, wedge  # noqa: E402
from tests.test_inventory_pipeline import Counter  # noqa: E402

ESC = 27


def whole(page):
    """图鉴总有五个分类，没写的各放一个。"""
    for n, tab in enumerate(W.TABS):
        page.tabs.setdefault(tab, (1, [wedge(500 + n, held=1)]))
    return page


class Hands(Counter):
    """把点击、滚动和 Esc 交给假的界面。"""

    def screencap(self):
        self.shown = self.shop.screen()
        return self.shown.img

    def click(self, x, y):
        self.shop.click(x / 1280, y / 720)
        return True

    def scroll(self, dx, dy):
        self.shop.scroll(dy < 0)
        return True

    def click_key(self, key):
        self.keys.append(key)
        self.shop.kind = None
        return True


class CollectionPipelineTest(unittest.TestCase):
    def run_task(self, entry, page, more=()):
        anticheat.tripped.clear()
        screen.look.key = None
        game, said = Hands(page), []
        ours = ('Wedge', 'Roster')
        override = {n: {'post_delay': 0, 'rate_limit': 0, 'timeout': 9000} for n in check.load([])[0] if n.startswith(ours)}
        for scene in ('InWedgeBook', 'InGallery'):
            override[scene] = {'recognition': {'type': 'DirectHit'}}
        for prefix in ours:
            override[f'{prefix}Finish']['next'] = []
        resource, tasker = Resource(), Tasker()
        resource.post_bundle(str(check.BASE)).wait()
        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', lambda context: NS(read=lambda img, *_: list(game.shown.items))),
            patch.object(collect, 'enlarged', lambda *_: ''),
            patch.object(collect, 'say', lambda context, text: said.append(text)),
            patch.object(screen, 'say', lambda context, text, **_: said.append(text)),
        ):
            custom.register(resource, data)
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            job = tasker.post_task(entry, override | dict(more)).wait()
            path = os.path.join(data, 'inventory', 'inventory.json')
            self.saved = {}
            if os.path.exists(path):
                with open(path, encoding='utf-8') as f:
                    self.saved = json.load(f)
        self.said, self.game = said, game
        return job.succeeded

    def test_a_menu_without_the_entry_ends_with_a_message(self):
        """主菜单打开了，但是里面找不到入口。"""
        blank = {'recognition': {'type': 'Custom', 'param': {'custom_recognition': 'Never'}}}
        quick = {name: {'timeout': 1500} for name in check.load([])[0] if name.startswith('SceneAnyEnter')}
        for entry, scene in (('WedgeListMain', 'InWedgeBook'), ('RosterMain', 'InGallery'), ('ForgeListMain', 'InForge')):
            menu = {'__SceneInMainMenu': {'recognition': {'type': 'DirectHit'}}, scene: blank}
            with self.subTest(entry):
                self.assertFalse(self.run_task(entry, whole(book(3)), quick | menu))

    def test_all_wedges(self):
        page = whole(book(33))
        self.assertTrue(self.run_task('WedgeListMain', page), self.said)
        self.assertEqual((page.bought, self.game.keys), (0, []))
        self.assertEqual(list(self.saved['wedges']['totals'].values()), [[13, 33], [3, 12], [1, 1], [1, 1], [1, 1]])
        self.assertEqual(len(self.saved['wedges']['items']), 48)
        self.assertEqual(self.said[:2], ['角色：已收集 13/33', '近战武器：已收集 3/12'])

    def test_a_frame_read_slowly_is_not_taken_for_a_dead_scroll(self):
        """刚滚动时截的画面还没有动，等读完已经过了很久。"""
        page = whole(book(60))
        plain, scroll, landing, downs = page.screen, page.scroll, [], []

        def later(down):
            landing.append((time.monotonic() + 0.4, down))
            downs.append(down)

        def shown():
            while landing and landing[0][0] < time.monotonic():
                scroll(landing.pop(0)[1])
            scr = plain()
            if landing:
                time.sleep(1.4)
            return scr

        page.screen, page.scroll = shown, later
        self.assertTrue(self.run_task('WedgeListMain', page), self.said)
        self.assertEqual(len(self.saved['wedges']['items']), 75)
        self.assertEqual(downs.count(True), 2)

    def test_what_can_be_crafted_is_told(self):
        page = Book({'角色': (1, [wedge(1, held=3), wedge(2, held=0, name='海妖之盛怒', ways=('铸造（可铸造：2）',))])})
        whole(page)
        self.assertTrue(self.run_task('WedgeListMain', page), self.said)
        self.assertEqual(self.said[5:], ['未收集的魔之楔 1 个，持有多个的 1 个', '可以铸造的未收集魔之楔 1 个：海妖之盛怒'])

    def test_a_dead_list_fails_and_keeps_the_tabs_already_read(self):
        page = whole(book(25))
        page.tabs['近战武器'] = (3, [wedge(n + 400, held=0) for n in range(60)])
        select = page.click

        def click(x, y):
            select(x, y)
            page.jump = 0.0001 if page.tab == '近战武器' else page.jump

        page.click = click
        self.assertFalse(self.run_task('WedgeListMain', page))
        self.assertEqual(list(self.saved['wedges']['totals']), ['角色'])
        self.assertIn('近战武器分类：列表未能滚动', ''.join(self.said))

    def test_an_anti_cheat_message_stops_the_scan(self):
        page = whole(book(33))
        plain = page.screen

        def shown():
            scr = plain()
            if page.log_clicks > 5:
                scr.items.append(item('检测到游戏环境异常(4331003)', 0.5, 0.5))
                scr.img[0, 0] = 255
            return scr

        page.log_clicks = 0
        select = page.click

        def click(x, y):
            page.log_clicks += 1
            select(x, y)

        page.screen, page.click = shown, click
        self.addCleanup(anticheat.tripped.clear)
        self.assertFalse(self.run_task('WedgeListMain', page))
        self.assertTrue(anticheat.tripped.is_set())
        self.assertEqual(page.log_clicks, 6)

    def test_all_characters_and_weapons(self):
        self.assertTrue(self.run_task('RosterMain', hall()), self.said)
        self.assertEqual(len(self.saved['roster']['items']), 31 + 32 + 7)
        self.assertEqual(self.game.keys, [ESC, ESC])
        self.assertEqual(self.said[0], '角色：已拥有 26/31')
        self.assertIn('未拥有的角色 5 个', ''.join(self.said))


if __name__ == '__main__':
    unittest.main()
