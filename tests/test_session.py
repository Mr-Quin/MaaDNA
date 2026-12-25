# 智能体会话：排队、拦截、录制，以及什么情况下会话会结束
import json
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

import numpy as np

from src.device import anticheat
from src.device.base import Device
from src.session import limits, recording, view
from src.session.limits import Refused
from src.session.recording import DONE, TAKEN, TROUBLE, Recording
from src.session.session import PLACES, Job, Session, pick

SHOP = [('商城', 0.1, 0.05), ('购买', 0.8, 0.9), ('确定', 0.6, 0.6), ('外观', 0.1, 0.3)]


class Stopped(Exception):
    pass


class Phone(Device):
    """一张写着几行字的假画面。"""

    def __init__(self, texts):
        self.texts, self.sent, self.stop = texts, [], False

    def frame(self):
        if self.stop:
            raise Stopped
        return np.full((90, 160, 3), 200, np.uint8)

    def ocr(self, img, threshold=None):
        return [{'t': t, 'x': x, 'y': y} for t, x, y in self.texts]

    def click(self, x, y):
        self.before_input()
        self.sent.append(('click', x, y))

    def key(self, name, hold=None):
        self.sent.append(('key', name, hold))

    def scroll(self, x, y, notches):
        self.sent.append(('scroll', notches))

    def sleep(self, seconds):
        if self.stop:
            raise Stopped
        time.sleep(min(seconds, 0.01))


class SessionTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        self.addCleanup(anticheat.tripped.clear)
        self.phone = Phone(SHOP)
        self.session = Session('测试', '看看', Recording('测试', '看看', root=self.root))
        self.raised = []
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()
        self.addCleanup(self.finish)
        self.assertTrue(self.session.ready.wait(5))

    def serve(self):
        self.phone.before_input = self.session.may_act
        try:
            self.session.serve(self.phone, self.phone.sleep, stops=(Stopped,))
        except Exception as e:
            self.raised.append(e)

    def finish(self):
        self.phone.stop = True
        self.thread.join(5)

    def recorded(self):
        return recording.read(self.root, self.session.recording.id)

    def test_a_click_on_text_is_done_and_recorded_with_both_screens(self):
        value, img = self.session.ask(lambda: self.session.click('看外观', '外观'))
        self.assertEqual(self.phone.sent, [('click', 0.1, 0.3)])
        self.assertIn('外观', [i['t'] for i in value['texts']])
        self.session.leave('看完了')
        self.thread.join(5)
        said = self.recorded()
        step = said['steps'][0]
        self.assertEqual((said['state'], said['why'], step['why'], step['action']['text']), (DONE, '看完了', '看外观', '外观'))
        for side in ('before', 'after'):
            self.assertTrue(os.path.exists(os.path.join(self.root, said['id'], step[side]['shot'])))

    def test_text_missed_in_one_frame_is_looked_for_again(self):
        read, frames = self.phone.ocr, []

        def ocr(img, threshold=None):
            frames.append(1)
            return read(img) if len(frames) > 1 else [i for i in read(img) if i['t'] != '外观']

        self.phone.ocr = ocr
        self.session.ask(lambda: self.session.click('看外观', '外观'))
        self.assertEqual(self.phone.sent, [('click', 0.1, 0.3)])

    def test_every_place_is_one_the_app_recognises_on_arrival(self):
        # 主菜单里的「历练」打开的是手册，不会被认成普通的菜单界面
        self.assertEqual(PLACES['历练'].goal(), {'screen': 'book', 'section': '今日行程'})
        for place in PLACES.values():
            self.assertTrue(place.route())

    def test_spending_is_refused_and_nothing_is_sent(self):
        for do in (
            lambda: self.session.click('', '购买'),
            lambda: self.session.click('', x=0.83, y=0.91),
            lambda: self.session.click('', '确定'),
            lambda: self.session.key('', 'f'),
            lambda: self.session.key('', 'space'),
            lambda: self.session.key('', 'enter'),
        ):
            with self.assertRaises(Refused):
                self.session.ask(do)
        with self.assertRaisesRegex(Refused, '指定'):
            self.session.ask(lambda: self.session.click('', x=0.1, y=0.3))
        self.assertEqual(self.phone.sent, [])
        self.assertTrue(all(s['refused'] for s in self.recorded()['steps']))
        self.session.ask(lambda: self.session.key('', 'esc'))
        self.assertEqual(self.phone.sent, [('key', 'esc', None)])

    def test_a_refusal_does_not_end_the_session_but_the_user_does(self):
        with self.assertRaises(Refused):
            self.session.ask(lambda: self.session.click('', '没有的字'))
        self.assertFalse(self.session.closed.is_set())
        self.finish()
        self.assertEqual(self.recorded()['state'], TAKEN)
        with self.assertRaisesRegex(Refused, '已结束'):
            self.session.ask(lambda: self.session.look())

    def test_stopping_in_the_middle_of_an_action_answers_the_agent(self):
        def wait_then_stop():
            self.phone.stop = True
            return self.session.look()

        with self.assertRaisesRegex(Refused, '接管'):
            self.session.ask(wait_then_stop, timeout=5)

    def test_anti_cheat_ends_everything_until_the_app_restarts(self):
        self.phone.texts = [('反作弊组件异常', 0.5, 0.5)]
        with self.assertRaises(Refused):
            self.session.ask(lambda: self.session.click('', x=0.5, y=0.5))
        self.thread.join(5)
        self.assertIsInstance(self.raised[0], anticheat.AntiCheat)
        self.assertEqual((self.recorded()['state'], self.phone.sent), (TROUBLE, []))
        with self.assertRaisesRegex(Refused, '反作弊'):
            limits.check_screen([], 'world')

    def test_login_is_left_to_the_user(self):
        self.phone.texts = [('请输入密码', 0.5, 0.5), ('登录', 0.5, 0.7)]
        with self.assertRaisesRegex(Refused, '登录'):
            self.session.ask(lambda: self.session.click('', '登录'))
        self.assertEqual(self.phone.sent, [])

    def test_an_idle_session_gives_the_game_back(self):
        with mock.patch('src.session.session.IDLE', 0):
            self.thread.join(5)
        self.assertFalse(self.thread.is_alive())

    def test_input_stops_once_nobody_waits_or_the_session_is_leaving(self):
        for stop in (lambda: self.session.job.drop(), lambda: self.session.leave('好了')):
            with self.subTest(stop=stop), mock.patch.object(self.phone, 'thumb', side_effect=lambda: stop()):
                with self.assertRaisesRegex(Refused, '取消'):
                    self.session.ask(lambda: self.session.click('', '外观'))
        self.assertEqual(self.phone.sent, [])
        self.thread.join(5)
        self.assertEqual((self.recorded()['state'], self.recorded()['why']), (DONE, '好了'))

    def test_ending_the_session_cuts_a_wait_short(self):
        threading.Timer(0.2, self.session.leave, ['好了']).start()
        with self.assertRaisesRegex(Refused, '取消|已结束'):
            self.session.ask(lambda: self.session.wait('', 30))
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())

    def test_an_action_nobody_waits_for_is_not_done_later(self):
        job = Job(lambda: None)
        job.drop()
        self.assertFalse(job.take())


