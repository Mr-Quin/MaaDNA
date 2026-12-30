# 用真正的 MaaFramework 跑戏剧、狩月人和钓鱼的流水线，画面是裁剪过的截图，一局里的操作换成假的
import json
import os
import sys
import tempfile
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
from tests.support.still import shot  # noqa: E402
from tests.telling import Focus, Reports  # noqa: E402
from tests.test_inventory import item  # noqa: E402
from tests.test_inventory_pipeline import ALARM, QUICK, Words, finished, reading  # noqa: E402

ESC, SPACE, E, F = 27, 32, 69, 70
SHEET = cv2.imread(os.path.join(ROOT, 'src', 'device', 'templates', 'images', '5.png'))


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
        paste(img, shot('fishing_cast_hint'), 1110, 688)
    if failed:
        paste(img, shot('fishing_failed_hint'), 580, 158)
    return img


def paste(img, small, x, y):
    h, w = small.shape[:2]
    img[y : y + h, x : x + w] = small


class Game(CustomController):
    """scenes 是 {画面名: (图, {输入: 下一个画面}, 画面上的文字)}，文字可以不写。

    输入是按键码，或者点的位置落在里面的 (x0, y0, x1, y1)。turns 是 {画面名: (看过几次, 自己变成的画面)}。
    """

    def __init__(self, scenes, at, turns=()):
        self.scenes, self.at, self.path, self.sent = scenes, at, [at], []
        self.turns, self.looks = dict(turns), 0
        super().__init__()

    @property
    def shown(self):
        return NS(items=(*self.scenes[self.at], ())[2])

    def go(self, name):
        self.at, self.looks = name, 0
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
        most, name = self.turns.get(self.at, (float('inf'), None))
        if self.looks >= most:
            self.go(name)
        self.looks += 1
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
        self.said, self.notes, self.warned, self.told = [], [], [], Reports(self)
        screen.look.key = None
        for target, name, value in (
            (screen, 'Reader', lambda context: NS(read=lambda *_: list(self.game.shown.items))),
            (screen, 'say', lambda context, text, **_: self.warned.append(text)),
            (play, 'say', lambda context, text: self.said.append(text)),
            (mission, 'failed', lambda context, why: self.said.append(why)),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_task(self, entry, scenes, at, level=None, override=None, turns=(), patience=300):
        """level 依次给出每一局打完后停在哪个画面。notes 是节点自己写给用户的话。

        patience 是节点的 timeout。再短也会把画面认一遍，所以等不到画面的测试用 1。
        """
        for kept in (self.said, self.notes, self.warned):
            kept.clear()
        game, results = Game(scenes, at, turns), iter(level or ())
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
            resource.register_custom_recognition('Words', Words(game))
            # 等待时间缩短，测试才跑得快
            quick = {name: {**QUICK, 'timeout': patience} for name in self.nodes}
            for name in ('FishingStart', 'FishingSpot'):
                quick[name].update(reading(self.nodes[name]))
            for name, changes in (override or {}).items():
                quick[name] = {**quick[name], **changes}
            tasker = Tasker()
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            self.assertTrue(tasker.inited)
            tasker.add_context_sink(Focus(self.notes))
            return finished(tasker, entry, quick)


# 按钮在 1280x720 画面上的位置
GO, CONFIRM = (1100, 610, 1240, 680), (654, 398, 893, 438)
AGAIN, NEXT = (834, 654, 1043, 694), (1084, 654, 1266, 694)
RESTART = (1003, 624, 1118, 694)
RESULT_WORDS = [item('经典剧目/第3幕/勇者征程', 0.722, 0.126), item('勇者征程', 0.819, 0.207), item('第五试炼', 0.829, 0.516)]
DARK = np.zeros((720, 1280, 3), np.uint8)
# 开始以后才弹出的反作弊提示
CAUGHT = (np.full((720, 1280, 3), 99, np.uint8), {}, [item(ALARM, 0.5, 0.5)])


def without(img, box):
    """把一个按钮涂掉。"""
    x0, y0, x1, y1 = box
    img[y0:y1, x0:x1] = 40
    return img


def no_next():
    """赢了、但没有下一层的结算页：按钮和输了时一样，只有星是亮的。"""
    img = shot('theatre_result_fail')
    img[180:400, 960:1080] = shot('theatre_result_win')[180:400, 960:1080]
    return img


class TheatreTest(PipelineTest):
    HOME_WON, HOME = (888, 654, 1043, 694), (1064, 654, 1266, 694)
    FAILED_MENU = '无法通过局内菜单重新开始'

    def scenes(self, **more):
        return {
            'lineup': (shot('start_screen_3'), {GO: 'ask'}),
            'ask': (shot('start_screen_3_1'), {CONFIRM: 'level'}),
            'level': (shot('theatre_start'), {ESC: 'menu'}),
            'menu': (shot('theatre_esc_menu'), {RESTART: 'sure'}),
            'sure': (shot('theatre_restart_confirm'), {CONFIRM: 'level'}),
            'won': (shot('theatre_result_win'), {NEXT: 'level', self.HOME_WON: 'left'}, RESULT_WORDS),
            'lost': (shot('theatre_result_fail'), {AGAIN: 'level', self.HOME: 'left'}, RESULT_WORDS),
            'last': (no_next(), {AGAIN: 'level', self.HOME: 'left'}, RESULT_WORDS),
            'dark': (DARK, {}),
            'left': (DARK, {}),
            'caught': CAUGHT,
        } | more

    def floors(self, number):
        return {'TheatreWon': {'attach': {'层数': number}}}

    def play(self, at, level, floors=1, turns=(), patience=300, **override):
        return self.run_task('TheatreMain', self.scenes(), at, level, self.floors(floors) | override, turns, patience)

    def test_from_the_lineup_to_the_target(self):
        self.assertTrue(self.play('lineup', ['won', 'won'], floors=2))
        self.assertEqual(self.game.path, ['lineup', 'ask', 'level', 'won', 'level', 'won', 'left'])
        self.assertEqual(self.said, ['沉浸式戏剧：已完成 1/2 层', '沉浸式戏剧：已完成 2/2 层'])
        self.assertEqual(self.levels, [('theatre', '重置角色位置', 3)] * 2)
        self.assertEqual(self.told.parts, [[(n, 2, '层')] for n in range(3)])

    def test_the_result_it_starts_on_is_not_counted(self):
        for at in ('won', 'lost'):
            self.assertTrue(self.play(at, ['won']))
            self.assertEqual(self.game.path, [at, 'level', 'won', 'left'])

    def test_a_win_without_a_next_floor_is_not_played_again(self):
        self.assertTrue(self.play('lineup', ['won', 'last'], floors=5))
        self.assertEqual(self.game.path[-3:], ['level', 'last', 'left'])
        self.assertEqual(self.said[-1], '沉浸式戏剧：已完成 2/5 层')
        self.assertEqual(self.notes, ['没有可继续挑战的下一层，任务结束'])

    def test_stays_on_a_result_page_without_a_way_back(self):
        won, last = without(shot('theatre_result_win'), self.HOME_WON), without(no_next(), self.HOME)
        scenes = self.scenes(won=(won, {NEXT: 'level'}, RESULT_WORDS), last=(last, {AGAIN: 'level'}, RESULT_WORDS))
        for at, floors in (('won', 1), ('last', 2)):
            self.assertTrue(self.run_task('TheatreMain', scenes, 'lineup', [at], self.floors(floors)))
            self.assertEqual(self.game.at, at)

    def test_a_lost_floor_is_tried_again_up_to_the_limit(self):
        self.assertFalse(self.play('lineup', ['lost'] * 9))
        self.assertEqual(self.game.path.count('lost'), 4)
        self.assertIn('挑战失败次数达到上限', self.notes[-1])
        self.assertFalse(self.play('lineup', ['lost'] * 9, TheatreLost={'max_hit': 0}))
        self.assertEqual(self.game.path.count('lost'), 1)

    def test_a_win_starts_the_retries_again(self):
        self.assertTrue(self.play('lineup', ['lost', 'won', 'lost', 'won'], floors=2, TheatreLost={'max_hit': 1}))

    def test_no_fight_restarts_from_the_menu_up_to_the_limit(self):
        self.assertTrue(self.play('lineup', ['level', 'won']))
        self.assertEqual(self.game.path[2:], ['level', 'level', 'menu', 'sure', 'level', 'won', 'left'])
        self.assertFalse(self.play('lineup', ['level'] * 9))
        self.assertEqual(self.game.path.count('sure'), 3)
        self.assertIn('多次未能进入战斗', self.notes[-1])

    def test_other_screens_get_no_input(self):
        for at in ('dark', 'level', 'menu'):
            self.assertFalse(self.play(at, [], patience=1))
            self.assertEqual(self.game.sent, [], at)
            self.assertIn('请先打开「勇者征程」的阵容页或结算页', self.notes[-1])

    def test_a_wrong_number_is_reported_before_anything_is_pressed(self):
        for wrong in ('0', '1000', '3 层', '-1'):
            with self.subTest(wrong):
                self.assertFalse(self.play('lineup', ['won'], floors=wrong))
                self.assertEqual((self.said, self.game.sent), (['「层数」应为 1 到 999 的整数，请修改设置后重试'], []))

    def test_a_cleared_number_is_the_default(self):
        self.assertTrue(self.play('lineup', ['won', 'won'], floors=''))
        self.assertEqual(self.said, ['沉浸式戏剧：已完成 1/1 层'])

    def test_no_limit_goes_on_until_something_fails(self):
        self.assertFalse(self.play('lineup', ['won', 'won', 'dark'], floors='不限'))
        self.assertEqual(self.said, ['沉浸式戏剧：已完成 1 层', '沉浸式戏剧：已完成 2 层'])

    def test_a_button_that_does_nothing_is_not_pressed_forever(self):
        """卡在 page 上，前面点过 before 次，最多再点 most 次。窗口没关时不能开始打。"""
        for page, before, most, why in (
            ('lineup', 0, 15, '未能进入关卡'),
            ('ask', 1, 15, '未能进入关卡'),
            ('won', 2, 15, '未能进入关卡'),
            ('lost', 2, 15, '未能进入关卡'),
            ('level', 2, 5, self.FAILED_MENU),
            ('menu', 3, 15, self.FAILED_MENU),
            ('sure', 4, 15, self.FAILED_MENU),
        ):
            with self.subTest(page):
                scenes = self.scenes()
                scenes[page] = (scenes[page][0], {}, *scenes[page][2:])
                level = page if page in ('won', 'lost') else 'level'
                self.assertFalse(self.run_task('TheatreMain', scenes, 'lineup', [level], self.floors(9), patience=1))
                self.assertEqual((self.game.at, len(self.game.sent)), (page, before + most))
                self.assertIn(why, self.notes[-1])

    def test_a_click_that_was_lost_is_made_again(self):
        for page, button in (('won', NEXT), ('lost', AGAIN)):
            scenes = self.scenes()
            scenes['late'] = scenes[page]
            scenes[page] = (scenes[page][0], {button: 'late'}, RESULT_WORDS)
            self.assertTrue(self.run_task('TheatreMain', scenes, page, ['last'], self.floors(1)), self.notes)
            self.assertEqual(self.game.path, [page, 'late', 'level', 'last', 'left'])

    def test_the_menu_may_stay_open_after_the_restart(self):
        scenes = self.scenes(sure=(shot('theatre_restart_confirm'), {CONFIRM: 'menu 2'}))
        scenes |= {
            'menu 2': (shot('theatre_esc_menu'), {RESTART: 'sure 2'}),
            'sure 2': (shot('theatre_restart_confirm'), {CONFIRM: 'level'}),
        }
        self.assertTrue(self.run_task('TheatreMain', scenes, 'lineup', ['level', 'won']), self.notes)
        scenes['sure 2'] = (shot('theatre_restart_confirm'), {CONFIRM: 'dark'})
        self.assertFalse(self.run_task('TheatreMain', scenes, 'lineup', ['level'], patience=1))
        self.assertIn('未能进入关卡', self.notes[-1])

    def test_an_unknown_screen_after_the_fight_fails(self):
        for level, turns in ((['dark'], {}), (['won'], {'won': (1, 'dark')}), (['lost'], {'lost': (1, 'dark')})):
            self.assertFalse(self.play('lineup', level, floors=2, turns=turns, patience=1))
            self.assertIn('无法识别当前界面', self.notes[-1])

    def test_an_anti_cheat_message_stops_everything(self):
        self.assertFalse(self.play('lineup', ['caught']))
        self.assertIn('已停止并锁定所有任务', self.warned[-1])


class MoonHunterTest(PipelineTest):
    def play(self, at, level, runs=1, exits='result', dead=None, turns=(), patience=300, **more):
        scenes = {
            'lineup': (shot('syr_start'), {(1008, 631, 1249, 664): 'ask'}),
            'ask': (shot('start_screen_3_1'), {CONFIRM: 'level'}),
            'level': (shot('syr_hud'), {ESC: 'menu'}),
            'menu': (shot('esc_menu'), {(1128, 624, 1243, 694): 'sure'}),
            'sure': (shot('reset_confirm'), {CONFIRM: exits}),
            'result': (shot('syr_result'), {(451, 615, 636, 654): 'level', (650, 612, 840, 656): 'left'}),
            'left': (DARK, {}),
            'caught': CAUGHT,
        } | more
        if dead:
            scenes[dead] = (scenes[dead][0], {})
        return self.run_task('MoonHunterMain', scenes, at, level, {'MoonHunterFinished': {'attach': {'局数': runs}}}, turns, patience)

    def test_runs_until_the_target(self):
        self.assertTrue(self.play('lineup', ['result', 'result'], runs=2))
        self.assertEqual(self.game.path, ['lineup', 'ask', 'level', 'result', 'level', 'result', 'left'])
        self.assertEqual(self.told.parts, [[(n, 2, '局')] for n in range(3)])

    def test_leaving_without_a_fight_is_not_counted(self):
        for exits in ('result', 'lineup'):
            self.assertTrue(self.play('result', ['level', 'result'], exits=exits))
            again = [exits, *(['ask'] if exits == 'lineup' else []), 'level', 'result', 'left']
            self.assertEqual(self.game.path, ['result', 'level', 'level', 'menu', 'sure', *again])
            self.assertEqual(self.said, ['自动狩月人：已完成 1/1 局'])

    def test_gives_up_when_it_never_fights(self):
        self.assertFalse(self.play('lineup', ['level'] * 9))
        self.assertEqual(self.game.path.count('sure'), 3)
        self.assertIn('多次未能进入战斗', self.notes[-1])

    def test_a_click_that_was_lost_is_made_again(self):
        slow = {
            'lineup': (shot('syr_start'), {(1008, 631, 1249, 664): 'lineup 2'}),
            'lineup 2': (shot('syr_start'), {(1008, 631, 1249, 664): 'level'}),
            'result': (shot('syr_result'), {(451, 615, 636, 654): 'result 2'}),
            'result 2': (shot('syr_result'), {(451, 615, 636, 654): 'level', (650, 612, 840, 656): 'left'}),
        }
        self.assertTrue(self.play('lineup', ['result', 'result 2'], runs=2, **slow), self.notes)
        self.assertEqual(self.game.path, ['lineup', 'lineup 2', 'level', 'result', 'result 2', 'level', 'result 2', 'left'])

    def test_stays_on_a_result_page_without_a_way_out(self):
        result = without(shot('syr_result'), (650, 612, 840, 656))
        self.assertTrue(self.play('lineup', ['result'], result=(result, {(451, 615, 636, 654): 'level'})))
        self.assertEqual(self.game.at, 'result')

    def test_a_button_that_does_nothing_is_not_pressed_forever(self):
        for page, before, most, why in (
            ('lineup', 0, 15, '未能进入关卡'),
            ('ask', 1, 15, '未能进入关卡'),
            ('result', 2, 15, '未能进入关卡'),
            ('level', 2, 5, '未能退出关卡'),
            ('menu', 3, 15, '未能退出关卡'),
            ('sure', 4, 15, '未能退出关卡'),
        ):
            with self.subTest(page):
                self.assertFalse(self.play('lineup', [page if page == 'result' else 'level'], runs=9, dead=page, patience=1))
                self.assertEqual((self.game.at, len(self.game.sent)), (page, before + most))
                self.assertIn(why, self.notes[-1])

    def test_other_screens_get_no_input(self):
        for at in ('left', 'level', 'menu'):
            self.assertFalse(self.play(at, [], patience=1))
            self.assertEqual(self.game.sent, [], at)
            self.assertIn('请先打开「狩月人之阶」的阵容页或结算页', self.notes[-1])

    def test_an_unknown_screen_after_the_fight_fails(self):
        for level, turns in ((['left'], {}), (['result'], {'result': (1, 'left')})):
            self.assertFalse(self.play('lineup', level, runs=2, turns=turns, patience=1))
            self.assertIn('无法识别当前界面', self.notes[-1])

    def test_an_anti_cheat_message_stops_everything(self):
        self.assertFalse(self.play('lineup', ['caught']))
        self.assertIn('已停止并锁定所有任务', self.warned[-1])


class FishingTest(PipelineTest):
    AGAIN, GIVE_UP = '本次钓鱼失败，准备重新抛竿', '连续多次钓鱼失败，任务已停止。请检查鱼饵是否充足，返回钓鱼界面后重试'
    # 咬钩不靠输入，看过以后自己变
    BITES = {'bite': (1, 'strike')}

    def play(self, at, level, catches=1, turns=(), patience=300, closing=100, **more):
        """closing 是最多点几次空白处去关窗口。"""
        scenes = {
            'idle': (fishing('cast'), {SPACE: 'bite'}),
            'bait': (fishing('cast', chance=True), {E: 'bite'}),
            'bite': (fishing('bite'), {}),
            'strike': (fishing('hooked'), {SPACE: 'reel'}),
            'reel': (fishing(bar=True), {}),
            'prize': (fishing(), {(64, 288, 384, 504): 'idle'}),
            'nothing': (fishing(), {}),
            'escaped': (fishing('cast', failed=True), {SPACE: 'bite'}),
            'back': (fishing('cast'), {}),
            'caught': CAUGHT,
        } | more
        override = {'FishingCaught': {'attach': {'次数': catches}}, 'FishingCloseWindow': {'max_hit': closing}}
        return self.run_task('FishingMain', scenes, at, level, override, {**self.BITES, **dict(turns)}, patience)

    def test_catches_until_the_target_and_closes_the_prize(self):
        self.assertTrue(self.play('idle', ['prize', 'idle'], catches=2))
        self.assertEqual(self.game.path, ['idle', 'bite', 'strike', 'reel', 'prize', 'idle', 'bite', 'strike', 'reel', 'idle'])
        self.assertEqual((self.said[-1], self.notes), ('自动钓鱼：已完成 2/2 次', []))

    def test_a_line_already_in_the_water_is_not_cast_again(self):
        self.assertTrue(self.play('bite', ['idle'], turns={'bite': (3, 'strike')}))
        self.assertEqual(self.game.sent, [SPACE])

    def test_a_fish_used_as_bait_does_not_count(self):
        self.assertTrue(self.play('idle', ['bait', 'idle']))
        self.assertEqual(self.game.sent, [SPACE, SPACE, E, SPACE])
        self.assertEqual((self.said, self.notes), (['自动钓鱼：已完成 1/1 次'] * 2, []))
        self.assertEqual(self.told.parts, [[(n, 1, '次')] for n in (0, 1, 0, 1)])

    def test_starting_on_the_bait_page(self):
        self.assertTrue(self.play('bait', ['idle']))
        self.assertEqual(self.game.sent, [E, SPACE])

    def test_a_prize_shown_late_is_closed(self):
        self.assertTrue(self.play('idle', ['back'], turns={'back': (2, 'prize')}), self.notes)
        self.assertEqual((self.game.at, self.said), ('idle', ['自动钓鱼：已完成 1/1 次']))

    def test_a_line_without_a_bite_is_left_alone(self):
        self.assertFalse(self.play('idle', [], turns={'bite': (999, 'idle')}, patience=1))
        self.assertEqual((self.game.sent, self.notes), ([SPACE], [self.AGAIN] * 4 + [self.GIVE_UP]))

    def test_every_failure_is_tried_again_and_then_given_up(self):
        """无论停在哪一步，都重新抛竿四次再放弃。keys 是按过的键。"""
        reel = [SPACE, SPACE]
        for name, at, level, more, turns, keys in (
            ('抛竿没有反应', 'idle', [], {'idle': (fishing('cast'), {SPACE: 'prize'})}, {}, [SPACE] * 5),
            ('抛竿后认不出画面', 'idle', [], {'idle': (fishing('cast'), {SPACE: 'nothing'})}, {}, [SPACE]),
            ('授渔以鱼没有反应', 'bait', [], {'bait': (fishing('cast', chance=True), {})}, {}, [E] * 5),
            ('没赶上收竿', 'idle', [], {'strike': (fishing('cast'), {SPACE: 'bite'})}, {}, [SPACE] * 5),
            ('鱼溜走了', 'idle', ['escaped'] * 5, {}, {}, reel * 5),
            ('溜鱼超时', 'idle', ['reel'], {}, {}, reel),
            ('溜鱼后认不出画面', 'idle', ['nothing'], {}, {}, reel),
            ('第五次溜鱼后认不出画面', 'idle', ['escaped'] * 4 + ['nothing'], {}, {}, reel * 5),
            ('第五次溜鱼超时', 'idle', ['escaped'] * 4 + ['reel'], {}, {}, reel * 5),
            ('回来后画面又变了', 'idle', ['back'], {}, {'back': (2, 'nothing')}, reel),
            ('第五次回来后画面又变了', 'idle', ['escaped'] * 4 + ['back'], {}, {'back': (2, 'nothing')}, reel * 5),
            ('完成一次后画面又变了', 'idle', ['back'], {}, {'back': (3, 'nothing')}, reel),
        ):
            with self.subTest(name):
                self.assertFalse(self.play(at, level, catches=2, turns=turns, patience=1, closing=5, **more))
                self.assertEqual([k for k in self.game.sent if isinstance(k, int)], keys)
                self.assertEqual(self.notes, [self.AGAIN] * 4 + [self.GIVE_UP])
                self.assertEqual(self.said, ['自动钓鱼：已完成 1/2 次'] if name == '完成一次后画面又变了' else [])

    def test_a_fish_that_got_away_does_not_count(self):
        self.assertTrue(self.play('idle', ['escaped', 'idle']))
        self.assertEqual(self.game.path.count('reel'), 2)
        self.assertEqual(self.said, ['自动钓鱼：已完成 1/1 次'])

    def spot(self, y, *more, **keys):
        """钓鱼点旁边的提示和它打开的页面。只有「钓鱼」一项时 y 是 359，下面还有「观察」时是 339。"""
        page = np.full((720, 1280, 3), y % 256, np.uint8)
        start = (np.full((720, 1280, 3), 9, np.uint8), {(1008, 612, 1248, 654): 'idle'}, [item('开始钓鱼', 1128 / 1280, 633 / 720)])
        return {'spot': (page, {F: 'start'}, [item('钓鱼', 860 / 1280, y / 720), *more]), 'start': start, **keys}

    def test_from_the_spot(self):
        for y, more in ((359, ()), (339, (item('观察', 860 / 1280, 379 / 720),))):
            self.assertTrue(self.play('spot', ['idle'], **self.spot(y, *more)), self.notes)
            self.assertEqual(self.game.path[:3], ['spot', 'start', 'idle'])

    def test_a_start_that_does_nothing_has_its_own_message(self):
        page = self.spot(359)
        for at, most, why in (
            ('start', 3, '点击「开始钓鱼」后没有进入钓鱼界面'),
            ('spot', 3, '未找到钓鱼界面'),
            ('nothing', 0, '未找到钓鱼界面'),
        ):
            with self.subTest(at):
                dead = {**page, **({at: (page[at][0], {}, page[at][2])} if most else {})}
                self.assertFalse(self.play(at, [], patience=1, **dead))
                self.assertEqual(len(self.game.sent), most)
                self.assertIn(why, self.notes[-1])

    def test_an_anti_cheat_message_stops_everything(self):
        """等待咬钩、溜完鱼和收下鱼以后都会看到。"""
        for level, turns, looks in (([], {'bite': (1, 'caught')}, 1), (['caught'], {}, 2), (['back'], {'back': (1, 'caught')}, 2)):
            self.addCleanup(anticheat.tripped.clear)
            anticheat.tripped.clear()
            with self.subTest(level=level, turns=turns):
                self.assertFalse(self.play('idle', level, turns=turns))
                self.assertIn('已停止并锁定所有任务', self.warned[-1])
                self.assertEqual(len(self.game.sent), looks)


if __name__ == '__main__':
    unittest.main()
