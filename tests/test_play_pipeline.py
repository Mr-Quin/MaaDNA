# 用真正的 MaaFramework 跑戏剧、狩月人和钓鱼的流水线，画面是截图，一局里的操作换成假的
import json
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import cv2
import numpy as np
from maa.controller import CustomController
from maa.resource import Resource
from maa.tasker import Tasker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402
import custom  # noqa: E402
from custom import mission, play, screen  # noqa: E402

from src.device import anticheat  # noqa: E402
from tests.telling import Reports  # noqa: E402

ESC, SPACE, E = 27, 32, 69
SHEET = cv2.imread(os.path.join(ROOT, 'src', 'device', 'templates', 'images', '5.png'))


def shot(name, size=(1280, 720)):
    img = cv2.imread(os.path.join(ROOT, 'tests', 'images', name))
    return cv2.resize(img, size, interpolation=cv2.INTER_AREA) if size else img


def fishing(icon=None, chance=False, bar=False, failed=False):
    """图标和按键提示贴到游戏里显示的位置。"""
    img = np.full((2160, 3840, 3), 40, np.uint8)
    if chance:
        img[1700:1841, 3320:3450] = SHEET[1844:1985, 3519:3649]
    if bar:
        img[900:1200, 3360:3410] = 255
    img = cv2.resize(img, (1280, 720), interpolation=cv2.INTER_AREA)
    if icon and not chance:
        pictures = check.BASE / 'image' / 'Fishing'
        paste(img, cv2.imread(str(pictures / ('Fish.png' if icon == 'bite' else 'Hook.png'))), 1100, 563)
    if icon == 'cast':
        paste(img, shot('fishing_cast_hint.png', None), 1110, 688)
    if failed:
        paste(img, shot('fishing_failed_hint.png', None), 580, 158)
    return img


def paste(img, small, x, y):
    h, w = small.shape[:2]
    img[y : y + h, x : x + w] = small


class Game(CustomController):
    """scenes 是 {画面名: (图, {输入: 下一个画面})}。输入是按键码，或者点的位置落在里面的 (x0, y0, x1, y1)。"""

    def __init__(self, scenes, at):
        self.scenes, self.at, self.path, self.sent = scenes, at, [at], []
        super().__init__()

    def go(self, name):
        self.at = name
        self.path.append(name)

    def put(self, what, hit):
        self.sent.append(what)
        for trigger, name in self.scenes[self.at][1].items():
            if hit(trigger):
                self.go(name)
                break
        return True

    def connect(self):
        return True

    def request_uuid(self):
        return 'game'

    def get_features(self):
        return 0

    def screencap(self):
        return self.scenes[self.at][0]

    def click(self, x, y):
        return self.put((x, y), lambda t: isinstance(t, tuple) and t[0] <= x <= t[2] and t[1] <= y <= t[3])

    def click_key(self, keycode):
        return self.put(keycode, lambda t: t == keycode)

    def start_app(self, intent):
        return False

    stop_app = input_text = key_down = key_up = touch_up = start_app

    def swipe(self, *args):
        return False

    touch_down = touch_move = scroll = relative_move = shell = swipe

    def inactive(self):
        return True


class PipelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nodes = {}
        for name in ('Level', 'Theatre', 'MoonHunter', 'Fishing'):
            with open(check.BASE / 'pipeline' / 'Play' / f'{name}.json', encoding='utf-8') as f:
                cls.nodes.update({k: v for k, v in json.load(f).items() if not k.startswith('$')})

    def setUp(self):
        anticheat.tripped.clear()
        self.said, self.told = [], Reports(self)
        screen.look.key = None
        for target, name, value in (
            (screen, 'Reader', lambda context: NS(read=lambda *_: self.words())),
            (play, 'say', lambda context, text: self.said.append(text)),
            (mission, 'failed', lambda context, why: self.said.append(why)),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def words(self):
        return RESULT_WORDS if self.game.at in ('won', 'lost', 'last') else []

    def run_task(self, entry, scenes, at, level=None, override=None):
        """level 依次给出每一局打完后停在哪个画面。"""
        game, results = Game(scenes, at), iter(level or ())
        self.game = game
        resource = Resource()
        resource.post_bundle(str(check.BASE)).wait()

        def finish(*args):
            game.go(next(results))
            return True

        self.levels = []

        def level(kind):
            def make(dev, skills, keys, *settings):
                self.levels.append((kind, *settings))
                return NS(play=finish)

            return make

        dev = NS()
        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(play, 'Session', lambda context, data: NS(dev=dev, common={}, keys={})),
            patch.object(play, 'Theatre', level('theatre')),
            patch.object(play, 'MoonHunter', level('moon hunter')),
            patch.object(play, 'ContextDevice', lambda *_: dev),
            patch.object(play, 'reel_in', finish),
        ):
            custom.register(resource, data)
            # 等待时间缩短，测试才跑得快
            quick = {name: {'post_delay': 0, 'rate_limit': 0, 'timeout': 300} for name in self.nodes}
            for name, changes in (override or {}).items():
                quick[name] = {**quick[name], **changes}
            tasker = Tasker()
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            self.assertTrue(tasker.inited)
            began = time.monotonic()
            job = tasker.post_task(entry, quick).wait()
            self.assertLess(time.monotonic() - began, 30)
        return job.succeeded


