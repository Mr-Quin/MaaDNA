# 用真正的 MaaFramework 跑购买密函的流水线。商店是 test_inventory.py 里那个假的，文字识别换成它给出的文字
import json
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from maa.controller import CustomController
from maa.resource import Resource
from maa.tasker import Tasker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402
import custom  # noqa: E402
from custom import inventory, screen  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.inventory import letters as L  # noqa: E402
from tests.telling import Reports  # noqa: E402
from tests.test_inventory import Shop  # noqa: E402

BUY, CANCEL = (0.6, 0.726), (0.397, 0.726)


class Counter(CustomController):
    """把点击和滚动交给假的商店。"""

    def __init__(self, shop):
        self.shop, self.keys, self.buys, self.got = shop, [], 0, False
        super().__init__()

    def screencap(self):
        self.shop.shown_now = self.shop.screen()
        return self.shop.shown_now.img

    def click(self, x, y):
        shop, at = self.shop, (x / 1280, y / 720)
        near = lambda spot: abs(at[0] - spot[0]) < 0.02 and abs(at[1] - spot[1]) < 0.02
        if self.got:
            self.got = False
        elif shop.open:
            if near(BUY):
                self.buys += 1
                shop.do('pay', None)
                self.got = True
            elif near(CANCEL):
                shop.do('close', None)
            else:
                shop.do('count', next(s for s in L.STEPS.values() if near(s)))
        elif tab := next((t for t, tx in L.TABS.items() if near((tx, L.TAB_Y))), None):
            shop.do('tab', (L.TABS[tab], L.TAB_Y))
        elif box := next((b for b in (L.UNFINISHED, L.NO_LETTERS) if near(b)), None):
            shop.do('filter', box)
        else:
            page = L.read_page(shop.screen())
            shop.do('card', next(s for s in map(L.safe_spot, page.cards) if near(s)))
        return True

    def scroll(self, dx, dy):
        self.shop.do('top' if dy > 0 else 'scroll', None)
        return True

    def click_key(self, keycode):
        self.keys.append(keycode)
        return True

    def connect(self):
        return True

    def request_uuid(self):
        return 'shop'

    def get_features(self):
        return 0

    def touch_move(self, *args):
        return True

    def start_app(self, intent):
        return False

    stop_app = input_text = key_down = key_up = touch_up = start_app

    def swipe(self, *args):
        return False

    touch_down = relative_move = shell = swipe

    def inactive(self):
        return True


class BuyPipelineTest(unittest.TestCase):
    def run_task(self, shop, *cases, names='', buying=True, tamper=None):
        anticheat.tripped.clear()
        inventory.desk.__init__()
        screen.look.key = None
        game, said = Counter(shop), []
        with open(check.ASSETS / 'tasks' / 'Inventory.json', encoding='utf-8') as f:
            options = json.load(f)['option']
        override = {}

        def add(changes):
            for node, what in changes.items():
                mine = override.setdefault(node, {})
                mine['attach'] = {**mine.get('attach', {}), **what.get('attach', {})}
                mine.update({k: v for k, v in what.items() if k != 'attach'})

        for option, case in [('LetterBuyMode', '直接购买' if buying else '只列出计划'), *cases]:
            add(next(c for c in options[option]['cases'] if c['name'] == case).get('pipeline_override', {}))
        add({'LetterBuyStart': {'attach': {'每种补到': '12', '最多使用线索': '150', '名称': names}}})
        for name, node in check.load([])[0].items():
            if name.startswith(('Letter', 'Inventory', '__Letter')):
                override.setdefault(name, {}).update(post_delay=0, rate_limit=0, timeout=3000)
        yes = {'recognition': {'type': 'DirectHit'}}
        override['InLetterShop'] = yes
        override['LettersFinish'].update(next=[])
        # 弹窗由「点过购买」代替，按钮和标题用假的文字识别
        for node in ('LetterGot', '__LetterPayButton', '__LetterPayTitle'):
            override.setdefault(node, {}).update(yes)
        if tamper:
            override[tamper] = {'recognition': {'type': 'OCR', 'param': {'roi': [0, 0, 60, 60], 'expected': ['没有这个字']}}}
        # 识别到弹窗的位置和真正的「购买」按钮一样，点哪里由 box 决定
        override['__LetterPayButton'].setdefault('recognition', yes['recognition'])
        if tamper != '__LetterPayButton':
            override['__LetterPayButton'] = {'recognition': {'type': 'DirectHit', 'param': {'roi': [758, 513, 20, 20]}}}
        resource, tasker = Resource(), Tasker()
        resource.post_bundle(str(check.BASE)).wait()

        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', lambda context: NS(read=lambda img, *_: list(shop.shown_now.items))),
            patch.object(inventory, 'zoomed', lambda context, image, region: joined(shop.shown_now, region)),
            patch.object(inventory, 'say', lambda context, text: said.append(text)),
            patch.object(screen, 'say', lambda context, text, **_: said.append(text)),
        ):
            custom.register(resource, data)
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            began = time.monotonic()
            job = tasker.post_task('LetterBuyMain', override).wait()
            self.assertLess(time.monotonic() - began, 40)
            path = os.path.join(data, 'inventory', 'inventory.json')
            self.saved = {}
            if os.path.exists(path):
                with open(path, encoding='utf-8') as f:
                    self.saved = json.load(f)
        self.assertEqual(game.keys, [])
        self.game, self.said = game, said
        return job.succeeded


