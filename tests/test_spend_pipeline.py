# 用真正的 MaaFramework 跑铸造武器和解锁角色的流水线，画面是 test_smith.py 和 test_unlock.py 里那两个假的
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from maa.resource import Resource
from maa.tasker import Tasker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402
import custom  # noqa: E402
from custom import collect, screen, unlock  # noqa: E402
from custom import forge as desk  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.inventory import forge as F  # noqa: E402
from tests.test_inventory_pipeline import Counter  # noqa: E402
from tests.test_smith import Smithy, shelf  # noqa: E402
from tests.test_unlock import Loadout, people  # noqa: E402


class Hands(Counter):
    def screencap(self):
        self.shown = self.shop.screen()
        return self.shown.img

    def click(self, x, y):
        self.shop.click(x / 1280, y / 720)
        return True

    def scroll(self, dx, dy):
        self.shop.scroll(dy < 0)
        return True

    def click_key(self, keycode):
        self.keys.append(keycode)
        self.shop.back()
        return True


# 按钮在假的画面里没有画出来：{节点: 按钮的范围}
SEEN = {
    '__ForgePayTitle': [307, 266, 205, 40],
    '__ForgePayButton': [759, 406, 20, 20],
    '__RecallPayTitle': [51, 0, 77, 36],
    '__RecallPayButton': [1160, 594, 20, 20],
    '__SourcePayTitle': [1024, 72, 180, 34],
    '__SourcePayButton': [1100, 675, 20, 20],
}
MISSING = {'recognition': {'type': 'OCR', 'param': {'roi': [0, 0, 60, 60], 'expected': ['没有这个字']}}}


class SpendPipelineTest(unittest.TestCase):
    def run_task(self, page, entry, start, *cases, attach=None, tamper=None, saved=None):
        anticheat.tripped.clear()
        desk.bench.__init__()
        unlock.DESK.start(None)
        screen.look.key = None
        game, said, override = Hands(page), [], {}
        with open(check.ASSETS / 'tasks' / 'Inventory.json', encoding='utf-8') as f:
            options = json.load(f)['option']

        def add(changes):
            for node, what in changes.items():
                mine = override.setdefault(node, {})
                mine['attach'] = {**mine.get('attach', {}), **what.get('attach', {})}
                mine.update({k: v for k, v in what.items() if k != 'attach'})

        for option, case in cases:
            add(next(c for c in options[option]['cases'] if c['name'] == case).get('pipeline_override', {}))
        add({start: {'attach': attach or {}}})
        for name in check.load([])[0]:
            if name.startswith(('Forge', 'Unlock')):
                override.setdefault(name, {}).update(post_delay=0, rate_limit=0, timeout=4000 if not tamper else 1200)
        for node, roi in SEEN.items():
            override[node] = {'recognition': {'type': 'DirectHit', 'param': {'roi': roi}}}
        if tamper:
            override[tamper] = MISSING
        override['InForge'] = override['InLoadout'] = {'recognition': {'type': 'DirectHit'}}
        for node in ('ForgeMakeFinish', 'UnlockFinish'):
            override[node].update(next=[])
        resource, tasker = Resource(), Tasker()
        resource.post_bundle(str(check.BASE)).wait()
        tell = lambda context, text, **_: said.append(text)
        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', lambda context: NS(read=lambda img, *_: list(game.shown.items))),
            patch.object(desk, 'enlarged', lambda context, image, region: F.text(game.shown, region)),
            patch.object(collect, 'enlarged', lambda context, image, *regions: ''.join(F.text(game.shown, r) for r in regions)),
            patch.object(desk, 'say', tell),
            patch.object(unlock, 'say', tell),
            patch.object(screen, 'say', tell),
        ):
            path = os.path.join(data, 'inventory', 'inventory.json')
            if saved:
                os.makedirs(os.path.dirname(path))
                with open(path, 'w', encoding='utf-8') as f:
                    json.dump({'version': 1, **saved}, f)
            custom.register(resource, data)
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            job = tasker.post_task(entry, override).wait()
            self.saved = {}
            if os.path.exists(path):
                with open(path, encoding='utf-8') as f:
                    self.saved = json.load(f)
        self.said, self.keys = '\n'.join(said), game.keys
        return job.succeeded

    def forge(self, page, *cases, **options):
        return self.run_task(page, 'ForgeMakeMain', 'ForgeMakeStart', *cases, **options)

    def unlock(self, page, *cases, kinds=('追忆', '溯源'), **options):
        return self.run_task(page, 'UnlockMain', 'UnlockStart', *cases, *(('UnlockKinds', k) for k in kinds), **options)

    def test_forging(self):
        page = Smithy(shelf(三角缪斯={'owned': 0}, 未来之鸽={'owned': 0}), bombs=9)
        recipe = {'name': '三角缪斯', 'plans': 1, 'owned': 0, 'ready': True, 'costs': []}
        saved = {'weapon_recipes': {'read_at': 1, 'items': [recipe]}}
        self.assertTrue(self.forge(page, ('ForgeMakeMode', '直接铸造'), saved=saved), self.said)
        self.assertEqual((page.making, self.keys), (['三角缪斯', '未来之鸽'], []))
        self.assertIn('共开始铸造 2 把武器：三角缪斯、未来之鸽', self.said)
        self.assertEqual(self.saved['weapon_recipes']['items'], [{**recipe, 'plans': 0, 'ready': None, 'making': True}])

    def test_forging_is_rehearsed_by_default(self):
        page = Smithy(shelf(三角缪斯={'owned': 0}, 未来之鸽={'owned': 0}))
        self.assertTrue(self.forge(page), self.said)
        self.assertEqual((page.making, page.cancelled), ([], 2))
        self.assertIn('可以铸造：三角缪斯、未来之鸽。当前铸造方式为「只列出计划」，未铸造', self.said)
        self.assertIn('无法判断能否同时铸造', self.said)

    def test_named_weapons(self):
        page = Smithy(shelf(), bombs=9)
        cases = ('ForgeMakeMode', '直接铸造'), ('ForgeMakeTarget', '指定名称')
        self.assertTrue(self.forge(page, *cases, attach={'名称': '孤雏的羽迹'}), self.said)
        self.assertEqual(page.making, ['孤雏的羽迹'])
        self.assertFalse(self.forge(Smithy(shelf()), *cases))
        self.assertIn('填写武器的名称', self.said)

    def test_nothing_is_forged_unless_every_check_agrees(self):
        for node in ('__ForgePayTitle', '__ForgePayButton'):
            page = Smithy(shelf(三角缪斯={'owned': 0}))
            self.assertFalse(self.forge(page, ('ForgeMakeMode', '直接铸造'), tamper=node))
            self.assertEqual(page.making, [])

    def test_unlocking(self):
        page = Loadout(*people())
        items = [{'kind': '角色', 'name': n, 'owned': o, 'level': v} for n, o, v in (('苏乙', False, 0), ('海尔法', True, 5))]
        saved = {'roster': {'read_at': 1, 'items': items}}
        self.assertTrue(self.unlock(page, ('UnlockMode', '直接解锁'), saved=saved), self.said)
        self.assertEqual(page.log, [('海尔法', 6), ('玛尔洁', 2), ('玛尔洁', 3), ('苏乙', 'recall')])
        self.assertIn('共解锁角色 1 个：苏乙', self.said)
        self.assertIn('共解锁溯源 3 个：海尔法（第六根源）、玛尔洁（第二根源、第三根源）', self.said)
        self.assertEqual([(i['owned'], i['level']) for i in self.saved['roster']['items']], [(True, 0), (True, 6)])
        self.assertEqual(set(self.keys), {27})

    def test_unlocking_is_rehearsed_by_default(self):
        page = Loadout(*people())
        self.assertTrue(self.unlock(page), self.said)
        self.assertEqual(page.log, [])
        self.assertIn('可以解锁角色 1 个：苏乙', self.said)

    def test_nothing_is_unlocked_unless_every_check_agrees(self):
        for node in ('__RecallPayTitle', '__RecallPayButton', '__SourcePayTitle', '__SourcePayButton'):
            page, kind = Loadout(*people()), '追忆' if 'Recall' in node else '溯源'
            self.assertFalse(self.unlock(page, ('UnlockMode', '直接解锁'), kinds=[kind], tamper=node))
            self.assertEqual(page.log, [])


