# 实时辅助：各项辅助什么时候动手，用户在操作或切走窗口时不动，按下的都会松开
import json
import os
import sys
import tempfile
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
from src.device.maa import DeviceError  # noqa: E402
from src.device.recognise import ASSETS  # noqa: E402
from src.run.record import Record, stop_mark  # noqa: E402
from tests.support.still import shot  # noqa: E402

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

    def ask_to_stop(self):
        """返回一个函数，调用它就像在别处运行了 agent/mcp.py stop。"""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        record = Record()
        record.set_up(folder.name)
        record.begin('实时辅助', '')
        patcher = patch.object(device, 'record', record)
        patcher.start()
        self.addCleanup(patcher.stop)
        return lambda: open(stop_mark(folder.name), 'w').close()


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

    def test_a_stop_asked_for_elsewhere_ends_the_key_being_held(self):
        ask, sleep = self.ask_to_stop(), self.clock.sleep
        with patch.object(self.clock, 'sleep', lambda s: (sleep(s), ask())), self.assertRaises(device.Stopped):
            self.dev.key('space', hold=3.5)
        self.assertEqual(self.controller.sent, [('down', 0x20), ('up', 0x20)])
        self.assertLess(self.clock.now, 101)
        self.context.tasker.post_stop.assert_called_once()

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
        # 别处看到过以后，这里不用再看到
        self.dev.reader = NS(read=lambda *_: [])
        with self.assertRaises(anticheat.AntiCheat):
            self.dev.key('f')
        self.assertEqual(self.controller.sent, [])

    def test_the_wheel_turns_where_it_was_asked_to(self):
        self.context.run_action_direct.return_value = NS(success=True)
        self.dev.scroll(0.25, 0.75, -2)
        scroll = self.context.run_action_direct.call_args.args[1]
        self.assertEqual((tuple(scroll.target), scroll.dy), ((320, 539, 1, 1), -240))
        for failed in (None, NS(success=False)):
            self.context.run_action_direct.return_value = failed
            with self.assertRaises(DeviceError):
                self.dev.scroll(0.25, 0.75, -2)


class ReaderTest(unittest.TestCase):
    def reader(self, *hits):
        found = NS(all_results=[NS(text=text, score=score, box=box) for text, score, box in hits])
        return device.Reader(Mock(**{'run_recognition_direct.return_value': found if hits else None}))

    def test_texts_come_with_their_place_from_top_to_bottom(self):
        hits = (
            ('返回 esc', 0.9, (640, 648, 128, 72)),
            ('外观', 0.6, (0, 0, 128, 72)),
            ('看不清', 0.4, (0, 72, 128, 72)),
            (' ', 0.9, (0, 0, 9, 9)),
        )
        self.assertEqual(
            self.reader(*hits).read(BLACK, 720), [{'t': '外观', 'x': 0.05, 'y': 0.05}, {'t': '返回 ESC', 'x': 0.55, 'y': 0.95}]
        )
        self.assertEqual([i['t'] for i in self.reader(*hits).read(BLACK, 720, 0.3)], ['外观', '看不清', '返回 ESC'])
        self.assertEqual(self.reader().read(BLACK, 720), [])

    def test_a_line_that_is_not_sure_is_not_read(self):
        self.assertEqual(self.reader((' 2/5 ', 0.7, None)).line(BLACK, 0.6), '2/5')
        self.assertEqual(self.reader(('2/5', 0.5, None)).line(BLACK, 0.6), '')
        self.assertEqual(self.reader().line(BLACK, 0.6), '')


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
        others = (('rogue_dialog', 2537, 1003), ('dialog_hand', 2537, 1100))
        for img in (BLACK, icons(('pick_up_f', 2389, 1000)), *(icons(('pick_up_f', 2389, 1000), other) for other in others), faded):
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
        self.assertEqual(len(self.controller.sent), 2)

    def test_space_is_left_alone_on_screens_where_it_confirms(self):
        self.word('Space', 0.835, 0.97)
        for texts in (
            [('不使用', 0.3, 0.5), ('开始挑战', 0.8, 0.9)],
            [('不使用', 0.3, 0.5), ('选择密函', 0.5, 0.32)],
            [('撤离', 0.3, 0.8), ('继续挑战', 0.7, 0.8)],
            [('密函委托已刷新', 0.5, 0.5), ('确定', 0.5, 0.6)],
        ):
            with self.subTest(texts[0][0]):
                del self.words[1:]
                for text in texts:
                    self.word(*text)
                screen.look.key = None
                self.assertFalse(self.act(self.helper(assist.Dialog)))
        self.assertEqual(self.controller.sent, [])


