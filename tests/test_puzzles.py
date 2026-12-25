# 迷宫和轮盘机关：迷宫路线对得上图案，轮盘在 720p 下认得出，认不清时不给答案
import itertools
import math
import os
import unittest

import cv2
import numpy as np

from src.device.recognise import ASSETS, Templates
from src.play import maze, roulette
from src.play.roulette import Wheel

# 图案左上角在 1920x1080 画面上的位置
PUZZLE_AT = (1189, 325)


class MazeTest(unittest.TestCase):
    def setUp(self):
        self.templates = Templates()

    def picture(self, name):
        file, (x, y, w, h) = self.templates.marks[name]
        x, y, w, h = (round(v) for v in (x, y, w, h))
        return cv2.imread(os.path.join(os.path.dirname(ASSETS), file))[y : y + h, x : x + w]

    def test_every_path_stays_inside_the_dark_corridor(self):
        for name in maze.CORNERS:
            with self.subTest(name):
                img, inside, total = self.picture(name).max(axis=2), 0, 0
                for (x0, y0), (x1, y1) in itertools.pairwise(maze.CORNERS[name]):
                    self.assertTrue(x0 == x1 or y0 == y1)
                    steps = max(abs(x1 - x0), abs(y1 - y0))
                    for n in range(steps):
                        x = round((x0 + (x1 - x0) * n / steps - PUZZLE_AT[0]) * 2)
                        y = round((y0 + (y1 - y0) * n / steps - PUZZLE_AT[1]) * 2)
                        total += 1
                        inside += 0 <= y < img.shape[0] and 0 <= x < img.shape[1] and img[y, x] < 40
                self.assertGreater(inside / total, 0.94)

    def test_every_puzzle_is_told_apart_at_720p(self):
        for name in maze.CORNERS:
            screen, img = np.zeros((2160, 3840, 3), np.uint8), self.picture(name)
            x, y = PUZZLE_AT[0] * 2, PUZZLE_AT[1] * 2
            screen[y : y + img.shape[0], x : x + img.shape[1]] = img
            small = cv2.resize(screen, (1280, 720), interpolation=cv2.INTER_AREA)
            found = maze.identify(lambda n: max((s for s, _ in self.templates.places(small, n, maze.PUZZLE_BOX, 0.1)), default=0))
            self.assertEqual(found, name)

    def test_nothing_like_a_puzzle(self):
        self.assertIsNone(maze.identify(lambda name: 0.6))


def draw(lit, arms=(), turned=0.0, height=720, gap=10, glow=0):
    """按 4K 画一个轮盘再缩小。turned 是领头触角的角度，arms 是各触角领先它几格。"""
    img = np.full((2160, 3840, 3), 30, np.uint8)
    middle, half, step = (2880, 1080), 2160 * roulette.HALF, 360 / len(lit)

    def arc(ratio, thick, angle, span, colour):
        # OpenCV 的角度从三点钟起顺时针
        r = round(half * ratio)
        cv2.ellipse(img, middle, (r, r), 180 + angle, -span / 2, span / 2, (colour,) * 3, round(half * thick))

    for n, on in enumerate(lit):
        arc(0.915, 0.12, n * step, step - gap, 90 if on else 245)
    for arm in arms:
        arc(0.71, 0.05, turned + arm * step, 12, 235)
    if glow:
        img = cv2.add(img, np.full_like(img, glow))
    return cv2.resize(img, (height * 16 // 9, height), interpolation=cv2.INTER_AREA)


class RouletteTest(unittest.TestCase):
    def test_reads_the_same_wheel_at_any_size(self):
        for lit in ((True, False, True, True, False, False), (False,) * 6, (True, False, True, True, False, True, True, False)):
            for arms, turned in (((0,), 17), ((0, 1), 200), ((0, 2), 340)):
                for height in (720, 1080, 1440, 2160):
                    with self.subTest(lit=lit, arms=arms, height=height):
                        self.assertEqual(roulette.read(draw(lit, arms, turned, height)), Wheel(lit, arms))

    def test_leading_arm_angle_at_720p(self):
        for turned in range(0, 360, 7):
            for arms in ((0,), (0, 1), (0, 2)):
                angle = roulette.arm_angles(draw((True,) * 6, arms, turned))[0]
                self.assertLess(abs((angle - turned + 180) % 360 - 180), 2)

    def test_no_answer_when_the_picture_does_not_add_up(self):
        lit = (True, False, True, True, False, False)
        self.assertIsNone(roulette.read(np.zeros((720, 1280, 3), np.uint8)))
        self.assertIsNone(roulette.read(draw(lit)))
        self.assertIsNone(roulette.read(draw(lit, (0, 1.5), 10)))
        self.assertIsNone(roulette.read(draw(lit, (0, 1), 10, gap=0)))
        self.assertIsNone(roulette.read(draw(lit, (0, 1), 10, glow=60)))

    def test_solution_lights_every_node(self):
        for arms in ((0,), (0, 1), (0, 2)):
            for lit in itertools.product((True, False), repeat=6):
                nodes, after = roulette.solve(Wheel(lit, arms)), list(lit)
                if nodes is None:
                    self.assertNotEqual(arms, (0,))
                    continue
                for node, arm in itertools.product(nodes, arms):
                    after[(node + arm) % 6] ^= True
                self.assertTrue(all(after), (lit, arms, nodes))

    def test_shortest_and_impossible(self):
        self.assertEqual(roulette.solve(Wheel((True,) * 6, (0, 1))), [])
        self.assertEqual(roulette.solve(Wheel((True, False, True, False, True, True), (0, 2))), [1])
        self.assertIsNone(roulette.solve(Wheel((False, True, True, True, True, True), (0, 1))))

    def test_aimed_only_close_to_a_wanted_node(self):
        wheel = Wheel((True,) * 6, (0,))
        self.assertEqual(roulette.aimed(357, wheel, [0, 2]), 0)
        self.assertEqual(roulette.aimed(124, wheel, [0, 2]), 2)
        for angle in (60, 113, 127, math.pi * 10):
            self.assertIsNone(roulette.aimed(angle, wheel, [0, 2]))


if __name__ == '__main__':
    unittest.main()
