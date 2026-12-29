# MaaDNA 的 agent：认界面、红点只点该点的、反作弊停下、委托密函的局数和等待、运行记录
import html
import inspect
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, PropertyMock, patch

import cv2
import numpy as np
from maa.controller import CustomController
from maa.custom_action import CustomAction
from maa.resource import Resource
from maa.tasker import Tasker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402
import mcp  # noqa: E402
import steps  # noqa: E402
from custom import claim, inventory, message, mission, report, screen, session, settings  # noqa: E402
from steps import Record, Trace  # noqa: E402

from device import ContextDevice  # noqa: E402
from src.device import anticheat  # noqa: E402
from src.device.base import Device  # noqa: E402
from src.inventory.store import Store  # noqa: E402
from src.nav import screens  # noqa: E402
from src.run import record  # noqa: E402
from src.run.job import Failed, Played  # noqa: E402
from tests.telling import Reports  # noqa: E402

BLACK = np.zeros((720, 1280, 3), np.uint8)


def word(text, x, y):
    return {'t': text, 'x': x / 1280, 'y': y / 720}


def with_dot(x, y):
    """在 (x, y) 画一个红点。"""
    img = BLACK.copy()
    img[y - 6 : y + 6, x - 6 : x + 6] = (40, 40, 230)
    return img


def seen(img, param, roi=(0, 0, 1280, 720), node='Node'):
    return NS(image=img, roi=roi, custom_recognition_param=param, node_name=node)


class Case(unittest.TestCase):
    def setUp(self):
        anticheat.tripped.clear()
        self.addCleanup(anticheat.tripped.clear)
        self.context = Mock()
        self.items = []
        for module in (screen, claim):
            patcher = patch.object(module, 'Reader', lambda context: NS(read=lambda img, height: list(self.items)))
            patcher.start()
            self.addCleanup(patcher.stop)
        screen.look.key, screen.look.booting = None, False


class ProjectFiles(unittest.TestCase):
    def test_every_number_a_task_offers_is_checked_by_the_agent(self):
        nodes, _ = check.load([])
        for file in (check.ASSETS / 'tasks').glob('*.json'):
            for option in json.loads(file.read_text('utf-8')).get('option', {}).values():
                for node, changes in option.get('pipeline_override', {}).items() if option['type'] == 'input' else ():
                    for name in changes.get('attach', {}):
                        if name not in settings.WORDS:
                            with self.subTest(node, name=name):
                                self.assertIsNotNone(settings.number(name, nodes[node]['attach'][name]))

    def test_keys_and_buttons_that_spend_are_never_in_a_claim_node(self):
        nodes, _ = check.load([])
        for name, node in nodes.items():
            if name.startswith('Claim'):
                for text in check.walk(node.get('recognition', {}), 'expected'):
                    # 这一项是用来认出要跳过的抽取活动的
                    if name != 'ClaimEventIsPull':
                        self.assertFalse([t for t in text for banned in claim.BANNED if banned in t], name)

    def test_every_task_looks_for_the_anticheat_message_first(self):
        nodes, _ = check.load([])
        tasks = [json.loads(p.read_text('utf-8')).get('task', []) for p in (check.ASSETS / 'tasks').glob('*.json')]
        entries = {t['entry'] for group in tasks for t in group}
        self.assertIn('ClaimMain', entries)
        # 领奖先进 __ClaimMenu，另外两个不操作游戏
        for entry in entries - {'ClaimMain', 'LiftStopMain', 'TestNoticeMain'} | {
            '__ClaimMenu',
            'SceneAnyEnterWorld',
            'SceneAnyEnterMainMenu',
        }:
            self.assertEqual(nodes[entry]['next'][0], '[JumpBack]PopupAntiCheat', entry)
        for name, node in nodes.items():
            if '[JumpBack]PopupBlankClose' in node.get('next', []):
                self.assertEqual(node['next'][0], '[JumpBack]PopupAntiCheat', name)


class ScreenTest(Case):
    def test_anticheat_message_stays_known_after_it_is_gone(self):
        self.items = [word('反作弊', 600, 300), word('4331003', 640, 340)]
        self.assertIsNone(screen.ScreenIs().analyze(self.context, seen(BLACK, '{"is": ["world", "unknown"]}')))
        self.items, screen.look.key = [], None
        self.assertIsNotNone(screen.ScreenIs().analyze(self.context, seen(BLACK, '{"is": ["anticheat"]}')))
        self.assertIsNone(screen.ScreenIs().analyze(self.context, seen(BLACK, '{"is": ["world", "unknown"]}')))

    def test_a_message_seen_before_stops_every_input(self):
        dev = ContextDevice.__new__(ContextDevice)
        dev.context, dev.allow = Mock(), None
        anticheat.tripped.set()
        with self.assertRaises(anticheat.AntiCheat):
            dev.before_input()

    def test_stop_everything_stops_the_tasker_and_fails(self):
        self.assertFalse(screen.StopEverything().run(self.context, None))
        self.context.tasker.post_stop.assert_called_once_with()


class FrameClockTest(unittest.TestCase):
    def test_a_frame_is_never_newer_than_the_end_of_the_one_before(self):
        real = Mock(return_value=0)
        clock = screen.FrameClock(real)

        def look(frame, node, start, end):
            real.return_value = start
            clock.look(frame, node)
            told, real.return_value = clock.now(), end
            clock.looked()
            return told

        self.assertEqual([look('a', 'Tab', 1, 1.1), look('a', 'Scroll', 1.1, 1.2)], [0, 0])
        clock.acting()
        self.assertEqual(clock.now(), 1.2)
        # 读这一帧用了两秒
        self.assertEqual([look('b', 'Tab', 3.2, 3.3), look('b', 'Scroll', 3.3, 3.4)], [1.2, 1.2])
        # 新的一帧和上一帧一模一样
        self.assertEqual([look('b', 'Tab', 3.5, 3.6), look('b', 'Scroll', 3.6, 3.7)], [3.4, 3.4])


