# 解锁角色和溯源的流水线，画面是 test_unlock.py 里假的整备页
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402

from tests.spending import SpendCase  # noqa: E402
from tests.telling import Reports  # noqa: E402
from tests.test_unlock import Loadout, people  # noqa: E402


class UnlockPipelineTest(SpendCase):
    def unlock(self, page, *cases, kinds=('追忆', '溯源'), **options):
        return self.run_task(page, 'UnlockMain', 'UnlockStart', *cases, *(('UnlockKinds', k) for k in kinds), **options)

    def setUp(self):
        self.told = Reports(self)

    def test_unlocking_nothing_is_told_apart(self):
        page = Loadout(*people())
        self.assertTrue(self.unlock(page), self.said)
        self.assertEqual(self.told.clear(), ['plan'])
        for expected in ([], ['nothing']):
            self.assertTrue(self.unlock(page, ('UnlockMode', '直接解锁')), self.said)
            self.assertEqual(self.told.clear(), expected)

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
