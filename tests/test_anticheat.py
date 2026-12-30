# 反作弊报错在任何时候出现都要停下，之后一个输入都不能再发
import unittest
from unittest.mock import Mock

import numpy as np

from src.device import anticheat, maa
from src.device.anticheat import AntiCheat, check, found
from src.nav import Nav, World
from src.run import loop as L
from src.run import observe as O
from tests.test_maa_device import Controller
from tests.test_run_loop import FakeNav
from tests.test_run_loop import FakeTask as LoopTask


def item(text, x=0.5, y=0.5):
    return {'t': text, 'x': x, 'y': y}


class TestCheck(unittest.TestCase):
    def test_texts_the_ocr_ran_together_or_split(self):
        self.assertTrue(found(['the game Security', 'Component was running']))
        self.assertTrue(found(['gamesecuritycomponent']))
        self.assertFalse(found(['网络连接失败', '重试']))

    def test_only_the_middle_of_the_screen_counts(self):
        self.addCleanup(anticheat.tripped.clear)
        for x, y in ((0.1, 0.5), (0.9, 0.5), (0.5, 0.1), (0.5, 0.9)):
            check([item('这游戏有反作弊吗', x, y)])
        self.assertFalse(anticheat.tripped.is_set())
        for x, y in ((0.25, 0.5), (0.75, 0.5), (0.5, 0.25), (0.5, 0.75)):
            with self.subTest(x=x, y=y), self.assertRaises(AntiCheat):
                check([item('反作弊', x, y)])
        self.assertTrue(anticheat.tripped.is_set())


class TestDevice(unittest.TestCase):
    def setUp(self):
        self.addCleanup(anticheat.tripped.clear)
        self.now, self.reads, self.shown = 0.0, 0, []
        self.controller = Controller(np.zeros((720, 1280, 3), np.uint8))
        self.dev = maa.MaaDevice(self.controller, Mock(), self, Mock(), sleep=lambda s: None, clock=lambda: self.now)

    def read(self, *args):
        self.reads += 1
        return self.shown

    def test_navigation_sends_nothing(self):
        self.shown = [item('错误代码 1-1812-4331003')]
        with self.assertRaises(AntiCheat):
            Nav(self.dev).go(World())
        self.assertEqual(self.controller.sent, [])

    def test_held_keys_can_still_be_released(self):
        self.shown = [item('4331003')]
        self.dev.key_up('w')
        self.assertEqual([s[0] for s in self.controller.sent], ['key_up'])

    def test_fighting_looks_again_only_every_few_seconds(self):
        self.dev.key('e')
        self.dev.key('e')
        self.assertEqual(self.reads, 1)
        self.shown, self.now = [item('4331003')], maa.GUARD_EVERY
        with self.assertRaises(AntiCheat):
            self.dev.key('e')


class TestRunLoop(unittest.TestCase):
    def test_the_loop_does_not_retry(self):
        class Nav(FakeNav):
            def go(self, target):
                super().go(target)
                raise AntiCheat(['4331003'])

        task, nav = LoopTask(), Nav('扼守/无尽')
        loop = L.RunLoop(
            nav, L.Job('target'), observer=O.Observer(task, lambda dev: O.START), mission=task, skills=task, keys={}, settings={}
        )
        loop.enter_with_retries = lambda: None
        loop.on_start = lambda now: nav.go('target')
        with self.assertRaises(AntiCheat):
            loop.run()
        self.assertEqual(len(nav.calls), 1)


if __name__ == '__main__':
    unittest.main()