def joined(scr, region):
    return ''.join(i['t'] for i in sorted(scr.items_in(region), key=lambda i: i['x']))


def shop():
    return Shop(
        {L.CHARACTERS: [['甲甲', 5, 3, False], ['乙乙', 2, 0, False]], L.WEAPONS: [['丙丙', None, 0, False], ['丁丁', 3, 0, False]]}, 999
    )


class LettersTest(BuyPipelineTest):
    def setUp(self):
        self.told = Reports(self)

    def test_buying_nothing_is_told_apart(self):
        self.assertTrue(self.run_task(shop()))
        read = [[(n, None, '种')] for n in range(5)]
        self.assertEqual((self.told.parts[:5], self.told.parts[5], self.told.parts[-1]), (read, [(0, 15, '张')], [(15, 15, '张')]))
        self.assertEqual(self.told.clear(), [])
        self.assertTrue(self.run_task(shop(), buying=False))
        self.assertEqual(self.told.clear(), ['plan'])
        plenty = Shop({L.CHARACTERS: [['甲甲', 5, 12, False]], L.WEAPONS: [['丙丙', 6, 12, False]]}, 999)
        self.assertTrue(self.run_task(plenty))
        self.assertEqual((list(self.told.parts), self.told.clear()), (read[:3], ['nothing']))
        poor = shop()
        poor.clues = 1
        self.assertTrue(self.run_task(poor))
        self.assertEqual((poor.paid, self.told.clear()), ([], ['short']))
        # 持有数没有读出来，不能说不用买
        unread = Shop({L.CHARACTERS: [['甲甲', 5, 3, False]], L.WEAPONS: [['丙丙', 6, 12, False]]}, 999)
        unread.misread['held'] = '？'
        self.assertTrue(self.run_task(unread))
        self.assertEqual((unread.paid, self.told.clear()), ([], []))
        self.assertIn('无法确定是否需要购买', ''.join(self.said))
        # 还没有持有清单时买指定的，没有总数
        self.assertTrue(self.run_task(shop(), ('LetterBuyTarget', '指定名称'), names='乙乙'))
        self.assertEqual((self.told.parts, self.told.results), ([], []))

    def test_buys_once_for_each_letter(self):
        s = shop()
        self.assertTrue(self.run_task(s))
        # 没有的先买，再按等级；一共最多花 150
        self.assertEqual(dict(s.paid), {'丙丙': 12, '甲甲': 3})
        self.assertEqual((self.game.buys, s.clues), (2, 849))
        self.assertEqual(self.saved['characters']['items']['甲甲']['letters'], 6)
        self.assertEqual(len(self.saved['bought']), 2)

    def test_listing_the_plan_never_clicks_buy(self):
        s = shop()
        self.assertTrue(self.run_task(s, buying=False))
        self.assertEqual((self.game.buys, s.paid, s.clues), (0, [], 999))
        self.assertIn('可以购买：', ''.join(self.said))

    def test_named(self):
        s = shop()
        self.assertTrue(self.run_task(s, ('LetterBuyTarget', '指定名称'), names='乙乙、没有'))
        self.assertEqual((s.paid, self.game.buys), ([('乙乙', 12)], 1))
        self.assertIn('「没有」', ''.join(self.said))

    def test_a_missing_name_is_asked_for(self):
        self.assertFalse(self.run_task(shop(), ('LetterBuyTarget', '指定名称')))
        self.assertIn('请先展开', ''.join(self.said))

    def test_nothing_is_paid_when_the_button_or_the_title_is_wrong(self):
        for node in ('__LetterPayButton', '__LetterPayTitle'):
            s = shop()
            self.assertFalse(self.run_task(s, tamper=node))
            self.assertEqual((self.game.buys, s.paid), (0, []))

    def test_a_bug_in_reading_stops_at_once_and_says_so(self):
        s = shop()
        with patch.object(L, 'read_offer', side_effect=KeyError('名称')):
            self.assertFalse(self.run_task(s))
        self.assertIn('程序内部错误。任务已停止，请在游戏中确认', self.said)
        self.assertEqual(s.paid, [])


if __name__ == '__main__':
    unittest.main()
