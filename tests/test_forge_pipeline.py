# 用真正的 MaaFramework 跑更新铸造清单的流水线。铸造页是 test_forge.py 里那个假的，文字识别换成它给出的文字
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
from custom import forge as desk  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.inventory import forge as F  # noqa: E402
from tests.telling import Focus, Reports  # noqa: E402
from tests.test_forge import Forge, astray, forge, materials, restless, weapons  # noqa: E402
from tests.test_inventory_pipeline import ESC, QUICK, Counter, Words, finished, on_the_way, texts, walking  # noqa: E402


class Hands(Counter):
    """把点击和滚动交给假的铸造页。"""

    def screencap(self):
        self.shown = self.shop.screen()
        return self.shown.img

    def click(self, x, y):
        self.shop.click(x / 1280, y / 720)
        return True

    def scroll(self, dx, dy):
        self.shop.scroll(dy < 0)
        return True


class ForgePipelineTest(unittest.TestCase):
    def run_task(self, page, patience=9000, **walk):
        anticheat.tripped.clear()
        desk.bench.__init__()
        screen.look.key = None
        self.game, said, nodes = walking(Hands, page, **walk or {'at': '铸造'}), [], check.load([])[0]
        game = self.game
        override = {**on_the_way(nodes), **{n: {**QUICK, 'timeout': patience} for n in nodes if n.startswith('Forge')}}
        resource, tasker = Resource(), Tasker()
        resource.post_bundle(str(check.BASE)).wait()
        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', lambda context: NS(read=lambda img, *_: list(game.shown.items))),
            patch.object(desk, 'enlarged', lambda context, image, region: F.text(game.shown, region)),
            patch.object(desk, 'say', lambda context, text: said.append(text)),
            patch.object(screen, 'say', lambda context, text, **_: said.append(text)),
        ):
            custom.register(resource, data)
            resource.register_custom_recognition('Words', Words(game))
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            tasker.add_context_sink(Focus(said))
            done = finished(tasker, 'ForgeListMain', override)
            path = os.path.join(data, 'inventory', 'inventory.json')
            self.saved = {}
            if os.path.exists(path):
                with open(path, encoding='utf-8') as f:
                    self.saved = json.load(f)
        self.said = said
        self.assertEqual((page.crafted, game.missed, {*game.keys} - {ESC}), (0, [], set()))
        return done

    def test_the_whole_list(self):
        told = Reports(self)
        self.assertTrue(self.run_task(forge()), self.said)
        self.assertEqual((told.parts[0], told.parts[-1]), ([(0, 2, '类')], [(2, 2, '类')]))
        self.assertEqual(len(self.saved['weapon_recipes']['items']), len(weapons()))
        self.assertEqual(len(self.saved['material_recipes']['items']), len(materials()))
        self.assertEqual(self.said[:2], ['武器配方 18 个，可铸造 11 个', '材料配方 8 个，可铸造 6 个'])
        text = '\n'.join(self.said)
        self.assertIn('可以铸造的未拥有武器', text)
        self.assertIn('最多可铸造其中 1 把（高级武器部件持有 2 个，每把需要 2 个）', text)
        self.assertIn('棘刺绝响（缺织羽的残响 50 个、绝响之证 2 个）', text)
        self.assertIn('启迪冠冕（缺花叶金冕 3 个）', text)

    def test_from_the_world_and_back(self):
        """打开时列表停在中间，上次的材料说明还开着，中途弹出密函刷新的提示。"""
        page = forge()
        page.tip, page.opens_at = ('别的材料', 1), 6
        self.assertTrue(self.run_task(page, at='大世界', popups=['刷新']), self.said)
        self.assertEqual([len(self.saved[k]['items']) for k in ('weapon_recipes', 'material_recipes')], [len(weapons()), len(materials())])
        self.assertEqual((self.game.at, self.game.opened, self.game.popups), ('大世界', ['铸造'], []))

    def test_a_page_that_cannot_be_read_ends_with_a_message(self):
        # 没有共用材料，不用点开看
        plain = Forge({F.WEAPONS: [(name, plans, 1, costs[1:]) for name, plans, _, costs in weapons()[:-1]]})
        blank, wild, late = forge(), restless(forge()), restless(plain, after=1)
        lost = astray(forge())
        blank.scroll = lambda down: setattr(blank, 'screen', lambda: texts(0))
        for page in (blank, wild, late, lost):
            self.assertFalse(self.run_task(page, patience=300))
            self.assertIn('在铸造页长时间没有进展', ''.join(self.said))
        # 每次回到顶部滚 12 下
        self.assertEqual((sum(wild.rolls), len(wild.rolls)), (0, 20 * 12))
        self.assertEqual((sum(late.rolls), len(lost.tabs)), (150, 20))

    def test_a_failed_scan_keeps_nothing_half_read(self):
        self.assertFalse(self.run_task(Forge({F.WEAPONS: weapons(), F.MATERIALS: materials()}, jump=0)))
        self.assertEqual(self.saved, {})
        self.assertIn('未能滚动', ''.join(self.said))


class CropTest(unittest.TestCase):
    def test_a_number_is_read_again_only_when_its_place_changes(self):
        """放大识别很慢，所以没有变的小块不再读。变了的要读新的，不能用别处的。"""
        read, image = [], np.zeros((720, 1280, 3), np.uint8)
        left, right = (0.1, 0.1, 0.2, 0.2), (0.6, 0.1, 0.7, 0.2)
        image[72:144, 128:256], image[72:144, 768:896] = 50, 200

        def line(crop, threshold):
            read.append(f'{crop.mean():.0f}')
            return read[-1]

        desk.bench.start(None)
        with patch.object(collect, 'Reader', lambda context: NS(line=line)):
            self.assertEqual([desk.enlarged(None, image, r) for r in (left, right, left, right)], ['50', '200', '50', '200'])
            self.assertEqual(read, ['50', '200'])
            image[72:144, 128:256] = 90
            self.assertEqual([desk.enlarged(None, image, r) for r in (left, right)], ['90', '200'])


if __name__ == '__main__':
    unittest.main()
