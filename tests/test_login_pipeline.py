# 用真正的 MaaFramework 跑登录提醒，界面是假的
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import numpy as np
from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition
from maa.resource import Resource
from maa.tasker import Tasker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402
import custom  # noqa: E402
from custom import mission, notify, screen  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.device.base import Screen  # noqa: E402
from src.nav import NavError  # noqa: E402
from tests.test_claim_pipeline import FAST, NEVER, Hands  # noqa: E402

BOOT, MISREAD, TITLE = ['登录'], [], ['点击进入游戏']
BLANK = None


class Start:
    """每截一次图往后走一张，最后一张一直留着。"""

    def __init__(self, *shots):
        self.shots, self.at, self.clicks = shots, 0, 0

    def screen(self):
        words = self.shots[min(self.at, len(self.shots) - 1)]
        self.at += 1
        blank, words = words is BLANK or self.clicks > 0, [] if self.clicks else words or []
        img = np.full((720, 1280, 3), 40, np.uint8)
        # 画面不同才会重新识别
        img[0, :16] = [[255 * (self.at >> bit & 1)] * 3 for bit in range(16)]
        items = [{'t': t, 'x': 0.5, 'y': 0.9} for t in words]
        # 真的登录界面上，版本号有一半读不到
        version = [{'t': 'OS_Windows_Product_1.8.245.1', 'x': 0.1, 'y': 0.99}] if not blank and (self.at % 2 or words != BOOT) else []
        return Screen(img, items + version)

    def click(self, x, y):
        self.clicks += 1


class Entered(CustomRecognition):
    """点过「点击进入游戏」就算到了大世界。"""

    def __init__(self, test):
        super().__init__()
        self.test = test

    def analyze(self, context, argv):
        return self.AnalyzeResult(box=(0, 0, 1, 1), detail={}) if self.test.game.shop.clicks else None


class Playing(CustomAction):
    """代替打关卡。signs_in 为真时，像导航到一半又看到登录界面那样请用户登录。"""

    def __init__(self):
        super().__init__()
        self.times, self.signs_in, self.why = 0, False, ''

    def run(self, context, argv):
        self.times += 1
        if self.signs_in:
            try:
                mission.sign_in(context, NS(check_running=lambda: None))
            except NavError as e:
                self.why = f'{e}'
                return False
        return True


class Notice(Start):
    """按 Esc 没有反应的公告，只能点右上角关闭。"""

    def __init__(self, cross, *words):
        super().__init__(BLANK)
        self.cross, self.words = cross, words

    def screen(self):
        img = super().screen().img
        return Screen(img, [] if self.clicks else [{'t': t, 'x': 0.2, 'y': 0.05} for t in self.words])

    def click(self, x, y):
        self.clicks += abs(x - self.cross[0]) < 12 and abs(y - self.cross[1]) < 12


class LoginTest(unittest.TestCase):
    def setUp(self):
        anticheat.tripped.clear()
        self.said, self.sent, self.playing = [], [], Playing()
        nodes = check.load([])[0]
        slow = lambda node: (node.get('recognition') or {}).get('type') in {'OCR', 'And', 'ColorMatch', 'TemplateMatch'}
        self.more = {n: FAST | (NEVER if slow(v) else {}) for n, v in nodes.items() if n.startswith(('Popup', '__Scene', '__Mission'))}
        for name, kind in (('__SceneTitle', 'title'), ('__SceneBoot', 'boot'), ('__MissionLeaveTitle', 'boot')):
            look = {'custom_recognition': 'Screen', 'custom_recognition_param': {'is': [kind]}}
            self.more[name] = FAST | {'recognition': {'type': 'Custom', 'param': look}}
        self.more['__SceneInWorld'] = FAST | {'recognition': {'type': 'Custom', 'param': {'custom_recognition': 'Entered'}}}

    def start(self, *games, address='https://example.com/secret', entry='SceneAnyEnterWorld'):
        """在同一次运行里依次开始几个任务，返回每个任务是否完成。"""
        results, resource = [], Resource()
        resource.post_bundle(str(check.BASE)).wait()
        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', lambda context: NS(read=lambda img, *_: list(self.game.shown.items))),
            patch.object(screen, 'say', lambda *_, **__: None),
            patch.object(notify, 'say', lambda _, text, display='log': self.said.append((text, display))),
            patch.object(notify, 'send', lambda *what: self.sent.append(what) or '服务器返回 404'),
            patch.object(notify.record, 'address', address),
            patch.object(mission, 'PlayMission', lambda data: self.playing),
        ):
            custom.register(resource, data)
            resource.register_custom_recognition('Entered', Entered(self))
            for game in games:
                screen.look.key = None
                self.game, tasker = Hands(game), Tasker()
                self.assertTrue(self.game.post_connection().wait().succeeded)
                tasker.bind(resource, self.game)
                results.append(tasker.post_task(entry, self.more).wait().succeeded)
        return results

    def test_signing_in_by_itself_alerts_nobody(self):
        game = Start(*[BOOT] * 3, TITLE)
        self.assertEqual(self.start(game), [True])
        self.assertEqual((self.said, self.sent, game.clicks), ([], [], 1))

    def test_the_task_goes_on_once_the_user_has_signed_in(self):
        game = Start(*[BOOT] * 9, MISREAD, *[BOOT] * 20, MISREAD, TITLE)
        self.assertEqual(self.start(game), [True])
        [(text, display), (failed, _)] = self.said
        self.assertIn('需要登录', text)
        self.assertEqual(display, ['log', 'dialog', 'notification'])
        self.assertEqual(self.sent, [('https://example.com/secret', 'MaaDNA', text)])
        self.assertIn('404', failed)
        self.assertNotIn('secret', failed)

    def test_nobody_signs_in(self):
        """第一个任务等过以后，后面的不再提醒，也不再等那么久。"""
        first, second = Start(BOOT), Start(BOOT)
        self.assertEqual(self.start(first, second, address=''), [False, False])
        self.assertEqual((len(self.said), self.sent), (1, []))
        self.assertEqual((first.clicks, second.clicks), (0, 0))
        self.assertGreater(first.at, 100)
        self.assertLess(second.at, 12)

    def test_a_notice_that_ignores_esc_is_closed_by_its_cross(self):
        for game in (Notice((1080, 173), '不再提醒'), Notice((1245, 27), '活动公告', '系统公告')):
            with self.subTest(game.words):
                self.assertEqual(self.start(game), [True])
                self.assertEqual((game.clicks, self.game.keys), (1, [27]))

    def test_a_mission_that_starts_on_an_unread_frame_alerts_too(self):
        game = Start(BLANK, BLANK, *[BOOT] * 12, TITLE)
        self.assertEqual(self.start(game, entry='NightbookMain'), [True])
        self.assertEqual((len(self.sent), self.playing.times, game.clicks), (1, 1, 1))

    def test_a_mission_that_falls_back_to_the_login_screen(self):
        self.playing.signs_in = True
        self.assertEqual(self.start(Start(*[BLANK] * 9, *[BOOT] * 12, TITLE), entry='NightbookMain'), [True])
        self.assertEqual((len(self.sent), self.playing.times), (1, 1))
        self.assertEqual(self.start(Start(*[BLANK] * 9, BOOT), entry='NightbookMain'), [False])
        self.assertIn('手动登录', self.playing.why)


if __name__ == '__main__':
    unittest.main()