# 按钮在 1280x720 画面上的位置
GO, CONFIRM = (1100, 610, 1240, 680), (654, 398, 893, 438)
AGAIN, NEXT = (834, 654, 1043, 694), (1084, 654, 1266, 694)
RESTART = (1003, 624, 1118, 694)
RESULT_WORDS = [
    {'t': '经典剧目/第3幕/勇者征程', 'x': 0.722, 'y': 0.126, 'w': 0.13, 'h': 0.02},
    {'t': '勇者征程', 'x': 0.819, 'y': 0.207, 'w': 0.05, 'h': 0.02},
    {'t': '第五试炼', 'x': 0.829, 'y': 0.516, 'w': 0.05, 'h': 0.02},
]


def no_next():
    """赢了、但没有下一层的结算页：按钮和输了时一样，只有星是亮的。"""
    img = shot('theatre_result_fail.png')
    img[180:400, 960:1080] = shot('theatre_result_win.png')[180:400, 960:1080]
    return img


class TheatreTest(PipelineTest):
    def scenes(self, **more):
        return {
            'lineup': (shot('start_screen_3.png'), {GO: 'ask'}),
            'ask': (shot('start_screen_3_1.png'), {CONFIRM: 'level'}),
            'level': (shot('theatre_start.png'), {ESC: 'menu'}),
            'menu': (shot('theatre_esc_menu.png'), {RESTART: 'sure'}),
            'sure': (shot('theatre_restart_confirm.png'), {CONFIRM: 'level'}),
            'won': (shot('theatre_result_win.png'), {NEXT: 'level'}),
            'lost': (shot('theatre_result_fail.png'), {AGAIN: 'level'}),
            'last': (no_next(), {AGAIN: 'level'}),
            'dark': (np.zeros((720, 1280, 3), np.uint8), {}),
        } | more

    def play(self, at, level, floors=1, **override):
        return self.run_task('TheatreMain', self.scenes(), at, level, {'TheatreWon': {'attach': {'层数': floors}}, **override})

    def test_from_the_lineup_to_the_target(self):
        self.assertTrue(self.play('lineup', ['won', 'won'], floors=2))
        self.assertEqual(self.game.path, ['lineup', 'ask', 'level', 'won', 'level', 'won'])
        self.assertEqual(self.said, ['沉浸式戏剧：已完成 1/2 层', '沉浸式戏剧：已完成 2/2 层'])
        self.assertEqual(self.levels, [('theatre', '重置角色位置', 3)] * 2)
        self.assertEqual(self.told.parts, [[(n, 2, '层')] for n in range(3)])

    def test_the_result_it_starts_on_is_not_counted(self):
        self.assertTrue(self.play('won', ['won']))
        self.assertEqual(self.game.path, ['won', 'level', 'won'])

    def test_a_win_without_a_next_floor_is_not_played_again(self):
        self.assertTrue(self.play('lineup', ['won', 'last'], floors=5))
        self.assertEqual(self.game.path[-2:], ['level', 'last'])
        self.assertEqual(self.said[-1], '沉浸式戏剧：已完成 2/5 层')

    def test_a_lost_floor_is_tried_again_up_to_the_limit(self):
        self.assertFalse(self.play('lineup', ['lost'] * 9, TheatreLost={'max_hit': 2}))
        self.assertEqual(self.game.path.count('lost'), 3)
        self.assertFalse(self.play('lineup', ['lost'] * 9, TheatreLost={'max_hit': 0}))
        self.assertEqual(self.game.path.count('lost'), 1)

    def test_a_win_starts_the_retries_again(self):
        self.assertTrue(self.play('lineup', ['lost', 'won', 'lost', 'won'], floors=2, TheatreLost={'max_hit': 1}))

    def test_no_fight_restarts_from_the_menu_up_to_the_limit(self):
        self.assertTrue(self.play('lineup', ['level', 'won']))
        self.assertEqual(self.game.path[2:], ['level', 'level', 'menu', 'sure', 'level', 'won'])
        self.assertFalse(self.play('lineup', ['level'] * 9))
        self.assertEqual(self.game.path.count('sure'), 3)

    def test_nothing_is_played_behind_a_dialog_that_stays_open(self):
        stuck = self.scenes(sure=(shot('theatre_restart_confirm.png'), {}))
        self.assertFalse(self.run_task('TheatreMain', stuck, 'lineup', ['level'] * 9, {'TheatreRestartConfirm': {'max_hit': 2}}))
        self.assertEqual(len(self.levels), 1)

    def test_other_screens_get_no_input(self):
        for at in ('dark', 'level', 'menu'):
            self.assertFalse(self.play(at, []))
            self.assertEqual(self.game.sent, [], at)

    def test_a_wrong_number_is_reported_before_anything_is_pressed(self):
        for wrong in ('0', '1000', '3 层', '-1'):
            with self.subTest(wrong):
                self.said.clear()
                self.assertFalse(self.play('lineup', ['won'], floors=wrong))
                self.assertEqual((self.said, self.game.sent), (['「层数」应为 1 到 999 的整数，请修改设置后重试'], []))

    def test_a_cleared_number_is_the_default(self):
        self.assertTrue(self.play('lineup', ['won', 'won'], floors=''))
        self.assertEqual(self.said, ['沉浸式戏剧：已完成 1/1 层'])

    def test_no_limit_goes_on_until_something_fails(self):
        self.assertFalse(self.play('lineup', ['won', 'won', 'dark'], floors='不限'))
        self.assertEqual(self.said, ['沉浸式戏剧：已完成 1 层', '沉浸式戏剧：已完成 2 层'])

    def test_a_button_that_does_nothing_is_not_pressed_forever(self):
        self.assertFalse(self.run_task('TheatreMain', self.scenes(lineup=(shot('start_screen_3.png'), {})), 'lineup'))
        self.assertEqual(len(self.game.sent), 15)

    def test_an_unknown_screen_after_the_fight_fails(self):
        self.assertFalse(self.play('lineup', ['dark']))