class StuckTest(Case):
    def stuck(self, seconds):
        reco, img, clock = screen.StuckOn(), BLACK + 90, iter(range(seconds + 1))
        with patch.object(screen.time, 'monotonic', lambda: next(clock)):
            return [reco.analyze(self.context, seen(img, '{"seconds": 6}')) for _ in range(seconds + 1)]

    def test_only_after_a_while_and_never_while_the_game_starts(self):
        self.assertFalse(any(self.stuck(3)))
        self.assertTrue(any(self.stuck(7)))
        screen.look.booting = True
        self.assertFalse(any(self.stuck(7)))

    def test_time_spent_on_other_screens_does_not_count(self):
        reco, img, clock = screen.StuckOn(), BLACK + 90, iter((0, 60, 61))
        with patch.object(screen.time, 'monotonic', lambda: next(clock)):
            self.assertEqual([reco.analyze(self.context, seen(img, '{"seconds": 6}')) for _ in range(3)], [None] * 3)


class RedDotTest(Case):
    def find(self, img, param='{"offset": [-34, 25], "need": ["历练"]}', **k):
        self.context.get_task_job.return_value.job_id = 1
        return claim.RedDot().analyze(self.context, seen(img, param, **k))

    def setUp(self):
        super().setUp()
        claim.tapped.clear()
        claim.current[0] = 1

    def test_dot_next_to_the_wanted_word(self):
        self.items = [word('历练', 640, 360)]
        found = self.find(with_dot(674, 335))
        self.assertAlmostEqual(found.box[0] + 2, 640, delta=2)

    def test_other_words_and_spending_words_are_left_alone(self):
        self.items = [word('整备', 640, 360)]
        self.assertIsNone(self.find(with_dot(674, 335)))
        for banned in claim.BANNED:
            self.items = [word(banned, 640, 360)]
            self.assertIsNone(self.find(with_dot(674, 335), '{"offset": [-34, 25]}'), banned)

    def test_a_number_beside_the_dot_stands_for_the_name_before_it(self):
        def label(*items):
            return claim.label(claim.Screen(None, list(items)), 1192 / 1280, 406 / 720)

        number, below = word('190/100', 1178, 402), word('挑战博弈', 1130, 470)
        self.assertEqual(label(word('常规博弈', 1089, 402), number, below), '常规博弈')
        self.assertEqual(label(word('常规博弈', 1089, 402), word('190', 1146, 401), word('/100', 1200, 404), below), '常规博弈')
        self.assertEqual(label(number, below), '190/100')

    def test_a_dot_that_does_not_go_away_is_tapped_twice_only(self):
        self.items = [word('历练', 640, 360)]
        img = with_dot(674, 335)
        for _ in range(2):
            dot = self.find(img).detail['dot']
            claim.tapped.setdefault('Node', []).append(tuple(dot))
        self.assertIsNone(self.find(img))
        self.context.get_task_job.return_value.job_id = 2
        self.assertIsNotNone(claim.RedDot().analyze(self.context, seen(img, '{"offset": [-34, 25], "need": ["历练"]}')))

    def test_a_row_that_moved_is_known_by_its_name(self):
        self.items = [word('步入梦乡', 640, 360)]
        found = self.find(with_dot(674, 335), '{"offset": [-34, 25], "once": true}')
        reco = NS(best_result=NS(detail=found.detail))
        claim.TapDot().run(self.context, NS(custom_action_param='', reco_detail=reco, box=found.box, node_name='Node'))
        claim.forget({'forget': ['Node']})
        for same in ('步入梦乡', '步入梦', '步入梦乡·I', None):
            self.items = [word(same, 640, 260)] if same else []
            self.assertIsNone(self.find(with_dot(674, 235), '{"offset": [-34, 25], "once": true}'), same)
        self.items = [word('星耀纪念', 640, 260)]
        self.assertIsNotNone(self.find(with_dot(674, 235), '{"offset": [-34, 25], "once": true}'))

    def test_a_badge_needs_the_white_mark(self):
        self.items = [word('领取', 624, 349)]
        param = '{"offset": [-50, 14], "badge": true, "need": ["领取"]}'
        plain = with_dot(674, 335)
        self.assertIsNone(self.find(plain, param))
        plain[331:339, 673:675] = 255
        self.assertIsNotNone(self.find(plain, param))

    def test_a_badge_without_a_readable_reward_word_is_left_alone(self):
        nodes, _ = check.load([])
        param = nodes['ClaimEventBadge']['recognition']['param']['custom_recognition_param']
        self.assertTrue(param['need'])
        for text in ('', '升华天赋', '编织一次', '开启星耀赠礼', '前往领取', '购买奖励', '自选奖励'):
            self.items = [word(text, 624, 349)] if text else []
            self.assertIsNone(self.find(with_dot(674, 335), json.dumps({**param, 'badge': False})), text)
        for text in ('领取', '挑战博弈'):
            self.items = [word(text, 624, 349)]
            self.assertIsNotNone(self.find(with_dot(674, 335), json.dumps({**param, 'badge': False})), text)


class TapDotTest(Case):
    def test_a_new_page_starts_its_counts_again(self):
        claim.tapped.clear()
        claim.tapped['Badge'] = [(0, 0)]
        want = '{"forget": ["Badge"], "reset": ["All"]}'
        claim.TapDot().run(self.context, NS(custom_action_param=want, reco_detail=None, box=(0, 0, 4, 4), node_name='Entry'))
        self.assertEqual(claim.tapped, {})
        self.context.clear_hit_count.assert_called_once_with('All')


class HaltTest(Case):
    def test_stop_survives_a_new_process_until_the_user_lifts_it(self):
        with tempfile.TemporaryDirectory() as data:
            halt = screen.Halt()
            halt.set_up(data)
            self.assertFalse(anticheat.tripped.is_set())
            self.context.tasker.post_stop.side_effect = lambda: self.assertTrue(os.path.exists(halt.path))
            halt.now(self.context)
            self.context.tasker.post_stop.assert_called_once_with()
            anticheat.tripped.clear()
            screen.Halt().set_up(data)
            self.assertTrue(anticheat.tripped.is_set())
            halt.lift()
            self.assertFalse(anticheat.tripped.is_set())
            screen.Halt().set_up(data)
            self.assertFalse(anticheat.tripped.is_set())

    def test_a_message_first_seen_while_a_step_fails_locks_the_next_process(self):
        @mission.reported
        def run(action, context, argv):
            raise Failed('没有这个关卡')

        self.context.tasker.controller.cached_image = BLACK
        self.items = [word('检测到游戏环境异常(4331003)', 640, 340)]
        with tempfile.TemporaryDirectory() as data, patch.object(screen, 'halt', screen.Halt()) as halt:
            halt.set_up(data)
            self.assertFalse(run(None, self.context, None))
            anticheat.tripped.clear()
            screen.Halt().set_up(data)
            self.assertTrue(anticheat.tripped.is_set())


