# 用真正的 MaaFramework 跑更新魔之楔清单和角色、武器清单的流水线。图鉴和陈列室是 test_collection.py 里那两个假的
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import numpy as np
from maa.resource import Resource
from maa.tasker import Tasker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402
import custom  # noqa: E402
from custom import collect, screen  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.device.base import Screen  # noqa: E402
from src.inventory import wedges as W  # noqa: E402
from src.inventory.store import VERSION  # noqa: E402
from tests.telling import Focus, Reports  # noqa: E402
from tests.test_collection import Book, book, hall, item, wedge  # noqa: E402
from tests.test_inventory_pipeline import ESC, QUICK, Counter, Words, finished, on_the_way, texts, walking  # noqa: E402
from tests.test_ranks import Loadout, example, gem, held  # noqa: E402


def whole(page):
    """图鉴总有五个分类，没写的各放一个。"""
    for n, tab in enumerate(W.TABS):
        page.tabs.setdefault(tab, (1, [wedge(500 + n, held=1)]))
    return page


class Hands(Counter):
    """把点击、滚动和 Esc 交给假的界面。"""

    def screencap(self):
        self.shown = self.taken(self.shop.screen())
        return self.shown.img

    def click(self, x, y):
        self.shop.click(x / 1280, y / 720)
        return True

    def scroll(self, dx, dy):
        self.shop.scroll(dy < 0)
        return True

    def click_key(self, key):
        self.keys.append(key)
        if hasattr(self.shop, 'back_out'):
            self.shop.back_out()
        else:
            self.shop.kind = None
        return True


class Both:
    """先打开图鉴，读完以后换成整备。"""

    def __init__(self, book, loadout):
        self.pages = [book, loadout]

    def __getattr__(self, name):
        return getattr(self.pages[0], name)