class MoonHunterTest(PipelineTest):
    def play(self, at, level, runs=1, exits='result'):
        scenes = {
            'lineup': (shot('syr_start.png'), {(1008, 631, 1249, 664): 'level'}),
            'level': (shot('syr_hud.png'), {ESC: 'menu'}),
            'menu': (shot('esc_menu.png'), {(1128, 624, 1243, 694): 'sure'}),
            'sure': (shot('reset_confirm.png'), {CONFIRM: exits}),
            'result': (shot('syr_result.png'), {(451, 615, 636, 654): 'level'}),
        }
        return self.run_task('MoonHunterMain', scenes, at, level, {'MoonHunterFinished': {'attach': {'局数': runs}}})

    def test_runs_until_the_target(self):
        self.assertTrue(self.play('lineup', ['result', 'result'], runs=2))
        self.assertEqual(self.game.path, ['lineup', 'level', 'result', 'level', 'result'])
        self.assertEqual(self.told.parts, [[(n, 2, '局')] for n in range(3)])

    def test_leaving_without_a_fight_is_not_counted(self):
        for exits in ('result', 'lineup'):
            self.assertTrue(self.play('result', ['level', 'result'], exits=exits))
            self.assertEqual(self.game.path, ['result', 'level', 'level', 'menu', 'sure', exits, 'level', 'result'])
            self.assertEqual(self.said, ['自动狩月人：已完成 1/1 局'])
            self.said.clear()

    def test_gives_up_when_it_never_fights(self):
        self.assertFalse(self.play('lineup', ['level'] * 9))
        self.assertEqual(self.game.path.count('sure'), 3)


