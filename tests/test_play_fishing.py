# 溜鱼：从画面上认出进度条和鱼，让进度条跟住鱼，任何情况下都松开空格
import json
import unittest
from pathlib import Path

import cv2
import numpy as np

from src.device.base import Device
from src.play.fishing import GONE, TRACK, find_bar, reel_in

X0, X1 = round(TRACK[0] * 1280), round(TRACK[2] * 1280)
Y0, Y1 = round(TRACK[1] * 720), round(TRACK[3] * 720)


def screen(bar=None, fish=None):
    """bar 是进度条的上下边，fish 是鱼的中心，都从竖条顶上算起。"""
    img = np.full((720, 1280, 3), 60, np.uint8)
    if bar:
        cv2.rectangle(img, (X0 + 4, Y0 + bar[0]), (X0 + 18, Y0 + bar[1]), (255, 255, 255), -1)
    if fish is not None:
        middle = (X0 + 11, Y0 + round(fish))
        inside = bar and bar[0] < fish < bar[1]
        cv2.ellipse(img, middle, (5, 5), 0, 0, 360, (60, 60, 60) if inside else (255, 255, 255), -1)
    return img


class Pond(Device):
    """按住空格时进度条上升，松开时下降。path 给出每一刻鱼在哪，没有鱼时进度条也收起来。"""

    STEP = 1 / 30

    def __init__(self, path, speed=120, hidden=lambda now: False):
        self.now, self.held = 0.0, []
        self.path, self.speed, self.hidden = path, speed, hidden
        self.top, self.down, self.distance = 150.0, False, []

    def frame(self):
        self.now += self.STEP
        fish = self.path(self.now)
        self.top += (-1 if self.down else 1) * self.speed * self.STEP
        self.top = min(max(self.top, 2), 200)
        if fish is None:
            return screen()
        self.distance.append(abs(fish - (self.top + 30)))
        return screen((round(self.top), round(self.top) + 60), None if self.hidden(self.now) else fish)

    def key_down(self, name):
        self.held.append(('down', name))
        self.down = True

    def key_up(self, name):
        self.held.append(('up', name))
        self.down = False


class FindBarTest(unittest.TestCase):
    def test_nothing_on_an_empty_track(self):
        self.assertIsNone(find_bar(screen()))
        self.assertIsNone(find_bar(screen(fish=100)))

    def test_bar_and_fish_apart(self):
        for fish in (30, 220):
            bar = find_bar(screen((90, 150), fish))
            self.assertEqual((bar.top, bar.bottom), (90, 151))
            self.assertAlmostEqual(bar.fish, fish, delta=1.5)
            self.assertAlmostEqual(bar.middle, 120, delta=1)

    def test_fish_inside_the_bar(self):
        bar = find_bar(screen((90, 150), 105))
        self.assertAlmostEqual(bar.fish, 105, delta=1.5)
        self.assertEqual((bar.top, bar.bottom), (90, 151))

    def test_a_small_fish_is_seen_and_the_ornaments_of_the_bar_are_not(self):
        img = screen((90, 150))
        cv2.rectangle(img, (X0 + 8, Y0 + 40), (X0 + 12, Y0 + 47), (255,) * 3, -1)
        self.assertAlmostEqual(find_bar(img).fish, 43.5, delta=1.5)
        img = screen((90, 150))
        cv2.rectangle(img, (X0 + 8, Y0 + 40), (X0 + 12, Y0 + 45), (255,) * 3, -1)
        self.assertIsNone(find_bar(img).fish)

    def test_a_bar_without_a_readable_fish(self):
        self.assertIsNone(find_bar(screen((90, 150))).fish)


class ReelInTest(unittest.TestCase):
    def test_the_bar_follows_a_moving_fish(self):
        pond = Pond(lambda now: 130 + 70 * np.sin(now) if now < 12 else None)
        self.assertTrue(reel_in(pond, clock=lambda: pond.now))
        self.assertAlmostEqual(pond.now, 12 + GONE, delta=0.2)
        self.assertLess(np.mean(pond.distance[60:]), 30)
        self.assertFalse(pond.down)

    def test_the_last_side_is_kept_when_the_fish_merges_with_the_bar(self):
        for fish, down in ((20, True), (240, False)):
            pond = Pond(lambda now, fish=fish: fish, speed=0, hidden=lambda now: now > 0.2)
            pond.top = 100.0
            reel_in(pond, longest=0.5, clock=lambda pond=pond: pond.now)
            self.assertEqual(('down', 'space') in pond.held, down)

    def test_space_stays_as_it_is_while_the_fish_is_well_inside_the_bar(self):
        # 进度条不动，在 100 到 160；鱼先在上面，再到中间，最后到下面
        pond = Pond(lambda now: 20 if now < 1 else 130 if now < 2 else 240, speed=0)
        pond.top = 100.0
        changes = []
        pond.key_down = lambda name: changes.append(('down', pond.now))
        pond.key_up = lambda name: changes.append(('up', pond.now))
        reel_in(pond, longest=3, clock=lambda: pond.now)
        self.assertEqual([what for what, _ in changes], ['down', 'up'])
        self.assertAlmostEqual(changes[1][1], 2, delta=0.1)

    def test_a_short_blink_does_not_end_it(self):
        pond = Pond(lambda now: None if 3 < now < 3 + GONE - 0.5 or now > 8 else 130)
        self.assertTrue(reel_in(pond, clock=lambda: pond.now))
        self.assertGreater(pond.now, 8)

    def test_a_fight_that_never_ends_times_out(self):
        pond = Pond(lambda now: 10)
        self.assertFalse(reel_in(pond, longest=5, clock=lambda: pond.now))
        self.assertEqual(pond.held[-1], ('up', 'space'))

    def test_space_is_released_when_anything_goes_wrong(self):
        class Broken(Pond):
            def key_down(self, name):
                super().key_down(name)
                raise KeyboardInterrupt

        pond = Broken(lambda now: 10)
        with self.assertRaises(KeyboardInterrupt):
            reel_in(pond, clock=lambda: pond.now)
        self.assertEqual(pond.held, [('down', 'space'), ('up', 'space')])


class PromptTest(unittest.TestCase):
    def test_the_prompt_is_read_alone_or_above_another_but_never_below(self):
        root = Path(__file__).parents[1] / 'assets/resource/base/pipeline/Play/Fishing.json'
        nodes = json.loads(root.read_text(encoding='utf-8'))
        _, top, _, height = nodes['FishingSpot']['recognition']['param']['roi']
        # 一行字高 16，F 只对第一行有效
        for middle, inside in ((339, True), (359, True), (381, False)):
            with self.subTest(middle):
                self.assertEqual(top <= middle - 8 and middle + 8 <= top + height, inside)


if __name__ == '__main__':
    unittest.main()
