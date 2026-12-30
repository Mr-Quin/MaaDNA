# 沉浸式戏剧和狩月人的一局：走位、开战、只在战斗中放技能、切换试炼
import os
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from src.device.base import Device, Screen
from src.device.maa import GUARD_EVERY
from src.device.recognise import Templates
from src.play import level, moon_hunter, theatre
from src.play.level import MARKER, NO_COMBAT, STOP_CASTING, is_red, walk
from src.play.moon_hunter import MoonHunter
from src.play.theatre import FORWARD, RESET, Theatre, Trials
from src.run.job import Failed
from src.run.mission import MissionStuck
from src.walk.marker_walk import MarkerWalk
from tests.support.still import IMAGES, shot, words

KEYS = {'interact': 'g', 'dodge': 'rshift'}
TEMPLATES = Templates()


OPEN_MENU = {level.MENU_TEXT: ['继续游戏', '设置', '重新开始', '退出并结算']}


class Game(Device):
    """时间只在 sleep 里走。red 和 labels 是 [(从第几秒起, 值)]，按时间给出菱形红不红、画面上有哪些图标。"""

    def __init__(self, red=((0, True),), labels=((0, ()),), trials=((0, ''),), texts=((0, {}),)):
        self.now = 0.0
        self.red, self.labels, self.trials, self.texts = red, labels, trials, texts
        self.events, self.logs = [], []

    def at(self, plan):
        return [value for since, value in plan if since <= self.now][-1]

    def frame(self):
        img = np.zeros((720, 1280, 3), np.uint8)
        if self.at(self.red):
            img[:] = (58, 47, 204)
        return img

    def find(self, img, label, region=None, threshold=None):
        return label in self.at(self.labels)

    def ocr(self, img, threshold=None):
        text = self.at(self.trials)
        return [{'t': text, 'x': 0.5, 'y': 0.5}] if text else []

    def ocr_region(self, scr, x0, y0, x1, y1, scale=2.0):
        box = (x0, y0, x1, y1)
        if box == theatre.TRIAL_TEXT:
            return self.ocr(None)
        return [{'t': t, 'x': (x0 + x1) / 2, 'y': (y0 + y1) / 2} for t in self.at(self.texts).get(box, ())]

    def sleep(self, seconds):
        self.now += seconds

    def key(self, name, hold=None):
        self.events.append(('key', name, round(self.now, 2)))
        self.sleep(hold or 0)

    def key_down(self, name):
        self.events.append(('down', name, round(self.now, 4)))

    def key_up(self, name):
        self.events.append(('up', name, round(self.now, 4)))

    def log(self, msg):
        self.logs.append(msg)

    def keys_pressed(self):
        return [name for kind, name, _ in self.events if kind == 'key']


class Skills:
    def __init__(self, dev):
        self.dev, self.at = dev, []

    def reset(self):
        pass

    def tick(self):
        self.at.append(self.dev.now)


PROMPTED = ((0, {theatre.PROMPT_BOX: ['F', '操作']}),)


def make(kind, dev, **more):
    skills = Skills(dev)
    return kind(dev, skills, KEYS, clock=lambda: dev.now, **more), skills


class ScreensTest(unittest.TestCase):
    def test_red_marker_means_fighting(self):
        for name, red in (
            ('theatre_start', False),
            ('theatre_fighting', True),
            ('theatre_fighting_layer2', True),
            ('theatre_esc_menu', False),
            ('theatre_result_win', False),
            ('theatre_result_fail', False),
            ('start_screen_3', False),
            ('syr_hud', False),
            ('syr_hud_fighting', True),
            ('syr_start', False),
            ('syr_result', False),
        ):
            self.assertEqual(is_red(shot(name)), red, name)

    def test_each_mark_is_only_on_its_own_screens(self):
        everything = [n[:-4] for n in os.listdir(IMAGES) if n.startswith(('theatre_', 'syr_', 'start_screen_3'))]
        for label, names in {
            'start_screen_start_btn_3': ['start_screen_3'],
            'theatre_win': ['theatre_result_win'],
            'theatre_fail': ['theatre_result_fail'],
            'theatre_retry': ['theatre_result_fail'],
            'syr_start_btn': ['syr_start'],
            'syr_hud_restart': ['syr_result'],
        }.items():
            self.assertEqual(sorted(n for n in everything if TEMPLATES.find(shot(n), label)), sorted(names), label)


