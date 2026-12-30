# 用真正的 MaaFramework 跑中止步骤：停下来以后接着运行下一个任务，以及从各个界面返回大世界
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import numpy as np
from maa.context import ContextEventSink
from maa.controller import CustomController
from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition
from maa.resource import Resource
from maa.tasker import Tasker, TaskerEventSink

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402
import custom  # noqa: E402
import steps  # noqa: E402
from custom import message, mission, screen  # noqa: E402

import device  # noqa: E402
from src.device import anticheat  # noqa: E402
from src.device.maa import MaaDevice  # noqa: E402
from src.dna_ui.Defs import COORD  # noqa: E402
from src.run import record as R  # noqa: E402
from tests.support.still import shot, words  # noqa: E402

ESC, W = 27, ord('W')
CANCELLED = 6000


class Game(CustomController):
    """scenes 是 {画面名: (图, 文字, {输入: 下一个画面})}。

    输入是按键码，或者点的位置落在里面的 (x0, y0, x1, y1)。输入写成 'wait' 的画面，截过几次图以后自己变。
    """

    def __init__(self, scenes, at):
        self.scenes, self.at, self.path, self.sent, self.held, self.shots = scenes, at, [at], [], set(), 0
        super().__init__()

    def go(self, name):
        self.at, self.shots = name, 0
        self.path.append(name)

    def put(self, what, hit):
        self.sent.append(what)
        name = next((name for trigger, name in self.scenes[self.at][2].items() if trigger != 'wait' and hit(trigger)), None)
        if name:
            self.go(name)
        return True

    def screencap(self):
        self.shots += 1
        if self.shots > 3 and 'wait' in self.scenes[self.at][2]:
            self.go(self.scenes[self.at][2]['wait'])
        return self.scenes[self.at][0]

    def click(self, x, y):
        return self.put((x, y), lambda t: isinstance(t, tuple) and t[0] <= x <= t[2] and t[1] <= y <= t[3])

    def click_key(self, keycode):
        return self.put(keycode, lambda t: t == keycode)

    def touch_down(self, contact, x, y, pressure):
        return self.click(x, y)

    def key_down(self, keycode):
        self.held.add(keycode)
        return self.click_key(keycode)

    def key_up(self, keycode):
        self.held.discard(keycode)
        return True

    def connect(self):
        return True

    def request_uuid(self):
        return 'game'

    def get_features(self):
        return 0

    def inactive(self):
        return True

    def touch_up(self, contact):
        return True

    def start_app(self, intent):
        return False

    stop_app = input_text = start_app

    def swipe(self, *args):
        return False

    touch_move = scroll = relative_move = shell = swipe


class Dev(device.ContextDevice):
    """窗口只在 Windows 上有。"""

    def __init__(self, context, log):
        MaaDevice.__init__(self, context.tasker.controller, NS(), device.Reader(context), device.TEMPLATES, self.pause)
        self.context, self.say, self.latest, self.allow = context, log, None, None
        self.reader = screen.Reader(context)


class Focus(ContextEventSink):
    """节点自己写给用户的话。"""

    def __init__(self, said):
        super().__init__()
        self.said = said

    def on_raw_notification(self, context, msg, details):
        if isinstance(told := (details.get('focus') or {}).get(msg), str):
            self.said.append(told)


def kept(name):
    return shot(name), words(name)


def drawn(shade, *words):
    """没有图的界面，只给出上面的字。"""
    return np.full((720, 1280, 3), shade, np.uint8), [{'t': t, 'x': x / 1280, 'y': y / 720} for t, x, y in words]


def around(x, y, by=30):
    return x - by, y - by, x + by, y + by


def ref(at):
    return around(at[0] * 0.8, at[1] * 0.8)


HOME = {
    'world': (*drawn(60, ('Lv.80', 80, 691)), {ESC: 'main'}),
    'main': (*drawn(70, ('UID', 100, 60), ('商店', 900, 300)), {ESC: 'world'}),
}
RUN = {
    'run': (*drawn(80, ('当前轮次：3', 90, 200)), {ESC: 'menu'}),
    'menu': (*kept('esc_menu'), {around(1184, 680): 'ask'}),
    'ask': (*drawn(90, ('是否结束当前任务', 640, 342), ('取消', 512, 417), ('确定', 772, 417)), {around(772, 417): 'loading'}),
    'loading': (*drawn(20), {'wait': 'result'}),
    'result': (*kept('result_defence'), {ESC: 'world'}),
}
THEATRE = {
    'stage': (*kept('theatre_start'), {ESC: 'pause'}),
    'pause': (*kept('theatre_esc_menu'), {around(1183, 650): 'over'}),
    'over': (*kept('theatre_result_fail'), {around(1160, 674): 'lineup'}),
    'lineup': (*kept('start_screen_3'), {ESC: 'world'}),
}