class CollectionPipelineTest(unittest.TestCase):
    def run_task(self, entry, page, more=(), saved=None, clock=None, **walk):
        """clock 默认按截了几张图来算。walk 是从哪里开始，见 Walking。不写时已经在要去的界面，结束后也不离开。"""
        anticheat.tripped.clear()
        screen.look.key = None
        game, said, nodes = walking(Hands, page, **walk) if walk else Hands(page), [], check.load([])[0]
        ours = ('Wedge', 'Roster', 'Rank')
        override = {n: {**QUICK, 'timeout': 9000} for n in nodes if n.startswith(ours)}
        if walk:
            override |= on_the_way(nodes)
        else:
            for scene in ('InWedgeBook', 'InGallery', 'InLoadout'):
                override[scene] = {'recognition': {'type': 'DirectHit'}}
            for prefix in ours:
                override[f'{prefix}Finish']['next'] = []
        self.saved = saved or {}
        resource, tasker = Resource(), Tasker()
        resource.post_bundle(str(check.BASE)).wait()
        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', lambda context: NS(read=lambda img, *_: list(game.shown.items))),
            patch.object(collect, 'enlarged', lambda *_: ''),
            patch.object(collect, 'say', lambda context, text: said.append(text)),
            patch.object(screen, 'say', lambda context, text, **_: said.append(text)),
            patch.object(collect, 'FrameClock', lambda: screen.FrameClock(clock or game.time)),
        ):
            path = os.path.join(data, 'inventory', 'inventory.json')
            if saved:
                os.makedirs(os.path.dirname(path))
                with open(path, 'w', encoding='utf-8') as f:
                    json.dump({'version': VERSION, **saved}, f)
            custom.register(resource, data)
            resource.register_custom_recognition('Words', Words(game))
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            tasker.add_context_sink(Focus(said))
            done = finished(tasker, entry, override | dict(more))
            self.locked = os.path.exists(os.path.join(data, 'config', 'anticheat_stop'))
            if os.path.exists(path):
                with open(path, encoding='utf-8') as f:
                    self.saved = json.load(f)
        self.said, self.game = said, game
        return done

    def setUp(self):
        self.told = Reports(self)

    def test_progress(self):
        self.assertTrue(self.run_task('WedgeListMain', whole(book(33))), self.said)
        parts = self.told.parts
        self.assertEqual(parts[-1], [(5, 5, '类')])
        self.assertEqual({p[0][:2] for p in parts}, {(n, 5) for n in range(6)})
        first = [p[1] for p in parts if p[0][0] == 0 and len(p) > 1]
        self.assertEqual((first, {t for _, t, _ in first}), (sorted(first), {33}))
        self.told.clear()
        self.assertTrue(self.run_task('RosterMain', hall()), self.said)
        self.assertEqual(self.told.parts[-1], [(3, 3, '类')])
        # 角色 31 个，一行 9 个，一屏看不完
        people = [p[1] for p in self.told.parts if p[0][0] == 0 and len(p) > 1]
        self.assertEqual((people, {t for _, t, _ in people}), (sorted(people), {31}))
        self.assertLess(people[0][0], people[-1][0])
        self.told.clear()
        page, items, _ = example()
        self.assertTrue(self.run_task('RankMain', page, saved={'wedges': {'read_at': 1, 'items': items}}), self.said)
        done, total, unit = self.told.parts[-1][0]
        self.assertEqual((done, unit), (total, '类'))
        self.assertEqual(self.told.results, [])

    def test_a_menu_without_the_entry_ends_with_a_message(self):
        """主菜单打开了，但是里面找不到入口。"""
        blank = {'recognition': {'type': 'Custom', 'param': {'custom_recognition': 'Never'}}}
        quick = {name: {**QUICK, 'timeout': 50} for name in check.load([])[0] if name.startswith(('SceneAnyEnter', '__'))}
        for entry, scene in (('WedgeListMain', 'InWedgeBook'), ('RosterMain', 'InGallery'), ('ForgeListMain', 'InForge')):
            menu = {'__SceneInMainMenu': {'recognition': {'type': 'DirectHit'}}, scene: blank}
            with self.subTest(entry):
                self.assertFalse(self.run_task(entry, whole(book(3)), quick | menu))
                self.assertIn('无法打开目标界面，任务已停止', ''.join(self.said))

    def test_all_wedges(self):
        page = whole(book(33))
        self.assertTrue(self.run_task('WedgeListMain', page), self.said)
        self.assertEqual((page.bought, self.game.keys), (0, []))
        self.assertEqual(list(self.saved['wedges']['totals'].values()), [[13, 33], [3, 12], [1, 1], [1, 1], [1, 1]])
        self.assertEqual(len(self.saved['wedges']['items']), 48)
        self.assertEqual(self.said[:2], ['角色：已收集 13/33', '近战武器：已收集 3/12'])

    def test_from_the_world_and_back(self):
        """打开时列表停在中间，中途弹出密函刷新的提示。"""
        page = whole(book(33))
        page.at = 2
        self.assertTrue(self.run_task('WedgeListMain', page, at='大世界', popups=['刷新']), self.said)
        self.assertEqual((page.bought, len(self.saved['wedges']['items'])), (0, 48))
        self.assertEqual((self.game.at, self.game.opened, self.game.popups, self.game.missed), ('大世界', ['魔之匣'], [], []))

    def test_a_page_that_does_not_answer_ends_with_a_message(self):
        """分类点不动，或者忽然什么都读不出来。"""
        dead, blank = whole(book(3)), whole(book(3))
        dead.tab, tabs = '近战武器', []
        dead.click = lambda x, y: tabs.append((x, y))
        blank.click = lambda x, y: setattr(blank, 'screen', lambda: texts(0))
        for page in (dead, blank):
            self.assertFalse(self.run_task('WedgeListMain', page, {'WedgeLoop': {'timeout': 600}}))
            self.assertIn('在魔之匣长时间没有进展', ''.join(self.said))
        self.assertEqual(len(tabs), 20)

    def test_a_frame_read_slowly_is_not_taken_for_a_dead_scroll(self):
        """刚滚动时截的画面还没有动，等读完已经过了很久。"""
        page = whole(book(60))
        plain, scroll, landing, downs, now = page.screen, page.scroll, [], [], [0]

        def later(down):
            landing.append((now[0] + 0.4, down))
            downs.append(down)

        def shown():
            while landing and landing[0][0] < now[0]:
                scroll(landing.pop(0)[1])
            scr = plain()
            now[0] += 1.4 if landing else 0.1
            return scr

        page.screen, page.scroll = shown, later
        self.assertTrue(self.run_task('WedgeListMain', page, clock=lambda: now[0]), self.said)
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

    def test_a_gallery_that_does_not_scroll_ends_with_a_message(self):
        page = hall()
        page.scroll = lambda down: None
        self.assertFalse(self.run_task('RosterMain', page))
        self.assertIn('角色：列表未能滚动', ''.join(self.said))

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
        self.assertTrue(anticheat.tripped.is_set() and self.locked)
        self.assertEqual(page.log_clicks, 6)

    def test_all_characters_and_weapons(self):
        self.assertTrue(self.run_task('RosterMain', hall()), self.said)
        self.assertEqual(len(self.saved['roster']['items']), 31 + 32 + 7)
        self.assertEqual(self.game.keys, [ESC, ESC])
        self.assertEqual(self.said[0], '角色：已拥有 26/31')
        self.assertIn('未拥有的角色 5 个', ''.join(self.said))

    def ranks(self):
        return {(i['name'], i['kind']): i['rank'] for i in self.saved['wedge_ranks']['items'] if i['rank']}

    def test_only_the_ranks(self):
        page, items, right = example()
        only = {'WedgeUpdateList': {'enabled': False}}
        self.assertTrue(self.run_task('WedgeUpdate', page, only, {'wedges': {'read_at': 1, 'items': items}}), self.said)
        self.assertEqual((self.ranks(), page.harm, set(self.game.keys)), (right, 0, {ESC}))
        self.assertEqual(self.said, ['已增幅的金色魔之楔 5 种，其中满级 2 种'])

    def test_ranks_on_several_pages(self):
        many = [gem(f'人面狮之{chr(0x4E10 + n * 7)}{chr(0x5E10 + n)}', rank=1 + n % 5) for n in range(20)]
        page = Loadout({'风': [('赛琪', [], [*many, *(gem('人面狮之进击', level=0) for _ in range(18))])]})
        page.jump = 9
        saved = {'wedges': {'read_at': 1, 'items': [*(held(g['name']) for g in many), held('人面狮之进击')]}}
        self.assertTrue(self.run_task('RankMain', page, saved=saved), self.said)
        self.assertEqual((self.ranks(), page.harm), ({(g['name'], '角色'): g['rank'] for g in many}, 0))

    def test_what_was_read_is_kept_when_the_game_stalls(self):
        page, items, right = example()
        turn = page.back_out
        page.back_out = lambda: (turn(), setattr(page, 'screen', lambda: Screen(np.zeros((720, 1280, 3), np.uint8), [])))
        self.assertFalse(self.run_task('RankMain', page, {'RankLoop': {'timeout': 700}}, {'wedges': {'read_at': 1, 'items': items}}))
        self.assertIn('长时间没有进展', ''.join(self.said))
        self.assertEqual(self.ranks(), {k: v for k, v in right.items() if k[1] != '角色，雷属性'})

    def test_dead_clicks_fail_the_rank_scan(self):
        page, items, _ = example()
        page.deaf = 9999
        self.assertFalse(self.run_task('RankMain', page, saved={'wedges': {'read_at': 1, 'items': items}}))
        self.assertIn('画面未发生变化。任务已停止', ''.join(self.said))
        self.assertEqual(self.told.results, [])

    def test_ranks_need_a_list(self):
        page = example()[0]
        self.assertFalse(self.run_task('WedgeUpdate', page, {'WedgeUpdateList': {'enabled': False}}))
        self.assertEqual((page.kind, '还没有魔之楔清单' in ''.join(self.said)), ('整备', True))

    def test_the_list_and_then_the_ranks(self):
        pages = Both(whole(book(33)), example()[0])
        publish = collect.publish
        with patch.object(collect, 'publish', lambda store: (publish(store), pages.pages[1:] and pages.pages.pop(0))):
            self.assertTrue(self.run_task('WedgeUpdate', pages), self.said)
        self.assertEqual((len(pages.pages), pages.harm), (1, 0))
        self.assertEqual(self.said[0], '角色：已收集 13/33')
        self.assertIn('已增幅的金色魔之楔', ''.join(self.said))


if __name__ == '__main__':
    unittest.main()
