# 智能体会话：排队、拦截、录制，以及什么情况下会话会结束
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace as NS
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
from src.session.recording import DONE, LEFT, TAKEN, TROUBLE, Recording  # noqa: E402
from src.session.session import PLACES, Session, pick  # noqa: E402
from src.session.tools import Tools  # noqa: E402

SHOP = [('商城', 0.1, 0.05), ('购买', 0.8, 0.9), ('确定', 0.6, 0.6), ('外观', 0.1, 0.3)]
MISSION = [('驱离', 0.04, 0.27), ('地图', 0.5, 0.5)]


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
        self.sent.append(('scroll', x, y, notches))

    def turn(self, dx, dy):
        self.sent.append(('turn', dx, dy))

    def settle(self, before):
        return False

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
        self.assertEqual((said['agent'], said['goal'], said['state'], said['why']), ('测试', '看看', DONE, '看完了'))
        self.assertEqual((step['why'], step['action']['text']), ('看外观', '外观'))
        for side in ('before', 'after'):
            self.assertTrue(os.path.exists(os.path.join(self.root, said['id'], step[side]['shot'])))

    def test_text_missed_in_one_frame_is_looked_for_again(self):
        read, frames = self.phone.ocr, []

        def ocr(img, threshold=None):
            frames.append(time.monotonic())
            return read(img) if frames[-1] - frames[0] > 0.4 else [i for i in read(img) if i['t'] != '外观']

        self.phone.ocr = ocr
        self.session.ask(lambda: self.session.click('看外观', '外观'))
        self.assertEqual(self.phone.sent, [('click', 0.1, 0.3)])

    def call(self, name, **given):
        return Tools(NS(session=self.session)).call(name, {'session': self.session.id, 'why': '试试', **given})

    def test_every_place_leads_where_its_name_says(self):
        menus = ('协会', '吟游诗集', '声名', '铸造', '背包', '任务', '地图', '成就', '整备', '魔之匣', '陈列室')
        want = {
            '大世界': {'screen': 'world'},
            '主菜单': {'screen': 'main_menu'},
            '委托：委托': {'screen': 'commission', 'tab': '委托'},
            '委托：夜航手册': {'screen': 'commission', 'tab': '夜航手册'},
            '委托：委托密函': {'screen': 'commission', 'tab': '委托密函'},
            # 主菜单里的「历练」打开的是手册，不会被认成普通的菜单界面
            '历练': {'screen': 'book', 'section': '今日行程'},
            # 文字识别总把「魇」读成「魔」
            '历练：梦魇残声': {'screen': 'book', 'section': '梦魔残声'},
            '历练：歧路足音': {'screen': 'book', 'section': '歧路足音'},
            **{name: {'screen': 'menu', 'name': name} for name in menus},
        }
        self.assertEqual(set(PLACES), set(want))
        with mock.patch.object(self.session.nav, 'go') as go:
            for place, goal in want.items():
                self.assertNotIn('isError', self.call('go_to', place=place), place)
                self.assertEqual(go.call_args.args[0].goal(), goal, place)
            self.assertIn('可前往：大世界、主菜单', self.call('go_to', place='外观')['content'][0]['text'])
        self.assertEqual(go.call_count, len(want))

    def test_going_somewhere_never_gives_up_a_run(self):
        with mock.patch.object(self.session.nav, 'go') as go:
            for texts in (MISSION, [('委托完成', 0.5, 0.1), ('再次进行', 0.8, 0.9)], [('是否结束当前任务', 0.5, 0.5)]):
                self.phone.texts = texts
                self.assertIn('正在关卡中', self.call('go_to', place='协会')['content'][0]['text'], texts)
        go.assert_not_called()

    def test_every_tool_sends_what_was_asked_within_its_limits(self):
        self.phone.texts = MISSION
        for name, given, sent in (
            ('click', {'text': '地图'}, ('click', 0.5, 0.5)),
            ('click', {'x': 0.2, 'y': 0.3}, ('click', 0.2, 0.3)),
            ('press_key', {'key': 'W', 'hold': 60}, ('key', 'w', 5)),
            ('scroll', {'x': 0.2, 'y': 0.3, 'notches': -50}, ('scroll', 0.2, 0.3, -20)),
            ('turn_camera', {'dx': 9999, 'dy': -5}, ('turn', 3000, -5)),
        ):
            with self.subTest(name):
                self.assertEqual(len(self.call(name, **given, picture=True)['content']), 2)
                self.assertEqual(self.phone.sent, [sent])
                self.phone.sent.clear()

    def test_the_camera_is_turned_only_in_play(self):
        self.assertIn('才能转动视角', self.call('turn_camera', dx=5, dy=5)['content'][0]['text'])
        self.assertEqual(self.phone.sent, [])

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

    def test_stopping_answers_the_requests_still_waiting(self):
        free, answers = threading.Event(), []

        def slow():
            free.wait(5)
            self.phone.stop = True
            return self.session.look()

        def ask(do):
            try:
                answers.append(self.session.ask(do, timeout=5))
            except Refused as e:
                answers.append(str(e))

        asking = [threading.Thread(target=ask, args=(do,)) for do in (slow, lambda: self.session.look(), lambda: self.session.look())]
        for thread in asking:
            thread.start()
        end = time.monotonic() + 5
        while self.session.job is None or self.session.jobs.qsize() < 2:
            self.assertLess(time.monotonic(), end)
            time.sleep(0.005)
        free.set()
        for thread in asking:
            thread.join(5)
        self.assertEqual(answers, ['会话已结束：用户已接管游戏'] * 3)

    def test_stopping_after_the_agent_finished_keeps_its_summary(self):
        def finish_then_stop():
            self.session.leave('好了')
            self.phone.stop = True
            return self.session.look()

        with self.assertRaisesRegex(Refused, '好了'):
            self.session.ask(finish_then_stop, timeout=5)
        self.thread.join(5)
        self.assertEqual((self.recorded()['state'], self.recorded()['why']), (DONE, '好了'))

    def test_anti_cheat_ends_everything_until_the_app_restarts(self):
        self.phone.texts = [('反作弊组件异常', 0.5, 0.5)]
        with self.assertRaises(Refused):
            self.session.ask(lambda: self.session.click('', x=0.5, y=0.5))
        self.thread.join(5)
        self.assertIsInstance(self.raised[0], anticheat.AntiCheat)
        self.assertEqual((self.recorded()['state'], self.phone.sent), (TROUBLE, []))
        with self.assertRaisesRegex(Refused, '反作弊'):
            limits.check_screen([], 'world')

    def test_anti_cheat_at_the_edge_of_an_unknown_screen_counts_too(self):
        self.phone.texts = [('反作弊组件异常', 0.5, 0.05)]
        with self.assertRaises(Refused):
            self.session.ask(lambda: self.session.click('', x=0.5, y=0.5))
        self.thread.join(5)
        self.assertEqual((self.recorded()['state'], self.phone.sent), (TROUBLE, []))
        self.assertTrue(anticheat.tripped.is_set())

    def test_login_is_left_to_the_user(self):
        self.phone.texts = [('请输入密码', 0.5, 0.5), ('登录', 0.5, 0.7)]
        with self.assertRaisesRegex(Refused, '登录'):
            self.session.ask(lambda: self.session.click('', '登录'))
        self.assertEqual(self.phone.sent, [])

    def test_an_idle_session_gives_the_game_back(self):
        with mock.patch('src.session.session.IDLE', 0):
            self.thread.join(5)
        self.assertFalse(self.thread.is_alive())
        self.assertEqual(self.recorded()['state'], LEFT)

    def test_input_stops_once_the_session_is_leaving(self):
        with mock.patch.object(self.phone, 'thumb', side_effect=lambda: self.session.leave('好了')):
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
        began, free = threading.Event(), threading.Event()

        def slow():
            began.set()
            free.wait(5)

        self.addCleanup(free.set)
        with mock.patch.object(self.phone, 'thumb', slow):
            # 第一次停在点击之前，第二次还在排队
            for text in ('外观', '商城'):
                with self.assertRaisesRegex(Refused, '操作超时'):
                    self.session.ask(lambda text=text: self.session.click('', text), timeout=0.1)
                self.assertTrue(began.wait(5))
            free.set()
            self.session.ask(lambda: self.session.look())
        self.assertEqual(self.phone.sent, [])
        self.assertEqual([s['action'].get('text') for s in self.recorded()['steps']], ['外观', None])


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

    def test_keys_and_positions_outside_the_game_are_refused(self):
        plain = [{'t': '外观', 'x': 0.1, 'y': 0.3}]
        self.assertEqual([key for key in ('enter', 'lalt', 'win', 'f12', 'g') if self.allowed(limits.check_key, plain, key)], ['g'])
        spots = ((-0.1, 0.5), (0.5, 1.1), (0.5, 0.5))
        self.assertEqual([at for at in spots if self.allowed(limits.check_click, plain, *at)], [(0.5, 0.5)])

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
            ([{**label, 't': 'G 升级'}], 'g', False),
            ([{**label, 't': 'G 升级'}], 'w', True),
            ([label, {**hint, 't': 'V'}], 'v', False),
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
        phone = Phone([('UID123456789', 0.5, 0.98), ('987654321', 0.7, 0.5), ('外观', 0.1, 0.3), ('退出', 0.8, 0.98)])
        with tempfile.TemporaryDirectory() as root:
            session = Session('测试', '看看', Recording('测试', '看看', root=root))
            session.device, session.nav = phone, mock.Mock(atlas={})
            value, img = session.look()
            told = json.dumps(value) + json.dumps(recording.read(root, session.recording.id))
        self.assertNotIn('123456789', told)
        self.assertNotIn('987654321', told)
        self.assertEqual([i['t'] for i in value['texts']], ['外观', '退出'])
        self.assertEqual([int(img[int(y * 90), int(x * 160)].max()) for x, y in ((0.5, 0.98), (0.7, 0.5), (0.1, 0.3))], [0, 0, 200])

    def test_the_nearest_of_several_is_picked_only_when_asked(self):
        items = [{'t': '领取', 'x': 0.8, 'y': y} for y in (0.2, 0.5)]
        with self.assertRaisesRegex(Refused, '2 处'):
            pick(items, '领取')
        self.assertEqual(pick(items, '领取', 0.8, 0.45)['y'], 0.5)


if __name__ == '__main__':
    unittest.main()
