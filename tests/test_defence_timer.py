# 扼守：开局走到防守点，走不到时复位再走一次，还不行才放弃；波次数字变了或者进了下一轮都重新计时
import glob
import json
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import numpy as np

from src.run.defence import Defence
from src.run.kit import Kit
from src.walk import routes
from src.walk.marker_walk import MarkerWalk
from tests.support.kit import Dev, FakeKit, Skills


def alone(test):
    """路线只读写测试自己的文件夹，返回这个文件夹。"""
    folder = tempfile.TemporaryDirectory()
    test.addCleanup(folder.cleanup)
    library = routes.RouteLibrary
    patched = patch.object(routes, 'RouteLibrary', lambda: library(None, folder.name))
    patched.start()
    test.addCleanup(patched.stop)
    return folder.name


class TestDefenceTimer(unittest.TestCase):
    def setUp(self):
        alone(self)
        self.now = 0

    def start(self, *waves):
        self.kit = FakeKit(settings={'超时时间': 90}, clock=lambda: self.now, waves=waves)
        self.d = Defence(self.kit)
        self.assertTrue(self.d.tick())

    def test_rounds_with_the_same_wave_number_do_not_time_out(self):
        # 保护目标的扼守每轮都是 0/1
        self.start(0)
        for _ in range(7):
            self.now += 60
            self.d.next_round()
            self.assertTrue(self.d.tick())
        self.assertFalse(self.kit.mission.gave_up)

    def test_waves_that_keep_coming_do_not_time_out(self):
        self.start(0, 1, 2, 3)
        for _ in range(3):
            self.now += 60
            self.assertTrue(self.d.tick(), self.now)
        self.assertFalse(self.kit.mission.gave_up)

    def test_a_wave_stuck_in_one_round_still_times_out(self):
        for wave in (0, -1):
            with self.subTest(wave):
                self.now = 0
                self.start(wave)
                self.now += 89
                self.assertTrue(self.d.tick())
                self.now += 1
                self.assertFalse(self.d.tick())
                self.assertIn(('stuck', '波次超时，放弃这一局'), self.kit.checkpoints)
                self.assertTrue(self.kit.mission.gave_up)

    def test_a_wave_past_half_the_timeout_is_recorded_once(self):
        self.start(0)
        self.now += 44
        self.d.tick()
        self.assertEqual(self.kit.checkpoints, [])
        self.now += 1
        self.d.tick()
        self.now += 10
        self.d.tick()
        self.assertEqual(self.kit.checkpoints, [('wave-slow', '波次 0 已有 45 秒未变化')])

    def test_each_round_gets_its_own_record_of_a_slow_wave(self):
        self.start(0)
        self.now += 45
        self.d.tick()
        self.d.next_round()
        self.now += 50
        self.d.tick()
        self.assertEqual(len(self.kit.checkpoints), 2)

    def test_skills_are_cast_only_in_a_fight(self):
        self.start(0, 0, -1)
        self.d.tick()
        self.assertEqual(self.kit.skills.ticks, 2)
        self.d.tick()
        self.assertEqual(self.kit.skills.ticks, 2)


# 出生时的画面，路线靠它认出是同一个出生点
SPAWN = np.repeat(np.arange(160, dtype=np.uint8)[None, :, None], 90, 0).repeat(3, 2)


class Field(Dev):
    """出生点离防守点 30 米，按住前进时每秒走 6 米。进了防守范围波次就开始，标记消失。

    fight_at 是防守范围有多大，wall 是走到离防守点多远会被挡住。reset_to 是复位以后离防守点多远，None 是复位不了。
    """

    def __init__(self, fight_at=7, wall=None, reset_to=None, marker=True):
        super().__init__()
        self.fight_at, self.wall, self.reset_to, self.marker = fight_at, wall, reset_to, marker
        self.down, self.resets, self.gave_up, self.logs = set(), 0, 0, []
        self.spawn()

    def spawn(self):
        self.metres, self.fighting = 30, False

    def sleep(self, seconds):
        self.now += seconds
        if 'w' in self.down:
            self.metres = max(self.metres - 6 * seconds, self.wall or 0)
        self.fighting = self.fighting or self.metres <= self.fight_at

    def frame(self):
        self.sleep(0.1)
        return SPAWN

    def find(self, img, label, region=None, threshold=None):
        return label == 'lv_text'

    def line(self, img, threshold=0.6):
        return '保护目标波次0/1' if self.fighting else ''

    def look(self, walker):
        walker.last_y = 0.3
        return (0.0, round(self.metres)) if self.marker and not self.fighting else None

    def turn(self, dx, dy):
        pass

    def key_down(self, name):
        self.down.add(name)

    def key_up(self, name):
        self.down.discard(name)

    def log(self, msg):
        self.logs.append(msg)

    def reset_position(self):
        self.resets += 1
        if self.reset_to is None:
            return False
        self.metres = self.reset_to
        # 复位点在挡路的东西另一边
        self.wall = None if self.wall and self.reset_to < self.wall else self.wall
        self.sleep(1)
        return True

    def give_up(self):
        self.gave_up += 1


