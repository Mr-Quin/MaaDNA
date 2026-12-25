# 跟着标记走：被挡住时先跳，再往两边绕，还不行才放弃
import unittest
from unittest.mock import patch

import numpy as np

from src.walk.marker_walk import MarkerWalk


class Dev:
    def __init__(self):
        self.now, self.keys, self.said = 0, [], []

    def frame(self):
        self.now += 0.1
        return np.zeros((720, 1280, 3), np.uint8)

    def key(self, name, hold=None):
        self.keys.append(name)
        self.now += hold or 0

    def sleep(self, seconds):
        self.now += seconds

    def log(self, text):
        self.said.append(text)

    def key_down(self, name): ...
    def key_up(self, name): ...
    def snapshot(self, name, frame=None): ...


class BlockedTest(unittest.TestCase):
    def walk(self, metres):
        """metres(按过的键) 返回这时离目标多远。"""
        dev = Dev()
        walker = MarkerWalk(dev, 'lshift', lambda: dev.now)
        walker.find = lambda frame: (0, metres(dev.keys))
        return walker.run((0, 26)), dev, walker

    def test_jumps_then_goes_around_both_sides_then_gives_up(self):
        arrived, dev, _ = self.walk(lambda keys: 26)
        self.assertFalse(arrived)
        self.assertEqual(dev.keys, ['space', 'space', 'd', 'a'])
        self.assertIn('前进受阻', dev.said[-1])

    def test_forward_is_released_even_when_releasing_dodge_fails(self):
        released = []

        def key_up(self, name):
            released.append(name)
            if name == 'lshift':
                raise OSError

        with patch.object(Dev, 'key_up', key_up), self.assertRaises(OSError):
            self.walk(lambda keys: 1)
        self.assertEqual(released, ['lshift', 'w'])

    def test_going_around_can_get_there_and_is_part_of_the_recorded_route(self):
        arrived, dev, walker = self.walk(lambda keys: 5 if 'd' in keys else 26)
        self.assertTrue(arrived)
        self.assertEqual(dev.keys, ['space', 'space', 'd'])
        self.assertIn('d', [s.get('down') for s in walker.steps])


if __name__ == '__main__':
    unittest.main()
