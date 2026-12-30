# 识别和动作里出现异常：框架不能当作识别到或成功
import os
import shutil
import sys
import tempfile
import unittest

import numpy as np
from maa.controller import CustomController
from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition
from maa.resource import Resource
from maa.tasker import Tasker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import custom  # noqa: E402

from src.device import picture  # noqa: E402

TIMES = 40


class Game(CustomController):
    def connect(self):
        return True

    def request_uuid(self):
        return 'game'

    def get_features(self):
        return 0

    def screencap(self):
        return np.zeros((720, 1280, 3), np.uint8)


class Look(CustomRecognition):
    def analyze(self, context, argv):
        raise ValueError


class Act(CustomAction):
    def run(self, context, argv):
        raise ValueError


class CrashTest(unittest.TestCase):
    def setUp(self):
        resource, self.game, self.tasker = Resource(), Game(), Tasker()
        safe = custom.Safe(resource)
        safe.register_custom_recognition('Look', Look())
        safe.register_custom_action('Act', Act())
        still = {'pre_delay': 0, 'post_delay': 0, 'rate_limit': 0, 'timeout': 0}
        resource.override_pipeline(
            {
                'Seen': {'recognition': 'Custom', 'custom_recognition': 'Look', **still},
                'Done': {'action': 'Custom', 'custom_action': 'Act', **still},
            }
        )
        self.game.post_connection().wait()
        self.tasker.bind(resource, self.game)

    def test_a_crash_is_never_a_match_or_a_success(self):
        for entry in ('Seen', 'Done'):
            with self.subTest(entry):
                self.assertEqual([self.tasker.post_task(entry).wait().succeeded for _ in range(TIMES)], [False] * TIMES)


class PictureTest(unittest.TestCase):
    def test_a_folder_with_chinese_and_spaces(self):
        source = os.path.join(ROOT, 'src', 'nav', 'run_exit.png')
        with tempfile.TemporaryDirectory() as folder:
            inside = os.path.join(folder, '玩家 测试')
            os.mkdir(inside)
            copied = picture.read(shutil.copy(source, inside))
        self.assertTrue(np.array_equal(copied, picture.read(source)))
        self.assertGreater(copied.std(), 0)


if __name__ == '__main__':
    unittest.main()