class TestTakingPosition(unittest.TestCase):
    def setUp(self):
        self.folder = alone(self)

    def play(self, **field):
        self.field, self.notes = Field(**field), []
        clock = lambda: self.field.now
        kit = Kit(
            self.field,
            self.field,
            Skills(),
            {'dodge': 'lshift', 'interact': 'f'},
            {'超时时间': 90},
            clock,
            self.field.log,
            lambda slug, text: self.notes.append((slug, text)),
        )
        for patched in (
            patch.object(MarkerWalk, 'find', lambda walker, frame: self.field.look(walker)),
            patch.object(routes, 'time', NS(time=clock, strftime=lambda form: f'learned_{self.field.now:.0f}')),
        ):
            patched.start()
            self.addCleanup(patched.stop)
        self.defence = Defence(kit)
        return self.defence.begin()

    def learned(self):
        found = []
        for path in sorted(glob.glob(self.folder + '/*.json')):
            with open(path, encoding='utf-8') as f:
                found.append(json.load(f))
        return found

    def test_walks_until_the_fight_starts(self):
        self.assertTrue(self.play())
        self.assertTrue(self.field.fighting)
        self.assertEqual((self.field.resets, self.field.gave_up, self.field.down), (0, 0, set()))

    def test_a_small_defence_area_is_walked_into(self):
        self.assertTrue(self.play(fight_at=3))
        self.assertEqual((self.field.resets, self.field.gave_up), (0, 0))

    def test_the_way_found_is_played_back_the_next_time(self):
        self.play()
        self.assertEqual([step.get('down') for step in self.learned()[0]['steps'][:2]], ['w', 'lshift'])
        self.field.spawn()
        # 照着录下的走，路上不再看标记
        with patch.object(MarkerWalk, 'run', side_effect=AssertionError('又按标记走了一次')):
            self.assertTrue(self.defence.begin())
        self.assertTrue(self.field.fighting)
        self.assertEqual((len(self.learned()), self.field.resets), (1, 0))

    def test_a_way_that_no_longer_works_is_not_played_back_again(self):
        self.play()
        self.field.spawn()
        self.field.wall, self.field.reset_to = 20, 5
        self.assertTrue(self.defence.begin())
        self.assertEqual(self.field.resets, 1)
        self.field.spawn()
        with patch.object(routes, 'play', side_effect=AssertionError('又照着走了一次')):
            self.assertTrue(self.defence.begin())
        self.assertEqual((len(self.learned()), self.field.resets), (1, 1))

    def test_a_blocked_way_starts_again_from_the_reset_point(self):
        for reset_to in (5, 15):
            with self.subTest(reset_to):
                self.assertTrue(self.play(wall=20, reset_to=reset_to))
                self.assertTrue(self.field.fighting)
                self.assertEqual((self.field.resets, self.field.gave_up), (1, 0))

    def test_without_a_marker_the_reset_point_is_tried(self):
        self.assertTrue(self.play(marker=False, reset_to=5))
        self.assertEqual((self.field.resets, self.field.gave_up), (1, 0))

    def test_a_fight_that_never_starts_is_given_up_once(self):
        # 复位以后还是走不到；没有标记可以跟；复位不了
        for field in ({'wall': 20, 'reset_to': 25}, {'marker': False, 'reset_to': 25}, {'wall': 20}):
            with self.subTest(field):
                self.assertFalse(self.play(**field))
                self.assertFalse(self.field.fighting)
                self.assertEqual((self.field.resets, self.field.gave_up, self.field.down), (1, 1, set()))
                self.assertEqual(self.notes, [('stuck', '角色复位后战斗仍未开始，放弃本局')])
                self.assertEqual(self.learned(), [])
                self.assertLess(self.field.now, 120)

    def test_every_run_has_the_whole_time_for_its_first_wave(self):
        self.play()
        self.assertTrue(self.defence.tick())
        self.field.now += 85
        self.field.spawn()
        self.assertTrue(self.defence.begin())
        self.assertTrue(self.defence.tick())
        self.assertEqual(self.field.gave_up, 0)


if __name__ == '__main__':
    unittest.main()