class SpendingRuleTest(unittest.TestCase):
    """tools/check.py 能发现绕过核对的改法。"""

    def problems(self, change):
        nodes, where = check.load([])
        change(nodes)
        found = []
        check.check_spending(nodes, where, found)
        return found

    def test_the_rule(self):
        self.assertEqual(self.problems(lambda nodes: None), [])

        def enable(nodes):
            nodes['ForgePay']['enabled'] = True

        def shortcut(nodes):
            nodes['UnlockLeave']['next'] = ['SourcePay']

        def skip(nodes):
            nodes['RecallPay']['recognition']['param']['all_of'] = ['__RecallPayButton']

        def borrow(nodes):
            nodes['UnlockLeave']['recognition'] = {'type': 'And', 'param': {'all_of': ['__SourcePayButton']}}

        def hurry(nodes):
            nodes['UnlockLeave']['recognition'] = {'type': 'OCR', 'param': {'expected': ['加速铸造']}}

        def step(nodes):
            nodes['ForgeMakeClose']['recognition']['param']['custom_recognition_param']['is'] = 'pay'

        def seventh(nodes):
            nodes['__SourcePayTitle']['recognition']['param']['expected'] = ['根源']

        def press(nodes):
            nodes['__SourcePayButton']['action'] = {'type': 'Click'}

        def link(nodes):
            nodes['UnlockLeave']['next'] = ['__SourcePayButton']

        def either(nodes):
            nodes['UnlockLeave']['recognition'] = {'type': 'Or', 'param': {'any_of': ['__SourcePayButton']}}

        for change in (enable, shortcut, skip, borrow, hurry, step, seventh, press, link, either):
            self.assertTrue(self.problems(change), change.__name__)


if __name__ == '__main__':
    unittest.main()