class ReportedTest(Case):
    def test_the_user_is_told_about_the_anti_cheat_before_everything_stops(self):
        # 不能真的在仓库里留下锁定标记
        self.assertIsNone(screen.halt.path)

        @mission.reported
        def run(action, context, argv):
            raise anticheat.AntiCheat([])

        calls = Mock()
        self.context.run_task.side_effect = lambda *a: calls.say()
        self.context.tasker.post_stop.side_effect = lambda: calls.stop()
        self.assertFalse(run(None, self.context, None))
        self.assertEqual([c[0] for c in calls.method_calls], ['say', 'stop'])


class LettersDoneTest(Case):
    def test_a_problem_fails_the_task_and_is_told(self):
        inventory.desk.job = NS(problem='持有数对不上')
        self.addCleanup(inventory.desk.start, None)
        with patch.object(mission, 'failed') as failed:
            self.assertFalse(inventory.LettersDone().run(self.context, None))
        self.assertIn('持有数对不上', failed.call_args.args[1])


class LiftStopTest(Case):
    def test_the_rest_of_the_queue_does_not_run(self):
        nodes, _ = check.load([])
        self.assertEqual(nodes['LiftStopMain']['next'], ['__LiftStopEnd'])
        self.assertEqual(nodes['__LiftStopEnd']['action']['param']['custom_action'], 'StopQueue')
        self.assertTrue(screen.StopQueue().run(self.context, None))
        self.context.tasker.post_stop.assert_called_once_with()


class AdviseTest(Case):
    def folder(self, **sections):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        store = Store(os.path.join(folder.name, 'inventory', 'inventory.json'))
        for name, items in sections.items():
            store.put(name, items=items)
        return folder.name

    def wedge(self, name, held, *sources):
        fields = {
            'tab': '角色',
            'color': '金',
            'kind': '角色',
            'stat': '攻击+1%',
            'cap': 5,
            'seen': held > 0,
            'craft': None,
            'letters': None,
        }
        return {**fields, 'name': name, 'held': held, 'from': list(sources)}

    def test_advice_is_told_and_the_page_is_written(self):
        folder = self.folder(wedges=[self.wedge('甲之一', 0, '浴血精锐士官 Lv.70')])
        with patch.object(report, 'say') as say, patch.object(report, 'attach', return_value={'金色魔之楔': 1}):
            self.assertTrue(report.Advise(folder).run(self.context, NS(node_name='AdviceMain')))
        said = [c.args[1] for c in say.call_args_list]
        self.assertIn('夜航手册｜Lv.70 「浴血精锐士官」，可能掉落 1 种所缺魔之楔：甲之一（金）', said)
        with open(os.path.join(folder, 'inventory', 'inventory.html'), encoding='utf-8') as f:
            self.assertIn('甲之一', f.read())

    def test_no_lists_yet(self):
        with patch.object(mission, 'failed') as told:
            self.assertFalse(report.Advise(self.folder()).run(self.context, NS(node_name='AdviceMain')))
        self.assertIn('还没有保存的清单', told.call_args.args[1])


class PlayTest(Case):
    def run_with(self, error):
        with (
            patch.object(mission, 'Session', side_effect=error),
            patch.object(mission, 'failed') as say,
            patch.object(mission.halt, 'now') as stop,
        ):
            good = mission.PlayMission('').run(self.context, NS(node_name='NightbookPlay'))
        return good, [c.args[1] for c in say.call_args_list], stop.called

    def test_an_error_is_explained_and_never_leaves_the_action(self):
        self.assertEqual(self.run_with(mission.Failed('没有这个关卡')), (False, ['没有这个关卡'], False))
        self.assertEqual(
            self.run_with(ValueError('x')), (False, ['程序内部错误，任务已停止。请将运行记录反馈给开发者，分享前先遮挡个人信息'], False)
        )
        self.assertEqual(self.run_with(mission.Stopped()), (False, [], False))

    def test_anticheat_in_combat_stops_the_queue(self):
        good, _, stopped = self.run_with(anticheat.AntiCheat(['4331003']))
        self.assertEqual((good, stopped), (False, True))

    def test_the_device_answers_everything_the_game_code_calls(self):
        from device import ContextDevice
        from src.device.base import Device

        for name, method in inspect.getmembers(Device, inspect.isfunction):
            mine = list(inspect.signature(getattr(ContextDevice, name)).parameters)
            if name != '__init__':
                with self.subTest(name):
                    self.assertFalse('NotImplementedError' in inspect.getsource(getattr(ContextDevice, name)))
                self.assertEqual(mine[: len(inspect.signature(method).parameters)], list(inspect.signature(method).parameters), name)


