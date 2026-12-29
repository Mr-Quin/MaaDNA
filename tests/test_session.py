# 智能体会话：排队、拦截、录制，以及什么情况下会话会结束
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'tools')]

import check  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.device.base import Device  # noqa: E402
from src.nav import screens  # noqa: E402
from src.session import limits, recording, view  # noqa: E402
from src.session.limits import Refused  # noqa: E402
from src.session.recording import DONE, TAKEN, TROUBLE, Recording  # noqa: E402
from src.session.session import PLACES, Job, Session, pick  # noqa: E402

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


class LimitsTest(unittest.TestCase):
    def refused(self, items, item, keys='g'):
        """点 item 和按键是不是都不让做。"""
        at = item['x'], item['y']
        tries = [lambda: limits.check_click(items, *at, named=True), lambda: limits.check_click(items, *at)]
        tries += [lambda key=key: limits.check_key(items, key) for key in (*keys, 'space')]
        found = set()
        for do in tries:
            try:
                do()
                found.add(False)
            except Refused:
                found.add(True)
        self.assertEqual(len(found), 1, item['t'])
        return found.pop()

    def test_the_buttons_the_pay_nodes_click_are_refused(self):
        nodes, _ = check.load([])

        def drawn(part):
            param = nodes[part]['recognition']['param']
            x, y, w, h = param['roi']
            text = re.sub(r'\[(.).*?\]', r'\1', param['expected'][0]).strip('^$')
            return {'t': text, 'x': (x + w / 2) / 1280, 'y': (y + h / 2) / 720}

        for name, (parts, _) in check.PAYS.items():
            # 最后一项是 agent 的核对，没有字
            items = [drawn(part) for part in parts[:2]]
            with self.subTest(name):
                self.assertTrue(self.refused(items, items[nodes[name]['recognition']['param']['box_index']]))

    def test_other_buttons_that_use_items_up_are_refused(self):
        for text, key in (('增幅', 'v'), ('编织一次', 'g'), ('升华天赋', 'g')):
            item = {'t': text, 'x': 0.8, 'y': 0.8}
            self.assertTrue(self.refused([item], item, key))

    def test_free_buttons_and_labels_are_left_alone(self):
        free = [
            {'t': t, 'x': 0.8, 'y': 0.1 * n} for n, t in enumerate(('前往', '领取', '全部领取', '已解锁', '未解锁', '铸造', '第二根源'), 1)
        ]
        for item in free:
            self.assertFalse(self.refused(free, item), item['t'])
        # 同一页上有要花费的按钮时，仍然可以按文字点击
        limits.check_click([*free, {'t': '编织一次', 'x': 0.2, 'y': 0.9}], 0.8, 0.1, named=True)

    def allowed(self, do, *given, **more):
        try:
            do(*given, **more)
        except Refused:
            return False
        return True

    def test_a_frame_without_any_text_allows_no_click_and_no_button_key(self):
        self.assertFalse(self.allowed(limits.check_click, [], 0.5, 0.5))
        keys = {key: self.allowed(limits.check_key, [], key) for key in ('space', 'f', 'esc', 'w')}
        self.assertEqual(keys, {'space': False, 'f': False, 'esc': True, 'w': True})

    def test_a_dialog_is_confirmed_only_when_nothing_on_it_costs(self):
        def drawn(*texts):
            return [{'t': t, 'x': x / 1280, 'y': y / 720} for t, x, y in texts]

        yes, no = ('确定', 772, 417), ('取消', 512, 417)
        for free, items in (
            (True, drawn(('是否结束当前任务', 640, 342), no, yes)),
            (True, drawn(('提示', 640, 288), ('密函委托已刷新', 640, 342), ('确定', 640, 417))),
            (True, drawn(('获得物品', 640, 150), ('确认', 544, 587), ('使用消耗品', 740, 587))),
            (False, drawn(('是否消耗100月石刷新？', 640, 342), no, yes)),
            (False, drawn(('月石晶胚', 576, 475), no, yes)),
            (False, drawn(('消耗材料', 640, 342), no, yes)),
            (False, drawn(('是否消耗100月石刷新？', 640, 342), no, ('Space 确定', 772, 417))),
            (False, drawn(('是否消耗100月石刷新？', 640, 342), no, ('确认选择', 772, 417))),
            (False, drawn(('是否消耗100月石刷新？', 640, 342), no, ('确定(5)', 772, 417))),
        ):
            with self.subTest(items[0]['t']):
                button = next(i for i in items if limits.CONFIRM.fullmatch(i['t']))
                tries = [self.allowed(limits.check_click, items, button['x'], button['y'], named=named) for named in (True, False)]
                tries += [self.allowed(limits.check_key, items, key) for key in ('space', 'f')]
                self.assertEqual(set(tries), {free})
                self.assertTrue(self.allowed(limits.check_key, items, 'esc'))

    def test_buttons_that_use_items_are_refused_only_near_the_click(self):
        for text in ('使用', '使用消耗品', '提交', '升级', '突破', '强化', '萃取', '回收'):
            items = [{'t': text, 'x': 0.8, 'y': 0.8}, {'t': '类型', 'x': 0.08, 'y': 0.81}]
            self.assertFalse(self.allowed(limits.check_click, items, 0.8, 0.8, named=True), text)
            self.assertFalse(self.allowed(limits.check_click, items, 0.83, 0.81), text)
            self.assertTrue(self.allowed(limits.check_click, items, 0.08, 0.81), text)
            self.assertTrue(self.allowed(limits.check_key, items, 'space'), text)
        for text in ('不使用', '重铸回收器概率获取'):
            self.assertTrue(self.allowed(limits.check_click, [{'t': text, 'x': 0.5, 'y': 0.7}], 0.5, 0.7), text)

    def test_a_key_printed_on_such_a_button_is_refused_too(self):
        label, hint = {'t': '提交', 'x': 0.88, 'y': 0.93}, {'t': 'F', 'x': 0.83, 'y': 0.93}
        for items, key, free in (
            ([{**label, 't': 'Space 升级'}], 'space', False),
            ([{**label, 't': 'F提交'}], 'f', False),
            ([label, hint], 'f', False),
            ([label, hint], 'space', True),
            ([label, {**hint, 'x': 0.2}], 'f', True),
        ):
            with self.subTest(items[0]['t'], key=key, free=free):
                self.assertEqual(self.allowed(limits.check_key, items, key), free)

    def test_the_menus_can_still_be_walked_by_their_texts(self):
        refused = set()
        for items in screens.load_atlas().values():
            items = [i for i in items if not limits.spending([i])]
            refused |= {i['t'] for i in items if not self.allowed(limits.check_click, items, i['x'], i['y'], named=True)}
        self.assertEqual(refused, {'萃取'})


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
