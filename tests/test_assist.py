# 实时辅助：各项辅助什么时候动手，用户在操作或切走窗口时不动，按下的都会松开
import json
import os
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, p) for p in ('agent', 'tools', 'tests')]

import check  # noqa: E402
from custom import assist, mission, screen  # noqa: E402
from test_puzzles import PUZZLE_AT, draw  # noqa: E402

import device  # noqa: E402
from src.device import anticheat  # noqa: E402
from src.device.recognise import ASSETS  # noqa: E402
from src.play import maze  # noqa: E402

KEYS = {'interact': 'f', 'combat': 'e', 'ultimate': 'q', 'geniemon': 'z', 'dodge': 'lshift'}
BLACK = np.zeros((720, 1280, 3), np.uint8)
LEFT_MOUSE = 1
# 测试里会换掉它
READS = assist.reads


def icons(*places, back=90):
    """在 4K 画面的 (x, y) 处贴上图标，再缩成 720p。"""
    img = np.full((2160, 3840, 3), back, np.uint8)
    for label, x, y in places:
        file, (left, top, w, h) = device.TEMPLATES.marks[label]
        left, top, w, h = (round(v) for v in (left, top, w, h))
        img[y : y + h, x : x + w] = cv2.imread(os.path.join(os.path.dirname(ASSETS), file))[top : top + h, left : left + w]
    return cv2.resize(img, (1280, 720), interpolation=cv2.INTER_AREA)


def shot(name):
    return cv2.resize(cv2.imread(os.path.join(ROOT, 'tests', 'images', f'{name}.png')), (1280, 720), interpolation=cv2.INTER_AREA)


LOOT = icons(('pick_up_f', 2389, 1000), ('dialog_hand', 2537, 1003))
MAZE_KEYS = ('mech_retry', 3420, 1680)
QUICK_KEYS = ('mech_retry', 3480, 1560)


class Clock:
    def __init__(self):
        self.now = 100.0

    def monotonic(self):
        return self.now

    time = monotonic

    def sleep(self, seconds):
        self.now += max(seconds, 0.001)


class Controller:
    """记下发出的输入；画面由 look 给，每截一张过 20 毫秒。"""

    def __init__(self, clock):
        self.info, self.sent, self.clock = {'hwnd': 1}, [], clock
        self.look, self.shots, self.works = lambda: BLACK, 0, True

    def job(self, value=None):
        done = NS(succeeded=self.works, get=lambda: value)
        done.wait = lambda: done
        return done

    def post_screencap(self):
        self.shots += 1
        self.clock.now += 0.02
        return self.job(self.look())

    def post_key_down(self, key):
        self.sent.append(('down', key))
        return self.job()

    def post_key_up(self, key):
        self.sent.append(('up', key))
        return self.job()

    def post_touch_down(self, x, y):
        self.sent.append(('press', x, y))
        return self.job()

    def post_touch_up(self):
        self.sent.append(('release',))
        return self.job()


class Window:
    def __init__(self, hwnd=1):
        self.front, self.open, self.held, self.moves = True, True, set(), []

    def in_front(self):
        return self.front

    def is_open(self):
        return self.open

    def holding(self, key):
        return key in self.held

    def exe_path(self):
        return ''

    def cursor(self):
        return (11, 22)

    def put_cursor(self, spot):
        self.moves.append(('back', spot))

    def rest_mouse(self, x, y):
        self.moves.append(('move', x, y))

    def left_button(self, down):
        self.moves.append(('left', down))