class LettersTest(Case):
    def play(self, results, most=5, patience=mission.END, use='游戏内顺序', names='', data='', column='角色'):
        calls = iter(results)
        self.asked, self.before = [], []
        session = NS(context=self.context, nav=Mock(), dev=NS(sleep=Mock()))
        session.call = lambda settings, before: self.before.append(before) or self.asked.append(settings) or next(calls)
        told = Reports(self)
        with patch.object(mission, 'say') as say:
            wanted = {'密函': column, '最多局数': most, '没有委托时': patience, '每局轮次': 9, '使用密函': use, '名称': names}
            good = mission.PlayLetters(data).play(session, wanted)
        self.told = told
        self.session, self.said = session, [c.args[1] for c in say.call_args_list]
        return good

    def test_letters_are_used_in_the_chosen_order(self):
        self.play([Played()], most=1)
        self.assertIsNone(self.session.letter_rank)
        self.play([Played()], most=1, use=mission.NAMED, names='煜明、止流')
        self.assertEqual(sorted(['苏乙', '止流', '煜明'], key=self.session.letter_rank), ['煜明', '止流', '苏乙'])
        with self.assertRaisesRegex(Failed, '请先展开'):
            self.play([Played()], use=mission.NAMED, names='、')

    def test_only_the_named_letters(self):
        self.play([Played()], most=1, use=mission.ONLY, names='煜明')
        self.assertEqual([self.session.letter_only(n) for n in ('煜明', '止流', '')], [True, False, None])
        # 只差一个字的魔之楔是两种密函
        self.play([Played()], most=1, use=mission.ONLY, names='中庭蛇之锋芒双刀')
        self.assertEqual([self.session.letter_only(f'中庭蛇之锋芒{n}') for n in ('双刀', '双枪')], [True, False])
        with self.assertRaisesRegex(Failed, '请先展开'):
            self.play([Played()], use=mission.ONLY)

    def test_named_letters_are_looked_for_in_every_column(self):
        gone = Played('没有指定的密函', skipped=True, letters_left=False)
        closed = Played('没有找到无尽委托', skipped=True)
        self.play([gone, Played(), closed, gone], use=mission.ONLY, names='甲', column='任意')
        self.assertEqual([a['密函'] for a in self.asked], ['角色', '武器', '武器', '魔之楔'])
        self.assertEqual(self.said[-1], '没有找到无尽委托。没有指定的密函。任务结束，共挑战 1 局')
        # 没有名称限制时，由导航自己逐栏找
        self.play([Played()], most=1, column='任意')
        self.assertEqual(len(self.asked), 1)

    def test_unfinished_letters_first_needs_the_inventory(self):
        with tempfile.TemporaryDirectory() as data:
            self.play([Played()], most=1, use=mission.UNFINISHED, data=data)
            self.assertIsNone(self.session.letter_rank)
            self.assertIn('还没有持有清单', self.said[0])
            Store(os.path.join(data, 'inventory', 'inventory.json')).put('characters', items={'煜明': {'finished': True}})
            self.play([Played()], most=1, use=mission.UNFINISHED, data=data)
            self.assertEqual(sorted(['煜明', '止流'], key=self.session.letter_rank), ['止流', '煜明'])

    def test_stops_at_the_cap(self):
        self.assertTrue(self.play([Played()] * 9, most=3))
        self.assertEqual(self.asked, [{'密函': '角色', '每局轮次': 9, '刷几次': 1}] * 3)
        self.assertEqual(self.before, [0, 1, 2])

    def test_a_run_left_halfway_counts_towards_the_cap(self):
        self.assertTrue(self.play([Played(spent=2)] * 9, most=3))
        self.assertEqual(self.before, [0, 2])

    def test_ends_when_letters_run_out(self):
        gone = Played('「角色」密函已用完', skipped=True, letters_left=False)
        for patience in (mission.END, mission.ONCE, '一直等待'):
            self.assertTrue(self.play([Played(rounds=10), gone], patience=patience))
            self.assertEqual(self.said, ['委托密函：已挑战 1/5 局，本局 10 轮', '「角色」密函已用完。任务结束，共挑战 1 局'])
            self.assertEqual((self.told.parts, self.told.results), ([[(1, 5, '局')]], ['no_letters']))

    def test_waits_for_the_next_hour_as_chosen(self):
        nothing = Played('没有找到无尽委托', skipped=True)
        for patience, results, waits in (
            (mission.END, [nothing], 0),
            (mission.ONCE, [nothing] * 2, 1),
            (mission.ONCE, [nothing, Played(), nothing, nothing], 2),
            ('一直等待', [nothing] * 4 + [Played()], 4),
        ):
            with self.subTest(patience, waits=waits):
                self.assertTrue(self.play(results, most=1 if patience == '一直等待' else 5, patience=patience))
                self.assertEqual((self.session.dev.sleep.call_count, len(self.asked)), (waits, len(results)))
                self.assertEqual(sum('没有找到无尽委托。将在 ' in text for text in self.said), waits)
                # 等待时告诉界面等到什么时候，等完就清掉
                self.assertEqual(sum(until is not None for until in self.told.until), waits)
                self.assertIsNone([None, *self.told.until][-1])
                self.assertEqual(self.told.results, [] if patience == '一直等待' else ['no_mission'])

    def test_until_refresh_is_a_minute_after_the_hour(self):
        self.assertEqual(mission.until_refresh(now=7200), 3660)
        self.assertEqual(mission.until_refresh(now=7200 + 3540), 120)


class SettingsTest(Case):
    def read(self, **given):
        self.context.get_node_data.return_value = {'attach': given}
        self.context.tasker.resource.get_node_data.return_value = {'attach': {'刷几次': 1, '技能1_释放后等待': 0, settings.ROUNDS: ''}}
        return settings.attach(self.context, 'Node')

    def test_numbers_are_converted_and_a_cleared_one_is_the_default(self):
        self.assertEqual(
            self.read(刷几次='05', 技能1_释放后等待='1.5', 等级='Lv.65'), {'刷几次': 5, '技能1_释放后等待': 1.5, '等级': 'Lv.65'}
        )
        self.assertEqual(self.read(刷几次='', 技能1_释放后等待=''), {'刷几次': 1, '技能1_释放后等待': 0})
        self.assertEqual(self.read(刷几次='不限'), {'刷几次': 0})

    def test_a_wrong_one_names_the_field_and_the_range(self):
        for given, why in (
            ({'刷几次': '0'}, '「局数」应为 1 到 999 的整数'),
            ({'刷几次': '1.5'}, '「局数」应为 1 到 999 的整数'),
            ({'最多局数': '不限'}, '「最多局数」应为 1 到 999 的整数'),
            ({'重击长按时间': 'nan'}, '「按住时间（秒）」应为 0 到 9.9 的数字'),
            ({'技能2_释放频率': '-1'}, '「自动技能 2」的「释放间隔（秒）」应为 0 到 999 的整数'),
            ({settings.ROUNDS: '三'}, '「轮次」应为用顿号隔开的数字'),
        ):
            with self.subTest(given), self.assertRaisesRegex(Failed, why):
                self.read(**given)

    def test_the_rounds_for_a_manual(self):
        for text in ('', '3', '3、5、8', '3, 5'):
            self.assertEqual(self.read(**{settings.ROUNDS: text}), {settings.ROUNDS: text})