class MazeTest(Case):
    def puzzle(self, *more):
        return icons(MAZE_KEYS, ('mech_maze_3', PUZZLE_AT[0] * 2, PUZZLE_AT[1] * 2), *more, back=20)

    def test_drags_along_the_path(self):
        self.show(self.puzzle())
        self.assertTrue(self.act(self.helper(assist.Maze)))
        moves = [m[1:] for m in self.window.moves if m[0] == 'move']
        corners = (1195, 328), (1195, 445), (1621, 445), (1621, 328)
        self.assertEqual(moves, [(x / 1920, y / 1080) for x, y in corners])
        self.assertEqual(self.controller.sent, [])

    def test_a_maze_that_is_opening_is_not_dragged_again(self):
        released, left, puzzle = [], self.window.left_button, self.puzzle()

        def button(down):
            left(down)
            if not down:
                released.append(self.clock.now)

        self.window.left_button = button
        self.controller.look = lambda: BLACK if released and self.clock.now - released[0] > 0.8 else puzzle
        helper = self.helper(assist.Maze)
        self.assertEqual([self.act(helper), self.act(helper)], [True, False])
        self.assertEqual(len(released), 1)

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

    def test_a_wheel_that_does_not_turn_is_given_up(self):
        began, still = self.clock.now, draw((True, False, True, False, True, True), (0, 2), 30)

        def look():
            self.assertLess(self.clock.now - began, 60)
            return still

        self.word('Space', 0.75, 0.522)
        self.controller.look = look
        helper = self.helper(assist.Roulette)
        with patch.object(assist.Roulette, 'TURNING', 1):
            self.assertEqual([self.act(helper) for _ in range(4)], [True] * 3 + [False])
        self.assertEqual(self.controller.sent, [])
        self.assertIn('请手动操作', assist.say.call_args.args[1])


class CastTest(Case):
    COMMON = {'技能1': '战技', '技能1_释放频率': 5.0, '技能2': '终结技', '技能2_释放频率': 5.0}

    def test_only_while_fighting(self):
        for name, keys in (('syr_hud', []), ('syr_hud_fighting', ['E', 'Q']), ('theatre_fighting', ['E', 'Q'])):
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
        self.show(shot('syr_hud'))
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

    def loot(self):
        hud = shot('syr_hud')
        hud[320:380, 780:880] = LOOT[320:380, 780:880]
        return hud

    def test_it_waits_for_the_user_and_goes_on_afterwards(self):
        hud, busy = self.loot(), self.clock.now + 3
        self.window.held.add(LEFT_MOUSE)

        def look():
            if self.clock.now > busy:
                self.window.held.clear()
            else:
                self.assertEqual(self.controller.sent, [])
            return hud

        self.stop_after(6, look)
        self.assertFalse(self.run_with(**{'自动拾取': True}))
        self.assertEqual(set(self.keys()), {'F'})
        mission.failed.assert_not_called()

    def test_a_picture_lost_while_the_window_is_minimised_does_not_end_it(self):
        hud = self.loot()

        def look():
            self.controller.works = self.window.front = self.controller.shots > 1
            return hud

        self.stop_after(6, look)
        rest = self.dev.rest

        def back(seconds):
            rest(seconds)
            self.controller.works = self.window.front = True

        self.dev.rest = back
        self.assertFalse(self.run_with(**{'自动拾取': True}))
        self.assertEqual(set(self.keys()), {'F'})
        mission.failed.assert_not_called()

    def test_a_stop_asked_for_elsewhere_ends_it(self):
        ask, hud, end = self.ask_to_stop(), shot('syr_hud'), self.clock.now + 5

        def look():
            self.assertLess(self.clock.now, end + 1)
            if self.clock.now > end:
                ask()
            return hud

        self.controller.look = look
        self.assertFalse(self.run_with(**{'自动拾取': True}))
        self.context.tasker.post_stop.assert_called_once()
        mission.failed.assert_not_called()

    def test_a_key_that_cannot_be_pressed_is_said_at_the_start(self):
        keys = {**KEYS, 'interact': 'mouse4', 'combat': 'mouse5'}
        with patch.object(assist, 'keys_from_game', lambda path: keys):
            self.stop_after(1, lambda: BLACK)
            self.assertFalse(self.run_with(**{'自动解锁迷宫机关': True}))
            mission.failed.assert_not_called()
            for name, key in (('自动拾取', 'mouse4'), ('自动释放技能', 'mouse5')):
                self.context.tasker.stopping = False
                self.assertFalse(self.run_with(**{name: True}))
                self.assertIn(f'「{key}」', mission.failed.call_args.args[1])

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
        hud = self.loot()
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
        self.assertEqual(asked, [c['label'].removesuffix('（实验性）') for c in cases])


if __name__ == '__main__':
    unittest.main()