class WalkTest(unittest.TestCase):
    def test_keys_go_down_and_up_on_the_recorded_times(self):
        dev = Game()
        walk(dev, moon_hunter.ROUTE, lambda: dev.now)
        self.assertAlmostEqual(dev.now, 5.2618, places=3)
        self.assertEqual(dev.events[0][:2], ('down', 'lalt'))
        self.assertEqual(dev.events[-1][:2], ('up', 'lalt'))
        self.assertEqual([e[:2] for e in dev.events[1:-1]], [('down' if down else 'up', key) for _, key, down in moon_hunter.ROUTE])
        # 走之前刚查过反作弊提示，走位中间不能再查一次
        self.assertLess(max(at for kind, _, at in dev.events if kind == 'down'), GUARD_EVERY)

    def test_slow_input_does_not_stretch_the_walk(self):
        dev = Game()
        slow = dev.key_down
        dev.key_down = lambda name: (slow(name), dev.sleep(0.05))
        walk(dev, moon_hunter.ROUTE, lambda: dev.now)
        self.assertAlmostEqual(dev.now, 5.2618 + 0.05, places=3)

    def test_everything_is_released_when_it_is_interrupted(self):
        dev = Game()

        def stop(seconds):
            dev.now += seconds
            if dev.now > 0.6:
                raise KeyboardInterrupt

        def key_up(name):
            Game.key_up(dev, name)
            if name == 'w':
                raise OSError

        dev.sleep, dev.key_up = stop, key_up
        with self.assertRaises(OSError):
            walk(dev, moon_hunter.ROUTE, lambda: dev.now)
        self.assertEqual([e[:2] for e in dev.events[-2:]], [('up', 'w'), ('up', 'lalt')])

    def test_the_moon_hunter_route_uses_the_dodge_key_of_the_game(self):
        names = {name for _, name, _ in make(MoonHunter, Game())[0].route()}
        self.assertEqual(names, {'w', 'd', 'rshift'})


class FightTest(unittest.TestCase):
    def fight(self, **plan):
        dev = Game(**plan)
        run, skills = make(MoonHunter, dev)
        return run.fight(), dev, skills

    def test_ends_on_the_result_screen(self):
        done, _, skills = self.fight(labels=((0, ()), (3, ('syr_hud_restart',))))
        self.assertTrue(done)
        self.assertLess(max(skills.at), 3)

    def test_a_blinking_marker_changes_nothing(self):
        _, _, skills = self.fight(red=((0, True), (1, False), (2, True)), labels=((0, ()), (4, ('syr_hud_restart',))))
        self.assertLess(max(b - a for a, b in zip(skills.at, skills.at[1:])), 0.5)

    def test_skills_stop_when_the_marker_stays_away_and_come_back_with_it(self):
        _, _, skills = self.fight(red=((0, True), (5, False), (15, True)), labels=((0, ()), (18, ('syr_hud_restart',))))
        self.assertFalse([t for t in skills.at if 5 + STOP_CASTING + 0.3 < t < 14.9])
        self.assertGreater(max(skills.at), 17)

    def test_no_skills_before_the_fight_starts(self):
        _, _, skills = self.fight(red=((0, False), (1.5, True)), labels=((0, ()), (3, ('syr_hud_restart',))))
        self.assertGreater(min(skills.at), 1.4)

    def test_starts_over_when_there_is_no_fight_for_long(self):
        done, dev, _ = self.fight(red=((0, True), (5, False)))
        self.assertFalse(done)
        self.assertAlmostEqual(dev.now, 5 + NO_COMBAT, delta=1)

    def test_closes_a_menu_the_player_opened(self):
        labels = ((0, ()), (4, ('syr_hud_restart',)))
        done, dev, _ = self.fight(labels=labels, texts=((0, {}), (2, OPEN_MENU), (2.8, {})))
        self.assertTrue(done)
        self.assertEqual(dev.keys_pressed(), ['esc'])

    def test_a_fight_never_lasts_forever(self):
        with patch.object(level, 'LONGEST', 120), self.assertRaises(Failed):
            self.fight()


