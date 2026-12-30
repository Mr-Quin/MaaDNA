# 用真正的 MaaFramework 运行每个任务：游戏窗口不是 16:9，或者中途关闭
import json
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import numpy as np
from maa.controller import CustomController
from maa.resource import Resource
from maa.tasker import Tasker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402
import custom  # noqa: E402
import steps  # noqa: E402
from custom import screen, window  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.run.record import FAILED, read, where  # noqa: E402

ENTRIES = {t['entry'] for f in (check.ASSETS / 'tasks').glob('*.json') for t in json.loads(f.read_text('utf-8')).get('task', [])}


class Game(CustomController):
    """size 是窗口的宽高。截过 left 张图以后窗口关闭，None 是一直开着。"""

    def __init__(self, size, left=None):
        self.size, self.left, self.inputs = size, left, []
        super().__init__()

    def connect(self):
        return True

    def connected(self):
        return self.left != 0

    def request_uuid(self):
        return 'game'

    def get_features(self):
        return 0

    def screencap(self):
        if self.left is not None:
            self.left = max(0, self.left - 1)
            if not self.left:
                return np.zeros((0, 0, 3), np.uint8)
        return np.full((self.size[1], self.size[0], 3), 60, np.uint8)

    def click(self, x, y):
        self.inputs.append((x, y))
        return True

    def click_key(self, keycode):
        self.inputs.append(keycode)
        return True


class GameWindowTest(unittest.TestCase):
    def run_task(self, entry, game, **override):
        """(结果, 最后一条消息)，和运行结束的通知里写的一样。"""
        anticheat.tripped.clear()
        screen.look.key = None
        resource, tasker = Resource(), Tasker()
        resource.post_bundle(str(check.BASE)).wait()
        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', lambda context: NS(read=lambda *_: [])),
        ):
            custom.register(resource, data)
            steps.record.set_up(data)
            steps.trace.set_up(data, str(check.BASE / 'pipeline'))
            game.set_screenshot_target_short_side(720)
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            tasker.add_context_sink(steps.Steps())
            tasker.add_context_sink(window.GameWindow())
            tasker.add_sink(steps.Tasks())
            tasker.post_task(entry, override)
            end = time.monotonic() + 10
            # 写完文件才算结束，不然临时文件夹可能删不掉
            while not (tasks := read(where(data))['tasks']) or tasks[-1]['ended'] is None:
                if time.monotonic() > end:
                    tasker.post_stop().wait()
                    self.fail('任务没有结束')
                time.sleep(0.01)
            self.assertFalse(steps.record.run['stopped'])
            return tasks[-1]['result'], tasks[-1]['said']

    def test_every_step_that_uses_the_game_fails_with_the_size(self):
        why = '游戏窗口的宽高比不是 16:9（当前为 1920×1200）。请在游戏设置中选择 16:9 的分辨率（如 1280×720），使用窗口模式时不要最大化窗口，然后重新运行任务'
        self.assertEqual(ENTRIES & window.NO_GAME, {'LiftStopMain', 'TestNoticeMain', 'AdviceMain'})
        for entry in sorted(ENTRIES - window.NO_GAME):
            with self.subTest(entry):
                game = Game((1920, 1200))
                self.assertEqual((self.run_task(entry, game), game.inputs), ((FAILED, why), []))

    def test_a_crash_while_reading_the_screen_fails_without_locking(self):
        """看不了画面时不操作，也不当作反作弊。"""
        broken = patch.object(screen.screens, 'classify', side_effect=AttributeError('no picture'))
        locked = patch.object(screen.halt, 'lock')
        for entry in sorted(ENTRIES - window.NO_GAME):
            with self.subTest(entry), broken as classify, locked as lock:
                game = Game((1280, 720))
                self.assertEqual((self.run_task(entry, game), game.inputs), ((FAILED, screen.CRASHED), []))
                classify.assert_called()
                lock.assert_not_called()

    def test_a_step_without_the_game_runs_at_any_size(self):
        _, said = self.run_task('AdviceMain', Game((1920, 1200)))
        self.assertIn('更新', said)

    def test_which_sizes_are_wide(self):
        for size in ((1280, 720), (1366, 768), (1920, 1080), (2560, 1440), (1360, 768)):
            self.assertTrue(window.is_wide(*size), size)
        for size in ((1920, 1200), (2560, 1080), (3440, 1440), (1920, 1017), (1024, 768)):
            self.assertFalse(window.is_wide(*size), size)

    def test_a_closed_window_is_the_reason(self):
        # 前一个有自己的失败说明，后一个没有
        for entry, waits in (('ClaimMain', 'SceneAnyEnterMainMenu'), ('FishingMain', 'FishingBegin')):
            with self.subTest(entry), patch.object(steps.record, 'said', wraps=steps.record.said) as said:
                found = self.run_task(entry, Game((1280, 720), left=3), **{waits: {'timeout': 500}})
                self.assertEqual(found, (FAILED, '游戏窗口已关闭'))
                texts = [c.args[0] for c in said.call_args_list]
                # 里外几层节点依次失败，不能一层说一遍
                self.assertNotIn(('游戏窗口已关闭', '游戏窗口已关闭'), list(zip(texts, texts[1:])))


if __name__ == '__main__':
    unittest.main()
