# 小地图：认出是哪张扼守地图
import os
import unittest

import cv2
import numpy as np

from src.walk import minimap as M

NAMES = [f'defence_{n:02}' for n in range(1, 16)]


def spawn(name):
    """出生时的 2560×1440 画面：小地图的圆心在 (193, 200)，半径 144。"""
    frame = np.zeros((1440, 2560, 3), np.uint8)
    frame[56:344, 49:337] = cv2.resize(cv2.imread(os.path.join(M.MAPS_DIR, f'{name}.png')), (288, 288))
    return frame


class TestMinimap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = {name: spawn(name) for name in NAMES}

    def setUp(self):
        self.library = M.MapLibrary()

    def test_every_map_is_recognised(self):
        self.assertEqual(sorted(self.library.maps), NAMES)
        for name, frame in self.frames.items():
            with self.subTest(map=name):
                self.assertEqual(self.library.identify(frame)[0], name)

    def test_maps_are_told_apart_at_other_resolutions(self):
        for name, frame in self.frames.items():
            with self.subTest(map=name):
                small = cv2.resize(frame, (1600, 900), interpolation=cv2.INTER_AREA)
                self.assertEqual(self.library.identify(small)[0], name)

    def test_a_map_that_is_not_in_the_library_is_not_taken_for_another(self):
        for name, frame in self.frames.items():
            with self.subTest(map=name):
                library = M.MapLibrary()
                del library.maps[name]
                self.assertIsNone(library.identify(frame)[0])

    def test_an_empty_minimap_is_no_known_map(self):
        self.assertIsNone(self.library.identify(np.zeros((1440, 2560, 3), np.uint8))[0])


if __name__ == '__main__':
    unittest.main()