class SayTest(Case):
    def content(self, text, **more):
        message.say(self.context, text, **more)
        return self.context.run_task.call_args.args[1]['AgentSay']['focus']['Node.Action.Succeeded']

    def test_ordinary_text_is_left_alone(self):
        text = '「夜航手册」：已完成 1/5 局（共 10 轮），Lv.65'
        self.assertEqual(self.content(text), {'content': text, 'display': 'log'})

    def test_text_from_outside_is_shown_as_it_is(self):
        # 界面用这几条判断要不要当 Markdown、占位符、文件或网址
        for text in (
            '[1/3]',
            'a_b_c',
            '{x}',
            'foo.json',
            '<img src=x>',
            './a',
            'README',
            'https://a.b',
            '*粗*',
            'C:\\a',
            '$x',
            '读取 a.md',
        ):
            with self.subTest(text):
                shown = self.content(text)['content']
                self.assertEqual(html.unescape(shown), text)
                self.assertNotRegex(shown, r'^\.{1,2}/|^https?://|^\$|\.(md|txt|json|html?)$|^[\w./\\-]+$|\{\w+\}|[\\*_`\[\]!<]')

    def test_where_it_shows_and_what_is_added(self):
        self.assertEqual(self.content('a', display=['log', 'dialog'], extra='<b>'), {'content': '&#97;<b>', 'display': ['log', 'dialog']})


class RunProgressTest(Case):
    def tell(self, runs, most=None):
        told, player = Reports(self), object.__new__(mission.Session)
        vars(player).update(context=self.context, most=most, dev=NS(log=Mock()), nav=None, common={}, keys={})
        vars(player).update(quiet=(), letter_rank=None, letters=[], letter_only=None)
        with patch.object(mission, 'RunLoop') as loop, patch.object(mission, 'MissionControl'), patch.object(mission, 'Observer'):
            with patch.object(mission, 'Skills', create=True):
                player.loop(NS(runs=runs, rounds=20, element=None), {}, 0)
        tell = loop.call_args.kwargs['progress']
        for now in ((0, 0, 20), (0, 1, 20), (1, 0, 20)):
            tell(*now)
        return told.parts

    def test_runs_and_rounds(self):
        rounds = lambda n: (n, 20, '轮')
        self.assertEqual(self.tell(1), [[(0, 1, '局'), rounds(0)], [(0, 1, '局'), rounds(1)], [(1, 1, '局')]])
        self.assertEqual(self.tell(0)[-1], [(1, None, '局'), rounds(0)])
        self.assertEqual(self.tell(1, most=5)[-1], [(1, 5, '局'), rounds(0)])


class ReportTest(Case):
    def setUp(self):
        super().setUp()
        self.context.tasker.stopping = False
        patcher = patch.object(message, 'sent', message.Sent())
        patcher.start()
        self.addCleanup(patcher.stop)

    def sent(self):
        calls = [c.args for c in self.context.run_task.call_args_list]
        self.context.run_task.reset_mock()
        self.assertEqual({name for name, _ in calls} - {'AgentReport'}, set())
        return [change['AgentReport']['focus']['Node.Action.Succeeded']['maadna'] for _, change in calls]

    def test_only_what_changed_is_sent(self):
        for done in (0, 0, 1):
            message.progress(self.context, [(done, None, '局')])
        message.result(self.context, 'plan')
        message.result(self.context, 'plan')
        parts = lambda done: {'progress': {'parts': [{'done': done, 'total': None, 'unit': '局'}], 'until': None}}
        self.assertEqual(self.sent(), [parts(0), parts(1), {'result': 'plan'}])
        self.context.get_task_job.return_value.job_id = 'next'
        message.progress(self.context, [(1, None, '局')])
        self.assertEqual(self.sent(), [parts(1)])

    def test_the_total_is_never_passed_and_times_are_in_milliseconds(self):
        message.progress(self.context, [(7, 5, '局')], until=1.5)
        self.assertEqual(self.sent(), [{'progress': {'parts': [{'done': 5, 'total': 5, 'unit': '局'}], 'until': 1500}}])

    def test_nothing_is_sent_after_a_stop_or_from_an_agent_session(self):
        with patch.object(message.trace, 'entry', message.SESSION):
            message.result(self.context, 'plan')
        self.context.tasker.stopping = True
        message.result(self.context, 'plan')
        self.assertEqual(self.sent(), [])

    def test_a_report_that_cannot_be_sent_does_not_break_the_task(self):
        self.context.run_task.side_effect = RuntimeError('x')
        message.progress(self.context, [(1, 2, '局')])
        self.context.run_task.side_effect = None
        # 没有发出去的下次再发
        message.progress(self.context, [(1, 2, '局')])
        self.assertEqual(len(self.sent()), 2)


