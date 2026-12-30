# 解锁角色和溯源的流水线，画面是 test_unlock.py 里假的整备页
import unittest

from tests.spending import SpendCase, anticheat
from tests.telling import Reports
from tests.test_unlock import Loadout, people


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
        for each in ('已解锁角色「苏乙」', '已解锁「海尔法」的第六根源', '已解锁「玛尔洁」的第二根源', '已解锁「玛尔洁」的第三根源'):
            self.assertIn(each, self.said.splitlines())
        self.assertIn('共解锁角色 1 个：苏乙', self.said)
        self.assertIn('共解锁溯源 3 个：海尔法（第六根源）、玛尔洁（第二根源、第三根源）', self.said)
        self.assertEqual([(i['owned'], i['level']) for i in self.saved['roster']['items']], [(True, 0), (True, 6)])
        self.assertEqual(set(self.keys), {27})

    def test_unlocking_is_rehearsed_by_default(self):
        page = Loadout(*people())
        self.assertTrue(self.unlock(page), self.said)
        self.assertEqual(page.log, [])
        self.assertIn('可以解锁角色 1 个：苏乙', self.said)

    def test_a_click_without_an_answer_is_not_repeated(self):
        for kind, who in (('追忆', '苏乙'), ('溯源', '海尔法')):
            page, clicks = Loadout(*people()), []
            page.dead, click = True, page.click
            # 「追忆」和「解锁」都在右下角
            page.click = lambda x, y, click=click, clicks=clicks: (clicks.append((x, y)) if x > 0.74 and y > 0.8 else None, click(x, y))
            with self.subTest(kind):
                self.assertFalse(self.unlock(page, ('UnlockMode', '直接解锁'), kinds=[kind]))
                self.assertEqual((page.log, len(clicks), self.told.clear()), ([], 1, []))
                self.assertIn(f'点击解锁「{who}」后没有看到结果。任务已停止', self.said)

    def test_an_anti_cheat_message_stops_before_paying(self):
        self.addCleanup(anticheat.tripped.clear)
        for kind in ('追忆', '溯源'):
            page = Loadout(*people())
            ready = {'追忆': lambda page=page: page.person.name == '苏乙', '溯源': lambda page=page: page.panel == 6}[kind]
            with self.subTest(kind):
                self.assertFalse(self.unlock(page, ('UnlockMode', '直接解锁'), kinds=[kind], alarm=ready))
                self.assertEqual((page.log, self.after, self.locked), ([], [], True))
                self.assertIn('已停止并锁定所有任务', self.said)

    def test_nothing_is_unlocked_unless_every_check_agrees(self):
        for node in ('__RecallPayTitle', '__RecallPayButton', '__SourcePayTitle', '__SourcePayButton'):
            page, kind = Loadout(*people()), '追忆' if 'Recall' in node else '溯源'
            self.assertFalse(self.unlock(page, ('UnlockMode', '直接解锁'), kinds=[kind], tamper=node))
            self.assertEqual((page.log, page.person.name, page.panel), ([], *(('苏乙', None) if kind == '追忆' else ('海尔法', 6))))


if __name__ == '__main__':
    unittest.main()