class ViewTest(unittest.TestCase):
    def test_a_popup_over_the_main_menu_does_not_uncover_the_account(self):
        boxes = view.private('letters_refreshed', []) + view.private('other_menu', [{'t': '1234 56789', 'x': 0.2, 'y': 0.1}])
        self.assertEqual(sum(box == view.PROFILE[0] for box in boxes), 2)
        self.assertNotIn(view.PROFILE[0], view.private('other_menu', [{'t': '12:30', 'x': 0.2, 'y': 0.1}]))

    def test_the_account_number_reaches_neither_the_agent_nor_the_recording(self):
        phone = Phone([('UID123456789', 0.5, 0.98), ('外观', 0.1, 0.3)])
        with tempfile.TemporaryDirectory() as root:
            session = Session('测试', '看看', Recording('测试', '看看', root=root))
            session.device, session.nav = phone, mock.Mock(atlas={})
            value, img = session.look()
            self.assertNotIn('123456789', json.dumps(value) + json.dumps(recording.read(root, session.recording.id)))
            self.assertEqual(img[int(0.98 * 90), 80].max(), 0)

    def test_the_nearest_of_several_is_picked_only_when_asked(self):
        items = [{'t': '领取', 'x': 0.8, 'y': y} for y in (0.2, 0.5)]
        with self.assertRaisesRegex(Refused, '2 处'):
            pick(items, '领取')
        self.assertEqual(pick(items, '领取', 0.8, 0.45)['y'], 0.5)


if __name__ == '__main__':
    unittest.main()