class FailedTest(Case):
    def test_the_reason_comes_with_one_covered_picture(self):
        with tempfile.TemporaryDirectory() as data, patch.object(steps, 'trace', Trace()) as trace:
            trace.root, trace.names = os.path.join(data, 'traces'), {'NightbookMain': '夜航 手册'}
            trace.begin('NightbookMain')
            self.context.tasker.controller.cached_image = BLACK + 255
            self.items = [word('历练', 640, 360)]
            with patch.object(screen, 'trace', trace), patch.object(message, 'trace', trace):
                screen.failed(self.context, '第 2 局失败')
                screen.failed(self.context, '再来一次')
            first, second = (
                c.args[1]['AgentSay']['focus']['Node.Action.Succeeded']['content'] for c in self.context.run_task.call_args_list
            )
            folder = os.path.basename(trace.folder)
            self.assertRegex(folder, r'^\d{8}-\d{6}-夜航手册$')
            self.assertEqual(first, f'第 2 局失败\n\n<img src="traces/{folder}/failure.jpg">\n\n完整记录：「traces/{folder}/trace.html」')
            self.assertEqual(second, '再来一次')
            picture = cv2.imdecode(np.fromfile(os.path.join(trace.folder, 'failure.jpg'), np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(picture.shape, (270, 480, 3))
        # 下面的 UID 和聊天盖住，中间看得见
        self.assertLess(picture[-6:, 10:300].max(), 60)
        self.assertGreater(picture[135, 240].min(), 200)

    def test_no_picture_is_no_reason_to_say_nothing(self):
        type(self.context.tasker.controller).cached_image = PropertyMock(side_effect=RuntimeError)
        self.assertFalse(screen.Fail().run(self.context, None))
        self.context.run_task.assert_called_once()


class AgentTest(Case):
    def test_an_agent_gets_the_game_only_while_the_task_runs(self):
        with tempfile.TemporaryDirectory() as data:
            running, stop = threading.Event(), threading.Event()

            class Dev:
                allow = None

                def sleep(self, seconds):
                    running.set()
                    if stop.wait(0.01):
                        raise session.Stopped

            dev, action = Dev(), session.ServeAgent(data)
            with patch.object(session, 'ContextDevice', lambda *_: dev), patch.object(session, 'say'):
                task = threading.Thread(target=action.run, args=(self.context, None))
                task.start()
                self.addCleanup(task.join, 5)
                self.addCleanup(stop.set)
                self.assertTrue(running.wait(5))
                mark = os.path.join(data, 'config', 'agent.json')

                def ask(name, **given):
                    answer = mcp.forward(name, given, mark)
                    return answer.get('isError', False), answer['content'][0]['text']

                bad, text = ask('start_session', agent='甲', goal='看看')
                self.assertFalse(bad, text)
                first = json.loads(text)['session']
                self.assertIsNotNone(dev.allow)
                self.assertIn('正在操作', ask('start_session', agent='乙', goal='看看')[1])
                self.assertFalse(ask('end_session', session=first, summary='好了')[0])
                second = json.loads(ask('start_session', agent='乙', goal='看看')[1])['session']
                self.assertNotEqual(first, second)
                stop.set()
                task.join(5)
                self.assertFalse(task.is_alive())
                self.assertEqual(ask('get_status'), (True, mcp.CLOSED))
                self.assertIsNone(dev.allow)


class Still(CustomController):
    """一直黑着的画面。"""

    def screencap(self):
        return BLACK

    def connect(self):
        return True

    def request_uuid(self):
        return 'still'

    def get_features(self):
        return 0

    def inactive(self):
        return True

    def nothing(self, *args):
        return False

    start_app = stop_app = click = swipe = touch_down = touch_move = touch_up = nothing
    click_key = input_text = key_down = key_up = relative_move = scroll = shell = nothing


class Blank(Device):
    def __init__(self, context, log):
        self.context, self.allow = context, None

    def frame(self):
        return BLACK

    def ocr(self, img, threshold=None):
        return []

    check_running, sleep = ContextDevice.check_running, ContextDevice.pause


class Told(CustomAction):
    def run(self, context, argv):
        message.say(context, '武器配方 [3] 个', extra='\n\n<img src="a.jpg">')
        return True


class Paid(CustomAction):
    def __init__(self):
        super().__init__()
        self.times = 0

    def run(self, context, argv):
        self.times += 1
        return True


def node(*following, action=None, **more):
    acts = {'action': {'type': 'Custom', 'param': {'custom_action': action}}} if action else {}
    return {'pre_delay': 0, 'post_delay': 0, 'rate_limit': 0, 'timeout': 300, 'next': list(following), **acts, **more}


class ScanTest(unittest.TestCase):
    """扫描任务由真正的 MaaFramework 在「智能体操作」里运行，节点是这里编的。"""

    def setUp(self):
        anticheat.tripped.clear()
        self.addCleanup(anticheat.tripped.clear)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.mark = os.path.join(folder.name, 'config', 'agent.json')
        patcher = patch.object(session, 'ContextDevice', Blank)
        patcher.start()
        self.addCleanup(patcher.stop)
        resource, self.game, self.tasker, self.paid = Resource(), Still(), Tasker(), Paid()
        for name, action in (
            ('ServeAgent', session.ServeAgent(folder.name)),
            ('StopEverything', screen.StopEverything()),
            ('Fail', screen.Fail()),
            ('Told', Told()),
            ('Paid', self.paid),
        ):
            resource.register_custom_action(name, action)
        resource.override_pipeline(
            {
                'SessionMain': node(action='ServeAgent'),
                'AgentSay': node(),
                # 用户在别处打开了购买，扫描里也不能走到
                'LetterPay': node(action='Paid'),
                'ForgeListMain': node('LetterPay', 'Once'),
                'Once': node('Told', max_hit=1),
                'Told': node(action='Told'),
                'InventoryMain': node('[JumpBack]Turn'),
                'Turn': node('Turned', post_delay=20),
                'Turned': node(focus={'Node.Action.Succeeded': '翻了一页'}),
                'WedgeListMain': node('Never', on_error=['Lost']),
                'Never': node(enabled=False),
                'Lost': node(action='Fail', focus={'Node.Action.Starting': '找不到魔之匣'}),
                'RosterMain': node(action='StopEverything'),
            }
        )
        self.assertTrue(self.game.post_connection().wait().succeeded)
        self.tasker.bind(resource, self.game)
        self.job = self.tasker.post_task('SessionMain')
        self.addCleanup(lambda: self.tasker.post_stop().wait())
        self.until(lambda: os.path.exists(self.mark))
        self.id = json.loads(self.ask('start_session', agent='甲', goal='看看'))['session']

    def until(self, true):
        end = time.monotonic() + 10
        while not true():
            self.assertLess(time.monotonic(), end)
            time.sleep(0.02)

    def ask(self, name, **given):
        return mcp.forward(name, given, self.mark)['content'][0]['text']

    def status(self):
        return json.loads(self.ask('get_status'))

    def scan(self, name):
        begun = self.ask('run_scan', session=self.id, why='', scan=name)
        self.assertIn('"running"', begun)

    def finished(self):
        self.until(lambda: not self.status()['scan']['running'])
        return self.status()['scan']

    def test_a_scan_can_be_run_again_and_never_pays(self):
        for _ in range(2):
            self.scan('forge')
            done = self.finished()
            self.assertTrue(done['succeeded'], done)
            self.assertEqual(done['lines'], ['武器配方 [3] 个'])
        self.assertEqual(self.paid.times, 0)
        self.assertIn('"screen"', self.ask('look', session=self.id, picture=False))

    def test_a_scan_that_fails_leaves_the_session_open(self):
        self.scan('wedges')
        done = self.finished()
        self.assertEqual((done['succeeded'], done['lines']), (False, ['找不到魔之匣']))
        self.assertIsNotNone(self.status()['session'])

    def test_ending_the_session_stops_the_scan_but_not_the_task(self):
        self.scan('letters')
        self.until(lambda: len(self.status()['scan']['lines']) > 3)
        self.assertIn('正在进行', self.ask('look', session=self.id))
        self.assertIn('正在操作', self.ask('start_session', agent='乙', goal='看看'))
        self.assertIn('recording', self.ask('end_session', session=self.id, summary='好了'))
        self.assertEqual((self.finished()['succeeded'], self.status()['scan']['why']), (False, '会话结束，扫描已中止。'))
        self.id = json.loads(self.ask('start_session', agent='乙', goal='看看'))['session']
        # 中止只影响那一次
        self.scan('forge')
        self.assertTrue(self.finished()['succeeded'])

    def test_the_user_stops_the_task_and_the_scan_with_it(self):
        self.scan('letters')
        self.tasker.post_stop().wait()
        self.assertTrue(self.job.done)
        self.assertEqual(self.ask('get_status'), mcp.CLOSED)

    def test_an_anti_cheat_message_during_a_scan_stops_everything(self):
        self.scan('roster')
        self.job.wait()
        self.assertTrue(anticheat.tripped.is_set())
        self.assertEqual(self.ask('get_status'), mcp.CLOSED)


class TaskEndTest(unittest.TestCase):
    def test_a_stopped_task_is_not_reported_as_done(self):
        with tempfile.TemporaryDirectory() as data, patch.object(steps, 'trace', Trace()) as trace:
            trace.root = data
            sink = steps.Tasks()
            for stop in (False, True):
                sink.on_raw_notification(None, 'Tasker.Task.Starting', {'entry': f'Claim{stop}'})
                page = os.path.join(trace.folder, 'trace.html')
                sink.on_raw_notification(None, 'Tasker.Task.Succeeded', {'entry': f'Claim{stop}', 'status': 6000 if stop else 3000})
                if stop:
                    sink.on_raw_notification(None, 'Tasker.Task.Starting', {'entry': 'MaaTaskerPostStop'})
                with open(page, encoding='utf-8') as f:
                    text = f.read()
                self.assertEqual(('任务完成' in text, '任务已停止' in text), (not stop, stop))


class RecordTest(unittest.TestCase):
    """真的框架，跑一个一直翻页的任务。"""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data, self.record, trace = folder.name, Record(), Trace()
        self.record.set_up(self.data)
        trace.root = os.path.join(self.data, 'traces')
        for where, name, value in ((steps, 'trace', trace), (steps, 'record', self.record), (message, 'record', self.record)):
            patcher = patch.object(where, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        resource, game, self.tasker = Resource(), Still(), Tasker()
        resource.override_pipeline(
            {
                'Pages': node('[JumpBack]Turn'),
                'Turn': node('Turned', post_delay=20),
                'Turned': node(focus={'Node.Action.Succeeded': '翻了一页'}),
                'Short': node(),
                'AgentSettings': node(enabled=False, attach={'通知地址': ' http://a/b '}),
            }
        )
        game.post_connection().wait()
        self.tasker.bind(resource, game)
        self.tasker.add_context_sink(steps.Steps())
        self.tasker.add_sink(steps.Tasks())

    def tasks(self):
        found = record.status(self.data, alive={os.getpid(): 'python'})
        return [(t['name'], t['result'], t['said']) for t in found['tasks']]

    def test_the_address_is_kept_through_tasks_without_settings(self):
        for override in ({}, {'AgentSettings': {'attach': {'通知地址': ''}}}):
            self.tasker.post_task('Short', override).wait()
        self.assertEqual(self.record.address, 'http://a/b')

    def test_a_request_from_elsewhere_stops_the_whole_list(self):
        jobs = [self.tasker.post_task(entry) for entry in ('Short', 'Pages', 'Short')]
        end = time.monotonic() + 10
        while len(self.tasks()) < 2 or not self.tasks()[1][2]:
            self.assertLess(time.monotonic(), end)
            time.sleep(0.02)
        self.assertEqual(self.tasks(), [('Short', '完成', ''), ('Pages', '运行中', '翻了一页')])
        self.assertEqual(self.record.address, 'http://a/b')
        with open(record.stop_mark(self.data), 'w'):
            pass
        for job in jobs:
            job.wait()
        while self.tasker.running or self.tasks()[-1][1] != '已停止':
            self.assertLess(time.monotonic(), end)
            time.sleep(0.02)
        self.assertEqual(self.tasks(), [('Short', '完成', ''), ('Pages', '已停止', '翻了一页')])
        self.assertTrue(self.record.run['stopped'])


class StepsTest(unittest.TestCase):
    def test_every_message_the_user_sees_is_in_the_page(self):
        with tempfile.TemporaryDirectory() as data, patch.object(steps, 'trace', Trace()) as trace:
            trace.set_up(data, os.path.join(ROOT, 'assets', 'resource', 'base', 'pipeline'))
            trace.begin('ClaimMain')
            page, sink = os.path.join(trace.folder, 'trace.html'), steps.Steps()
            context = NS(tasker=NS(controller=NS(cached_image=BLACK)), get_node_data=lambda _: None)
            nodes, _ = check.load([])
            told = [(name, msg, text) for name, node in nodes.items() for msg, text in node.get('focus', {}).items()]
            for name, msg, text in told:
                sink.on_raw_notification(context, msg, {'name': name, 'focus': {msg: {'content': text}}})
            sink.on_raw_notification(context, 'Node.Recognition.Succeeded', {'name': 'InWorld', 'focus': {}})
            with open(page, encoding='utf-8') as f:
                lines = f.read().splitlines()
        self.assertGreater(len(told), 20)
        for name, _, text in told:
            line = next(line for line in lines if text in line)
            self.assertEqual('class="bad"' in line, 'Fail' in json.dumps(nodes[name].get('action', '')), name)
        self.assertFalse([line for line in lines if '大世界</p>' in line])


class TracePictureTest(Case):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.trace = Trace()
        self.trace.root = folder.name
        patcher = patch.object(screen, 'trace', self.trace)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.trace.begin('ClaimMain')

    def covered(self, image):
        """存下来的图里，UID、聊天和名片是不是盖住了。"""
        self.trace.picture(image)
        saved = cv2.imread(os.path.join(self.trace.folder, f'{self.trace.count:04}.jpg'))
        h, w = saved.shape[:2]
        return [bool(saved[int(y * h), int(x * w)].max() < 40) for x, y in ((0.5, 0.98), (0.15, 0.97), (0.25, 0.07))]

    def test_chat_is_covered_except_in_missions_where_there_is_none(self):
        page = np.full((720, 1280, 3), 200, np.uint8)
        self.assertEqual(self.covered(page), [True, True, False])
        for name, (x0, y0, x1, y1), chat in (
            ('world_menu', screens.WORLD_MENU_BOX, True),
            ('run_exit', screens.RUN_EXIT_BOX, False),
        ):
            icon, played = cv2.imread(os.path.join(ROOT, 'src', 'nav', f'{name}.png')), page.copy()
            left, top, right, bottom = int(x0 * 1280), int(y0 * 720), int(x1 * 1280), int(y1 * 720)
            played[top:bottom, left:right] = cv2.resize(icon, (right - left, bottom - top))
            self.assertEqual(self.covered(played), [True, False, chat], name)

    def test_a_frame_that_was_read_is_covered_by_what_it_shows(self):
        menu = np.full((720, 1280, 3), 200, np.uint8)
        self.items = [word('UID 100000001', 250, 100), word('商店', 900, 400), word('Lv.60', 60, 690)]
        self.assertEqual(screen.look.at(self.context, menu)[0], 'main_menu')
        self.assertEqual(self.covered(menu), [True, False, True])
        self.items, world = [word('Lv.60', 60, 690)], menu - 10
        self.assertEqual(screen.look.at(self.context, world)[0], 'world')
        self.assertEqual(self.covered(world), [True, False, True])
        # 名片只在识别过的那一帧上盖住
        self.assertEqual(self.covered(menu), [True, True, False])


class TraceTest(unittest.TestCase):
    def test_page_lists_steps_with_pictures_and_old_ones_are_removed(self):
        with tempfile.TemporaryDirectory() as data:
            trace = Trace()
            trace.set_up(data, os.path.join(ROOT, 'assets', 'resource', 'base', 'pipeline'))
            for old in range(steps.KEEP + 10):
                os.makedirs(os.path.join(data, 'traces', f'2000{old:04}'))
            trace.begin('ClaimMain')
            folder = trace.folder
            trace.step('ClaimSpace', BLACK)
            trace.log('<b>')
            trace.end(record.DONE)
            with open(os.path.join(folder, 'trace.html'), encoding='utf-8') as f:
                page = f.read()
            self.assertIn('全部领取', page)
            self.assertIn('0001.jpg', page)
            self.assertIn('&lt;b&gt;', page)
            self.assertTrue(os.path.exists(os.path.join(folder, '0001.jpg')))
            self.assertEqual(len(trace.kept()), steps.KEEP)

    def test_the_window_can_find_the_folder_of_a_task(self):
        same_second = patch.object(steps.time, 'strftime', return_value='20260101-000000')
        with tempfile.TemporaryDirectory() as data, patch.object(steps, 'KEEP', 2), same_second:
            trace = Trace()
            trace.root = data
            found = []
            for task, entry in enumerate(('A', 'B', 'C'), 200000001):
                trace.begin(entry, task)
                found.append(os.path.basename(trace.folder))
                with open(os.path.join(data, 'index.json'), encoding='utf-8') as f:
                    listed = json.load(f)
            self.assertEqual([(t['task'], t['folder']) for t in listed], [(200000002, found[1]), (200000003, found[2])])
            self.assertLess(abs(listed[-1]['began'] - time.time()), 5)
            trace.begin('C', 200000004)
            self.assertEqual(os.path.basename(trace.folder), f'{found[-1]}-2')
            with open(os.path.join(data, 'index.json'), 'w') as f:
                f.write('{')
            trace.begin('D', 1)
            with open(os.path.join(data, 'index.json'), encoding='utf-8') as f:
                self.assertEqual([t['task'] for t in json.load(f)], [200000004, 1])

    def test_large_traces_are_removed_before_the_limit_of_folders(self):
        with tempfile.TemporaryDirectory() as data, patch.object(steps, 'SPACE', 250):
            trace = Trace()
            trace.root = data
            for day in range(1, 5):
                os.makedirs(os.path.join(data, f'2000010{day}'))
                with open(os.path.join(data, f'2000010{day}', '0001.jpg'), 'wb') as f:
                    f.write(bytes(100))
            trace.begin('ClaimMain')
            self.assertEqual(trace.kept()[:-1], ['20000103', '20000104'])

    def test_a_locked_page_does_not_stop_the_task_and_loses_nothing(self):
        with tempfile.TemporaryDirectory() as data:
            trace = Trace()
            trace.root = data
            trace.begin('ClaimMain')
            page = os.path.join(trace.folder, 'trace.html')
            with patch('builtins.open', side_effect=PermissionError(13, 'Permission denied')):
                trace.line('锁住时')
            trace.line('之后')
            with open(page, encoding='utf-8') as f:
                text = f.read()
            self.assertLess(text.index('锁住时'), text.index('之后'))
            self.assertEqual(text.count('锁住时'), 1)


if __name__ == '__main__':
    unittest.main()