class PlayTest(unittest.TestCase):
    def test_moon_hunter_walks_after_settling_and_reports_no_fight(self):
        dev = Game(red=((0, False),))
        run, skills = make(MoonHunter, dev)
        self.assertFalse(run.play())
        self.assertEqual(dev.events[0], ('down', 'lalt', level.SETTLE))
        self.assertEqual(skills.at, [])

    def test_theatre_presses_the_games_interact_key_until_the_fight_starts(self):
        dev = Game(red=((0, False), (4, True)), labels=((0, ()), (6, ('theatre_win',))), texts=PROMPTED)
        self.assertTrue(make(Theatre, dev)[0].play())
        self.assertEqual(set(dev.keys_pressed()), {'g'})
        self.assertGreater(len(dev.keys_pressed()), 1)

    def test_theatre_follows_the_marker_to_a_device_far_away(self):
        walked = []

        class Walker(MarkerWalk):
            def find(self, frame):
                return (0.0, 3 if walked else 42)

            def __init__(self, *args):
                super().__init__(*args)
                self.last_y = 0.3

            def run(self, seen, arrive):
                walked.append((seen, arrive))

        dev = Game(red=((0, False), (6, True)), labels=((0, ()), (9, ('theatre_win',))), texts=((0, {}), (2, PROMPTED[0][1])))
        with patch.object(theatre, 'MarkerWalk', Walker):
            self.assertTrue(make(Theatre, dev)[0].play())
        self.assertEqual(walked, [((0.0, 42), 5)])
        self.assertEqual(dev.keys_pressed()[0], 'w')
        self.assertIn('g', dev.keys_pressed())

    def test_theatre_never_interacts_without_the_prompt(self):
        dev = Game(red=((0, False),))
        with patch.object(MarkerWalk, 'find', lambda walker, frame: None):
            self.assertFalse(make(Theatre, dev)[0].play())
        self.assertEqual(set(dev.keys_pressed()), {'w'})

    def test_theatre_gives_up_when_the_device_starts_no_fight(self):
        dev = Game(red=((0, False),), texts=PROMPTED)
        run, skills = make(Theatre, dev)
        self.assertFalse(run.play())
        self.assertEqual((set(dev.keys_pressed()), skills.at), ({'g'}, []))
        self.assertLess(dev.now, 15)

    def test_theatre_fights_on_when_the_trial_is_already_running(self):
        dev = Game(labels=((0, ()), (12, ('theatre_win',))))
        self.assertTrue(make(Theatre, dev)[0].play())
        self.assertEqual(dev.keys_pressed(), [])

    def test_theatre_closes_a_menu_the_player_opened(self):
        dev = Game(labels=((0, ()), (5, ('theatre_win',))), texts=((0, {}), (2, OPEN_MENU), (3.5, {})))
        self.assertTrue(make(Theatre, dev)[0].fight())
        self.assertIn('esc', dev.keys_pressed())


class ResultTest(unittest.TestCase):
    def read(self, *lit, path='经典剧目/第3幕/勇者征程', missed=None):
        """lit 是左右两边第五颗星亮不亮，只有一边时给一个。missed 这一边的「第五试炼」没读出来。"""
        img = np.zeros((720, 1280, 3), np.uint8)
        items = [{'t': path, 'x': 0.722, 'y': 0.126}]
        for on, x, name in zip(lit, (0.748, 0.916), ('×勇者征程', '勇者归途')):
            items.append({'t': name, 'x': x - 0.01, 'y': 0.207})
            if missed != name[-2:]:
                items.append({'t': '第五试炼', 'x': x, 'y': 0.516})
            if on:
                cv2.circle(img, (round((x - theatre.STAR_LEFT) * 1280), round(0.516 * 720)), 12, (210,) * 3, -1)
        return theatre.result(Screen(img, items))

    def test_the_last_star_of_the_side_just_played_decides(self):
        self.assertIs(self.read(True, False), True)
        self.assertIs(self.read(False, True), False)
        self.assertIs(self.read(False, True, path='经典剧目/第3幕/勇者归途'), True)
        self.assertIs(self.read(True), True)

    def test_the_real_result_pages(self):
        for name, won in (('theatre_result_win', True), ('theatre_result_fail', False)):
            self.assertIs(theatre.result(Screen(shot(name), words(name))), won, name)

    def test_unreadable_pages_are_neither(self):
        self.assertIsNone(self.read())
        self.assertIsNone(self.read(True, False, path='经典剧目/第3幕'))
        self.assertIsNone(self.read(True, False, path='经典剧目/第3幕/勇者归途', missed='归途'))
        self.assertIsNone(self.read(True, False, missed='征程'))