def node(*following, action=None, reco=None, **more):
    acts = {'action': {'type': 'Custom', 'param': {'custom_action': action}}} if action else {}
    sees = {'recognition': {'type': 'Custom', 'param': {'custom_recognition': reco}}} if reco else {}
    return {'pre_delay': 0, 'post_delay': 0, 'rate_limit': 0, 'timeout': 300, 'next': list(following), **acts, **sees, **more}


class Fighting(CustomAction):
    """按住 W 一直走，直到被叫停。"""

    def __init__(self):
        super().__init__()
        self.busy = threading.Event()

    def run(self, context, argv):
        dev = Dev(context, lambda *_: None)
        message.progress(context, [(0, 5, '局'), (3, 20, '轮')])
        try:
            dev.key_down('w')
            self.busy.set()
            dev.sleep(30)
        except device.Stopped:
            message.progress(context, [(1, 5, '局')])
            message.result(context, 'nothing')
            return False
        finally:
            dev.key_up('w')
        return True


class Seeing(CustomRecognition):
    """在识别里报进度，各个扫描任务都是这样报的。"""

    def analyze(self, context, argv):
        for done in (1, 1, 2):
            message.progress(context, [(done, 3, '类')], until=12.5)
        return (0, 0, 1, 1)


class Ending(CustomAction):
    def run(self, context, argv):
        message.result(context, 'plan')
        return True


class Runner(TaskerEventSink):
    """像界面那样运行：中止时停下当前任务，在停止标记结束的通知里提交下一个。"""

    def __init__(self, following):
        super().__init__()
        self.following, self.events, self.posted, self.early = list(following), [], [], None

    def on_raw_notification(self, tasker, msg, details):
        entry, kind = details['entry'], msg.removeprefix('Tasker.Task.')
        self.events.append((entry, kind, details.get('status'), tasker.stopping))
        if entry == 'Fight' and kind != 'Starting' and self.early is None:
            self.early = tasker.post_task('Next').job_id
        if entry == 'MaaTaskerPostStop' and kind != 'Starting' and self.following:
            self.posted.append(tasker.post_task(self.following.pop(0)))


class Reports(ContextEventSink):
    def __init__(self):
        super().__init__()
        self.told = []

    def on_raw_notification(self, context, msg, details):
        told = (details.get('focus') or {}).get(msg)
        if isinstance(told, dict) and 'maadna' in told:
            self.told.append(told['maadna'])