class Case(unittest.TestCase):
    def setUp(self):
        anticheat.tripped.clear()
        self.addCleanup(anticheat.tripped.clear)
        self.clock, self.window = Clock(), Window()
        self.controller = Controller(self.clock)
        self.context = Mock()
        self.context.tasker = NS(controller=self.controller, stopping=False, clear_cache=Mock(), post_stop=Mock())
        # 文字和它在画面上的位置；识别局部时只给落在那块里的
        self.words = []
        for where, name, value in (
            (device, 'Window', lambda hwnd: self.window),
            (device, 'time', self.clock),
            (assist, 'time', self.clock),
            (assist, 'say', Mock()),
            (mission, 'failed', Mock()),
            (assist, 'reads', self.reads),
            (screen, 'Reader', lambda context: NS(read=lambda img, height: list(self.words))),
        ):
            patcher = patch.object(where, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        screen.look.key = None
        self.dev = assist.AssistDevice(self.context, lambda *_: None)
        self.dev.clock = self.clock.monotonic
        self.dev.reader = NS(read=lambda *_: [], line=lambda *_: '')

    def reads(self, dev, img, area, word):
        x0, y0, x1, y1 = area
        return any(x0 <= i['x'] <= x1 and y0 <= i['y'] <= y1 and word.search(i['t']) for i in self.words)

    def word(self, text, x, y):
        self.words.append({'t': text, 'x': x, 'y': y})

    def show(self, img):
        self.controller.look = lambda: img
        self.dev.shared = None

    def helper(self, kind, **common):
        return kind(self.context, self.dev, common, KEYS)

    def act(self, helper):
        return helper.act(self.dev.frame())

    def keys(self):
        return [chr(key) for what, key, *_ in self.controller.sent if what == 'down']


class DeviceTest(Case):
    def test_one_frame_until_time_passes(self):
        first = self.dev.frame()
        self.assertIs(self.dev.frame(), first)
        self.assertEqual(self.controller.shots, 1)
        self.dev.sleep(0.1)
        self.dev.frame()
        self.assertEqual(self.controller.shots, 2)

    def test_nothing_is_sent_while_the_user_acts_or_is_elsewhere(self):
        def away():
            self.window.front = False

        for change in (lambda: self.window.held.add(LEFT_MOUSE), lambda: self.window.held.add(ord('F')), away):
            self.window.held, self.window.front = set(), True
            change()
            with self.assertRaises(assist.Interrupted):
                self.dev.key('f')
        self.assertEqual(self.controller.sent, [])

    def test_other_keys_the_user_holds_do_not_matter(self):
        self.window.held.add(ord('W'))
        self.dev.key('f')
        self.assertEqual(self.controller.sent, [('down', 0x46), ('up', 0x46)])

    def test_a_held_key_is_released_when_the_user_leaves_or_stops(self):
        def leave():
            self.window.front = False

        def stop():
            self.context.tasker.stopping = True

        for change, error in ((leave, assist.Interrupted), (stop, device.Stopped)):
            self.controller.sent.clear()
            self.window.front, self.context.tasker.stopping = True, False
            sleep = self.clock.sleep
            with patch.object(self.clock, 'sleep', lambda s: (sleep(s), change())), self.assertRaises(error):
                self.dev.key('space', hold=3.5)
            self.assertEqual(self.controller.sent, [('down', 0x20), ('up', 0x20)])

    def test_a_drag_lets_go_and_puts_the_cursor_back(self):
        self.dev.drag([(0, 0), (0.5, 0.5)], 0.1)
        self.assertEqual(self.window.moves, [('move', 0, 0), ('left', True), ('move', 0.5, 0.5), ('left', False), ('back', (11, 22))])
        self.window.moves.clear()

        def left(down):
            self.window.moves.append(('left', down))
            self.window.front = False

        with patch.object(self.window, 'left_button', left), self.assertRaises(assist.Interrupted):
            self.dev.drag([(0, 0), (0.5, 0.5)], 0.1)
        self.assertEqual(self.window.moves[-2:], [('left', False), ('back', (11, 22))])

    def test_anticheat_stops_input(self):
        self.dev.reader = NS(read=lambda *_: [{'t': '反作弊', 'x': 0.5, 'y': 0.5}])
        with self.assertRaises(anticheat.AntiCheat):
            self.dev.key('f')
        self.assertEqual(self.controller.sent, [])


class ReadsTest(Case):
    def test_reads_an_enlarged_part_of_the_frame(self):
        seen = []

        def read(img, *_):
            seen.append(img.shape[:2])
            return [{'t': 'Space 跳过', 'x': 0.5, 'y': 0.5}]

        self.dev.reader = NS(read=read)
        self.assertTrue(READS(self.dev, BLACK, assist.Dialog.SPACE_BOX, assist.SPACE))
        self.assertEqual(seen, [(108, 252)])


class PickUpTest(Case):
    def test_picks_up_when_the_hand_is_shown(self):
        self.show(LOOT)
        self.assertTrue(self.act(self.helper(assist.PickUp)))
        self.assertEqual(self.keys(), ['F'])

    def test_uses_the_key_from_the_game(self):
        self.show(icons(('pick_up_e', 2389, 1000), ('dialog_hand', 2537, 1003), back=255))
        self.assertTrue(assist.PickUp(self.context, self.dev, {}, {**KEYS, 'interact': 'e'}).act(self.dev.frame()))
        self.assertEqual(self.keys(), ['E'])

    def test_leaves_other_prompts_and_faded_ones_alone(self):
        faded = cv2.addWeighted(LOOT, 0.4, np.full_like(LOOT, 200), 0.6, 0)
        for img in (BLACK, icons(('pick_up_f', 2389, 1000)), icons(('pick_up_f', 2389, 1000), ('rogue_dialog', 2537, 1003)), faded):
            self.show(img)
            self.assertFalse(self.act(self.helper(assist.PickUp)))
        self.assertEqual(self.controller.sent, [])


class DialogTest(Case):
    def test_clicks_the_only_option(self):
        self.show(icons(('rogue_dialog', 2262, 1500)))
        self.assertTrue(self.act(self.helper(assist.Dialog)))
        (press, x, y), release = self.controller.sent
        self.assertEqual((press, release), ('press', ('release',)))
        self.assertAlmostEqual(x, (2262 + 29) / 3, delta=2)
        self.assertAlmostEqual(y, (1500 + 24) / 3, delta=2)

    def test_the_user_chooses_between_options_and_gifts(self):
        for other in ('rogue_dialog', 'rogue_gift'):
            self.show(icons(('rogue_dialog', 2262, 1500), (other, 2262, 1650)))
            self.assertFalse(self.act(self.helper(assist.Dialog)))
        self.assertEqual(self.controller.sent, [])

    def test_holds_space_to_skip_but_not_on_a_page_that_spends(self):
        self.word('Space', 0.835, 0.97)
        before = self.clock.now
        self.assertTrue(self.act(self.helper(assist.Dialog)))
        self.assertEqual(self.controller.sent, [('down', 0x20), ('up', 0x20)])
        self.assertGreaterEqual(self.clock.now - before, 3.5)
        self.word('购买', 0.5, 0.5)
        screen.look.key = None
        self.dev.shared = None
        self.assertFalse(self.act(self.helper(assist.Dialog)))


class MazeTest(Case):
    def puzzle(self, *more):
        return icons(MAZE_KEYS, ('mech_maze_3', PUZZLE_AT[0] * 2, PUZZLE_AT[1] * 2), *more, back=20)

    def test_drags_along_the_path(self):
        self.show(self.puzzle())
        self.assertTrue(self.act(self.helper(assist.Maze)))
        moves = [m[1:] for m in self.window.moves if m[0] == 'move']
        self.assertEqual(moves, maze.path('mech_maze_3'))
        self.assertEqual(self.controller.sent, [])

    def test_quick_solve_comes_first(self):
        self.show(icons(QUICK_KEYS, back=20))
        self.word('快速破解', 0.9, 0.88)
        self.assertTrue(self.act(self.helper(assist.Maze)))
        self.assertEqual((self.keys(), self.window.moves), (['F'], []))

    def test_gives_up_after_a_few_tries_and_starts_over_later(self):
        helper = self.helper(assist.Maze)
        self.show(self.puzzle())
        self.assertEqual([self.act(helper) for _ in range(5)], [True] * 3 + [False] * 2)
        assist.say.assert_called_once()
        self.show(BLACK)
        self.assertFalse(self.act(helper))
        self.clock.now += 10
        self.show(self.puzzle())
        self.assertTrue(self.act(helper))

    def test_an_interrupted_try_does_not_count(self):
        helper = self.helper(assist.Maze)
        self.show(self.puzzle())
        self.window.held.add(LEFT_MOUSE)
        for _ in range(5):
            with self.assertRaises(assist.Interrupted):
                self.act(helper)
        self.assertNotIn(('left', True), self.window.moves)
        self.window.held.clear()
        self.assertTrue(self.act(helper))


class RouletteTest(Case):
    def test_presses_space_as_the_arm_passes_each_node(self):
        lit, arms, begin = [True, False, True, True, False, True], (0, 1), self.clock.now
        sent, pressed, hud = self.controller.sent, [], shot('syr_hud')

        def turned():
            return (self.clock.now - begin) * 60 % 360

        def look():
            for _ in range(len(pressed), sum(what == 'down' for what, *_ in sent)):
                node = round(turned() / 60)
                pressed.append(node)
                for arm in arms:
                    lit[(node + arm) % 6] ^= True
            return hud if all(lit) else draw(lit, arms, turned())

        self.word('Space', 0.75, 0.522)
        self.controller.look = look
        self.assertTrue(self.act(self.helper(assist.Roulette)))
        self.assertEqual(self.keys(), [' '] * len(pressed))
        self.assertTrue(pressed and all(lit))

    def test_nothing_is_pressed_when_the_wheel_is_not_recognised(self):
        self.word('Space', 0.75, 0.522)
        self.assertTrue(self.act(self.helper(assist.Roulette)))
        self.assertEqual(self.controller.sent, [])


class CastTest(Case):
    COMMON = {'技能1': '战技', '技能1_释放频率': 5.0, '技能2': '终结技', '技能2_释放频率': 5.0}

    def test_only_while_fighting(self):
        for name, keys in (('syr_hud', []), ('hud_explore_round1', []), ('syr_hud_fighting', ['E', 'Q']), ('theatre_fighting', ['E', 'Q'])):
            with self.subTest(name):
                self.controller.sent.clear()
                self.show(shot(name))
                self.act(self.helper(assist.Cast, **self.COMMON))
                self.assertEqual(self.keys(), keys)

    def test_each_skill_waits_for_its_own_interval(self):
        helper = self.helper(assist.Cast, **self.COMMON)
        self.show(shot('theatre_fighting'))
        self.assertTrue(self.act(helper))
        self.assertFalse(self.act(helper))
        self.assertEqual(self.keys(), ['E', 'Q'])

    def test_a_wave_counts_as_fighting(self):
        self.show(shot('hud_explore_round1'))
        self.dev.reader = NS(read=lambda *_: [], line=lambda *_: '保护目标波次2/5')
        self.assertTrue(self.act(self.helper(assist.Cast, **self.COMMON)))


class LoopTest(Case):
    def run_with(self, **chosen):
        action = assist.Assist()
        with (
            patch.object(assist, 'AssistDevice', lambda *_: self.dev),
            patch.object(assist, 'attach', lambda context, node: chosen if node == 'AssistRun' else {}),
        ):
            return action.run(self.context, NS(node_name='AssistRun'))

    def stop_after(self, seconds, look):
        end = self.clock.now + seconds
        sleep = self.clock.sleep

        def tick(s):
            sleep(s)
            self.context.tasker.stopping = self.clock.now >= end

        self.clock.sleep = tick
        self.controller.look = look

    def test_runs_until_the_user_stops_it(self):
        hud = shot('syr_hud')
        self.stop_after(130, lambda: hud)
        self.assertFalse(self.run_with(**{'自动拾取': True}))
        self.assertGreater(self.controller.shots, 100)
        self.assertEqual(self.controller.sent, [])
        self.assertEqual(self.context.tasker.clear_cache.call_count, 2)
        mission.failed.assert_not_called()

    def test_all_helpers_share_one_picture(self):
        helpers = [self.helper(kind) for kind in assist.HELPERS]
        for img in (shot('syr_hud'), BLACK):
            self.controller.shots = 0
            self.show(img)
            self.assertFalse(assist.Assist().once(self.dev, helpers))
            self.assertEqual(self.controller.shots, 1)

    def test_no_pictures_while_the_window_is_in_the_background(self):
        self.window.front = False
        self.stop_after(10, lambda: LOOT)
        self.assertFalse(self.run_with(**{'自动拾取': True}))
        self.assertEqual((self.controller.shots, self.controller.sent), (0, []))
        mission.failed.assert_not_called()

    def test_ends_when_the_game_is_closed_or_nothing_is_chosen(self):
        self.assertFalse(self.run_with())
        self.window.front = self.window.open = False
        self.assertFalse(self.run_with(**{'自动拾取': True}))
        self.assertEqual([c.args[1] for c in mission.failed.call_args_list], ['请至少选择一项辅助功能', '游戏已关闭，实时辅助已停止'])

    def test_a_failed_picture_matters_only_in_the_foreground(self):
        self.controller.works = False
        self.assertFalse(self.run_with(**{'自动拾取': True}))
        self.assertIn('截图失败', mission.failed.call_args.args[1])

    def test_anticheat_stops_everything(self):
        self.dev.reader = NS(read=lambda *_: [{'t': '反作弊', 'x': 0.5, 'y': 0.5}])
        hud = shot('syr_hud')
        hud[320:380, 780:880] = LOOT[320:380, 780:880]
        self.stop_after(60, lambda: hud)
        with patch.object(mission.halt, 'now') as stop:
            self.assertFalse(self.run_with(**{'自动拾取': True}))
        stop.assert_called_once()
        self.assertEqual(self.controller.sent, [])


class OptionTest(unittest.TestCase):
    def test_every_helper_can_be_chosen(self):
        file = json.loads((check.ASSETS / 'tasks' / 'Assist.json').read_text('utf-8'))
        cases = file['option']['AssistHelpers']['cases']
        asked = [name for c in cases for name in c['pipeline_override']['AssistRun']['attach']]
        self.assertEqual(asked, [helper.name for helper in assist.HELPERS])
        self.assertEqual(asked, [c['label'] for c in cases])


if __name__ == '__main__':
    unittest.main()