class TrialsTest(unittest.TestCase):
    def feed(self, *seen):
        trials = Trials()
        return [trials.read(trial, at) for at, trial in enumerate(seen)], trials

    def test_the_first_one_is_not_a_switch(self):
        self.assertEqual(self.feed('一', '一', None, '一')[0], [False] * 4)

    def test_a_switch_needs_three_readings_and_misses_do_not_count(self):
        self.assertEqual(self.feed('一', '二', None, '二', None, '二', '二')[0], [False] * 5 + [True, False])

    def test_other_readings_in_between_start_the_count_again(self):
        self.assertFalse(any(self.feed('一', '二', '三', '二', '三', '二', '一', '二', '二')[0]))

    def test_the_last_trial_has_its_own_name(self):
        for text, trial in (('第四试炼', '四'), ('最终试炼', '五'), ('开启第一试炼', '一'), ('击败', None)):
            self.assertEqual(make(Theatre, Game(trials=((0, text),)))[0].trial(), trial)

    def test_one_wrong_reading_does_not_hold_the_skills_forever(self):
        _, trials = self.feed('一', '二')
        self.assertTrue(trials.pending(2))
        self.assertFalse(trials.pending(1 + theatre.PENDING + 1))


class SwitchTest(unittest.TestCase):
    def play(self, reset=None, red=((0, True), (10, False), (14, True)), won=30, **more):
        trials = ((0, '第一试炼'), (10, '开启第二试炼'), (14, '第二试炼'))
        dev = Game(red=red, labels=((0, ()), (won, ('theatre_win',))), trials=trials)
        run, skills = make(Theatre, dev, **more)
        with patch.object(theatre.Menu, 'reset_position', reset or (lambda menu: dev.events.append(('reset', '', dev.now)) or True)):
            self.assertTrue(run.fight())
        return dev, skills

    def test_waits_for_the_new_trial_before_moving(self):
        dev, skills = self.play(after_trial=RESET)
        self.assertEqual([e[:2] for e in dev.events], [('reset', ''), ('key', 'w')])
        self.assertGreater(dev.events[0][2], 14 + theatre.SWITCH_SETTLE)
        self.assertFalse([t for t in skills.at if 11.5 < t < dev.events[0][2]])
        self.assertGreater(max(skills.at), 25)

    def test_a_slow_reset_does_not_count_as_time_without_a_fight(self):
        # 复位花了半分多钟，回来时菱形正好闪灭
        slow = lambda menu: menu.dev.sleep(32) or True
        dev, _ = self.play(reset=slow, red=((0, True), (10, False), (14, True), (45, False), (49, True)), won=55)
        self.assertGreater(dev.now, 54)

    def test_forward_walks_the_given_time_or_not_at_all(self):
        self.assertEqual(self.play(after_trial=FORWARD, forward=3)[0].keys_pressed(), ['w'])
        self.assertEqual(self.play(after_trial=FORWARD, forward=0)[0].keys_pressed(), [])

    def test_does_not_touch_the_result_screen(self):
        dev, _ = self.play(red=((0, True), (10, False)), won=15)
        self.assertEqual(dev.events, [])

    def test_a_failed_reset_is_explained(self):
        def fail(menu):
            raise MissionStuck('无法打开设置界面')

        with self.assertRaisesRegex(Failed, '重置角色位置失败：无法打开设置界面'):
            self.play(reset=fail)

    def test_a_reset_that_never_gets_back_into_the_level_stops_the_run(self):
        with self.assertRaisesRegex(Failed, '重置角色位置失败'):
            self.play(reset=lambda menu: False)

    def test_the_menu_of_the_theatre_is_known_without_a_give_up_button(self):
        dev = Game(texts=((0, OPEN_MENU),))
        self.assertEqual(theatre.Menu(dev, {}).menu()['settings']['t'], '设置')
        dev.texts = ((0, {}),)
        self.assertIsNone(theatre.Menu(dev, {}).menu())


class MarkerTest(unittest.TestCase):
    def test_gold_is_not_red(self):
        img = np.zeros((720, 1280, 3), np.uint8)
        img[:] = (159, 241, 255)
        self.assertFalse(is_red(img, MARKER))


if __name__ == '__main__':
    unittest.main()