class AbortTest(unittest.TestCase):
    def setUp(self):
        anticheat.tripped.clear()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data, self.record, self.trace = folder.name, steps.Record(), steps.Trace()
        self.record.set_up(self.data)
        self.trace.root = os.path.join(self.data, 'traces')
        for where, name, value in (
            (steps, 'trace', self.trace),
            (steps, 'record', self.record),
            (message, 'record', self.record),
            (message, 'trace', self.trace),
            (message, 'sent', message.Sent()),
            (device, 'record', self.record),
        ):
            patcher = patch.object(where, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        resource, self.game, self.tasker = Resource(), Game({'run': (*drawn(80), {})}, 'run'), Tasker()
        resource.post_bundle(str(check.BASE)).wait()
        self.fighting = Fighting()
        resource.register_custom_action('Fighting', self.fighting)
        resource.register_custom_action('Ending', Ending())
        resource.register_custom_recognition('Seeing', Seeing())
        resource.override_pipeline(
            {
                'Fight': node(action='Fighting'),
                'Next': node('Done', reco='Seeing'),
                'Done': node(action='Ending'),
                'AbortCleanup': node(on_error=[]),
            }
        )
        self.assertTrue(self.game.post_connection().wait().succeeded)
        self.tasker.bind(resource, self.game)
        self.reports = Reports()
        self.tasker.add_context_sink(steps_sink := steps.Steps())
        self.tasker.add_context_sink(self.reports)
        self.tasker.add_sink(tasks := steps.Tasks())
        self.sinks = steps_sink, tasks

    def stop(self, *following):
        """打到一半时停下，再依次运行 following。"""
        runner = Runner(following)
        self.tasker.add_sink(runner)
        self.fighting.busy.clear()
        job = self.tasker.post_task('Fight')
        self.assertTrue(self.fighting.busy.wait(10))
        self.assertEqual(self.game.held, {W})
        self.tasker.post_stop().wait()
        job.wait()
        end = time.monotonic() + 10
        while self.tasker.running or len(runner.posted) < len(following):
            self.assertLess(time.monotonic(), end)
            time.sleep(0.02)
        return runner

    def results(self):
        return [t['result'] for t in R.status(self.data, alive={os.getpid(): 'python'})['tasks']]

    def pages(self):
        names = sorted(os.listdir(self.trace.root))
        return [Path(self.trace.root, n, 'trace.html').read_text('utf-8') for n in names if '.' not in n]

    def test_the_next_task_runs_after_an_abort(self):
        runner = self.stop('Next')
        fight, marker, ran = runner.events[:2], runner.events[2:4], runner.events[4:]
        # 结束的通知是哪一种由动作的返回值决定，中止只看 status
        self.assertEqual([(e, s, stopping) for e, _, s, stopping in fight], [('Fight', None, False), ('Fight', CANCELLED, True)])
        self.assertEqual([(e, stopping) for e, _, _, stopping in marker], [('MaaTaskerPostStop', True), ('MaaTaskerPostStop', False)])
        self.assertEqual([(e, k) for e, k, *_ in ran], [('Next', 'Starting'), ('Next', 'Succeeded')])
        # 任务自己的结束通知里还不能提交
        self.assertEqual(runner.early, 0)
        self.assertTrue(runner.posted[0].wait().succeeded)
        self.assertEqual(self.game.held, set())

    def test_only_the_aborted_step_is_marked(self):
        self.stop('Next')
        self.assertEqual(self.results(), ['已中止', '完成'])
        found = R.status(self.data, alive={os.getpid(): 'python'})
        self.assertEqual((self.record.run['stopped'], found['stopping']), (False, False))
        self.assertEqual(R.summary(self.record.run)[0], 'MaaDNA：1 项完成，1 项已中止')
        aborted, following = self.pages()
        self.assertIn('任务已中止', aborted)
        self.assertNotIn('任务已停止', aborted)
        self.assertIn('任务完成', following)

    def test_a_stop_is_still_a_stop(self):
        self.stop()
        self.assertEqual((self.results(), self.record.run['stopped']), (['已停止'], True))
        self.assertIn('任务已停止', self.pages()[0])

    def test_the_cleanup_is_not_counted_as_a_step(self):
        self.stop('AbortCleanup')
        self.tasker.post_task('Next').wait()
        self.assertEqual(self.results(), ['已中止', '完成', '完成'])
        title, text = R.summary(self.record.run)
        self.assertEqual((title, text.count('\n')), ('MaaDNA：1 项完成，1 项已中止', 1))

    def test_a_stop_after_the_end_leaves_the_finished_task_alone(self):
        self.tasker.post_task('Next').wait()
        self.tasker.post_stop().wait()
        end = time.monotonic() + 5
        while not self.record.run['stopped']:
            self.assertLess(time.monotonic(), end)
            time.sleep(0.02)
        self.assertEqual(self.results(), ['完成'])
        self.assertIn('任务完成', self.pages()[0])

    def test_a_task_that_was_still_waiting_does_not_end_the_one_before(self):
        self.fighting.busy.clear()
        self.tasker.post_task('Next').wait()
        self.tasker.post_task('Fight')
        self.tasker.post_task('Next')
        self.assertTrue(self.fighting.busy.wait(10))
        self.tasker.post_stop().wait()
        self.assertEqual(self.results(), ['完成', '已停止'])

    def test_progress_and_results_reach_the_window(self):
        self.stop('Next')
        parts = lambda done: {'progress': {'parts': [{'done': done, 'total': 3, 'unit': '类'}], 'until': 12500}}
        fight = {'progress': {'parts': [{'done': 0, 'total': 5, 'unit': '局'}, {'done': 3, 'total': 20, 'unit': '轮'}], 'until': None}}
        # 没有变化时不再发，停止以后也不发
        self.assertEqual(self.reports.told, [fight, parts(1), parts(2), {'result': 'plan'}])
        self.assertFalse([page for page in self.pages() if 'AgentReport' in page or '进度和结果' in page])


class CleanupTest(unittest.TestCase):
    def setUp(self):
        anticheat.tripped.clear()
        self.addCleanup(anticheat.tripped.clear)
        screen.look.key, screen.look.booting = None, False
        self.quick = {}

    def clean(self, at, *more, entry='AbortCleanup', **settings):
        """从画面 at 开始运行 entry。"""
        scenes, said = dict(HOME), []
        for scene in more:
            scenes.update(scene)
        self.game = game = Game(scenes, at)

        def reader(context):
            def read(img, height, threshold=None):
                return [w for w in game.scenes[game.at][1] if w.get('cropped', False) == (img.shape[0] < 720)]

            return NS(read=read, line=device.Reader(context).line)

        quick = {n: {'post_delay': 30, 'rate_limit': 0} for n in check.load([])[0] if n.startswith(('Abort', 'Popup', '__Scene'))}
        # 点「退出」后要给确认弹窗留出时间
        quick['AbortCleanup'] = {'timeout': 3000}
        quick['AgentSettings'] = {'attach': settings}
        quick |= self.quick
        resource, tasker = Resource(), Tasker()
        resource.post_bundle(str(check.BASE)).wait()
        tell = lambda context, text, *_, **__: said.append(text)
        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', reader),
            patch.object(screen, 'say', tell),
            patch.object(mission, 'say', tell),
            patch.object(mission, 'ContextDevice', Dev),
        ):
            custom.register(resource, data)
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            tasker.add_context_sink(sink := Focus(said))
            began = time.monotonic()
            job = tasker.post_task(entry, quick).wait()
            self.assertLess(time.monotonic() - began, 60)
        del sink
        self.said = said
        return job.succeeded

    def home(self, *path):
        """走过这几个画面回到大世界，再打开一次主菜单确认已经出来。"""
        self.assertEqual(self.game.path, [*path, 'world', 'main', 'world'], self.said)
        self.assertEqual(self.game.held, set())

    def test_from_the_world_and_the_main_menu(self):
        self.assertTrue(self.clean('world'))
        self.home()
        self.assertTrue(self.clean('main'))
        self.assertEqual(self.game.path, ['main', 'world'])

    def test_the_first_check_opens_and_closes_the_main_menu(self):
        for at, path in (('world', ['world', 'main', 'world']), ('main', ['main', 'world'])):
            with self.subTest(at):
                self.assertTrue(self.clean(at, entry='CheckMain'), self.said)
                self.assertEqual((self.game.path, self.game.sent), (path, [ESC] * (len(path) - 1)))

    def test_the_first_check_fails_when_keys_do_not_reach_the_game(self):
        deaf = {'world': (*HOME['world'][:2], {})}
        with patch.dict(self.quick, SceneAnyEnterMainMenu={'timeout': 1500}):
            self.assertFalse(self.clean('world', deaf, entry='CheckMain'))
        self.assertIn('无法打开目标界面', ''.join(self.said))

    def test_a_run_is_given_up_at_once(self):
        self.assertTrue(self.clean('run', RUN), self.said)
        self.home('run', 'menu', 'ask', 'loading', 'result')

    def test_a_round_that_just_ended_is_settled(self):
        dialog = {'dialog': (*kept('action_dialog_defence'), {ref(COORD.ACTION_RETREAT): 'loading'})}
        self.assertTrue(self.clean('dialog', RUN, dialog), self.said)
        self.home('dialog', 'loading', 'result')

    def test_the_letter_reward_is_taken_first_and_nobody_is_waited_for(self):
        reward = {'reward': (*kept('letter_reward'), {ref(COORD.LETTER_REWARD_CONFIRM): 'run'})}
        self.assertTrue(self.clean('reward', RUN, reward, 密函奖励偏好='等待用户选择'), self.said)
        self.home('reward', 'run', 'menu', 'ask', 'loading', 'result')

    def test_no_letter_is_used_on_the_way_out(self):
        # 最前面的一格是「不使用」。第一次点击没有生效，选中的还是原来的密函
        no_letter = ref(((COORD.LETTER_FIRST[0] + COORD.LETTER_FIRST[2]) / 2 - COORD.LETTER_STEP, 390))
        confirm = ref(COORD.LETTER_INGAME_CONFIRM)
        picture, title = kept('letter_select_from_ingame')
        # 转盘中间的名称是放大后单独读的
        name = lambda *lines: title + [{'t': text, 'x': 0.5, 'y': y / 900, 'cropped': True} for text, y in lines]
        used = name(('密函：伊薇', 522))
        window = {
            'letter': (picture, used, {no_letter: 'still', confirm: 'spent'}),
            'still': (picture, used, {no_letter: 'none', confirm: 'spent'}),
            'none': (picture, name(('不使用', 523), ('无法获得密函奖励', 548)), {confirm: 'run'}),
            'spent': (*drawn(33), {}),
        }
        self.assertTrue(self.clean('letter', RUN, window), self.said)
        self.home('letter', 'still', 'none', 'run', 'menu', 'ask', 'loading', 'result')

    def test_a_round_dialog_that_closes_by_itself_is_not_the_end(self):
        dialog = {'dialog': (*kept('action_dialog_defence'), {'wait': 'run'})}
        self.assertTrue(self.clean('dialog', RUN, dialog), self.said)
        self.home('dialog', 'run', 'menu', 'ask', 'loading', 'result')

    def test_the_theatre(self):
        for at in THEATRE:
            with self.subTest(at):
                self.assertTrue(self.clean(at, THEATRE), self.said)
                self.home(*list(THEATRE)[list(THEATRE).index(at) :])

    def test_the_theatre_when_the_exit_asks_first(self):
        asks = {
            'pause': (*THEATRE['pause'][:2], {around(1183, 650): 'fading'}),
            # 弹窗是慢慢出来的，刚点完还读不到字
            'fading': (*drawn(33), {'wait': 'sure'}),
            'sure': (*kept('reset_confirm'), {around(772, 417): 'over', around(512, 417): 'pause'}),
        }
        self.assertTrue(self.clean('stage', THEATRE, asks), self.said)
        self.home('stage', 'pause', 'fading', 'sure', 'over', 'lineup')

    def test_the_theatre_when_the_question_is_already_open(self):
        sure = {'sure': (*RUN['ask'][:2], {around(772, 417): 'over'})}
        self.assertTrue(self.clean('sure', THEATRE, sure), self.said)
        self.home('sure', 'over', 'lineup')

    def test_a_question_left_open_is_cancelled(self):
        restart = {'restart': (*kept('theatre_restart_confirm'), {around(772, 417): 'stage', around(512, 417): 'pause'})}
        self.assertTrue(self.clean('restart', THEATRE, restart), self.said)
        self.home('restart', 'pause', 'over', 'lineup')

    def test_moon_hunter(self):
        scenes = {
            'stage': (*kept('syr_hud'), {ESC: 'pause'}),
            'pause': (*kept('theatre_esc_menu'), {around(1183, 650): 'sure'}),
            'sure': (*kept('reset_confirm'), {around(772, 417): 'over'}),
            'over': (*kept('syr_result'), {around(742, 632): 'lineup', around(542, 632): 'stage'}),
            'lineup': (*kept('syr_start'), {ESC: 'world'}),
        }
        self.assertTrue(self.clean('stage', scenes), self.said)
        self.home(*scenes)

    def test_a_menu_that_never_opens_ends_with_a_message(self):
        dead = {'world': (*HOME['world'][:2], {})}
        self.assertFalse(self.clean('world', dead))
        self.assertEqual(self.game.sent, [ESC] * 8)
        self.assertIn('无法打开游戏菜单，未能返回大世界。请检查游戏画面', self.said)

    def test_an_unknown_screen_ends_with_a_message(self):
        self.assertFalse(self.clean('silent', {'silent': (*drawn(33), {})}))
        self.assertIn('未能返回大世界。请手动退出当前界面', self.said)

    def test_nothing_is_pressed_after_an_anti_cheat_message(self):
        anticheat.tripped.set()
        self.clean('run', RUN)
        self.assertEqual(self.game.sent, [])


if __name__ == '__main__':
    unittest.main()