class FishingTest(PipelineTest):
    def play(self, at, level, catches=1, **more):
        scenes = {
            'idle': (fishing('cast'), {SPACE: 'bite'}),
            'bait': (fishing('cast', chance=True), {E: 'bite'}),
            'bite': (fishing('bite'), {}),
            'strike': (fishing('hooked'), {SPACE: 'reel'}),
            'reel': (fishing(bar=True), {}),
            'prize': (fishing(), {(64, 288, 384, 504): 'idle'}),
            'nothing': (fishing(), {}),
            'escaped': (fishing('cast', failed=True), {SPACE: 'bite'}),
        } | more
        # 咬钩不靠输入，看过几次以后自己变
        looks = {'bite': 3}

        def screencap(game):
            if game.at == 'bite':
                looks['bite'] -= 1
                if not looks['bite']:
                    looks['bite'] = 3
                    game.go('strike')
            return game.scenes[game.at][0]

        with patch.object(Game, 'screencap', screencap):
            return self.run_task('FishingMain', scenes, at, level, {'FishingCaught': {'attach': {'次数': catches}}})

    def test_catches_until_the_target_and_closes_the_prize(self):
        self.assertTrue(self.play('idle', ['prize', 'idle'], catches=2))
        self.assertEqual(self.game.path, ['idle', 'bite', 'strike', 'reel', 'prize', 'idle', 'bite', 'strike', 'reel', 'idle'])
        self.assertEqual(self.said[-1], '自动钓鱼：已完成 2/2 次')

    def test_a_line_already_in_the_water_is_not_cast_again(self):
        self.assertTrue(self.play('bite', ['idle']))
        self.assertEqual(self.game.sent, [SPACE])

    def test_a_fish_used_as_bait_does_not_count(self):
        self.assertTrue(self.play('idle', ['bait', 'idle']))
        self.assertEqual(self.game.sent, [SPACE, SPACE, E, SPACE])
        self.assertEqual(self.said, ['自动钓鱼：已完成 1/1 次'] * 2)
        self.assertEqual(self.told.parts, [[(n, 1, '次')] for n in (0, 1, 0, 1)])

    def test_gives_up_after_repeated_failures(self):
        self.assertFalse(self.play('idle', [], idle=(fishing('cast'), {SPACE: 'prize'})))
        self.assertEqual(self.game.sent.count(SPACE), 5)

    def test_a_missed_bite_does_not_spend_another_bait(self):
        self.assertFalse(self.play('idle', [], strike=(fishing('cast'), {SPACE: 'bite'})))
        self.assertEqual(self.game.sent, [SPACE] * 5)
        self.assertEqual(self.game.path.count('bite'), 5)

    def test_a_fish_that_got_away_does_not_count(self):
        self.assertTrue(self.play('idle', ['escaped', 'idle']))
        self.assertEqual(self.game.path.count('reel'), 2)
        self.assertEqual(self.said, ['自动钓鱼：已完成 1/1 次'])

    def test_a_fight_that_takes_too_long_is_a_failure(self):
        self.assertFalse(self.play('idle', ['reel'] * 9))
        self.assertEqual(self.said, [])

    def test_a_start_button_that_does_nothing_has_its_own_message(self):
        # 测试里没有文字识别模型，用一块白色代替「开始钓鱼」
        x, y, w, h = self.nodes['FishingStart']['recognition']['param']['roi']
        page = fishing()
        page[y : y + h, x : x + w] = 255
        white = {'type': 'ColorMatch', 'param': {'lower': [250] * 3, 'upper': [255] * 3, 'roi': [x, y, w, h]}}
        # 这个节点平时让任务失败，改成什么都不做，任务成功就说明走到了这里
        override = {'FishingStart': {'recognition': white}, 'FishingCannotStart': {'action': 'DoNothing'}}
        self.assertTrue(self.run_task('FishingMain', {'page': (page, {})}, 'page', override=override))
        self.assertEqual(len(self.game.sent), 3)

    def test_nothing_is_pressed_on_other_screens(self):
        self.assertFalse(self.play('nothing', []))
        self.assertEqual(self.game.sent, [])


if __name__ == '__main__':
    unittest.main()
