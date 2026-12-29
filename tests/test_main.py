# agent 进程的启动
import os
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent')]

import main  # noqa: E402
from maa.agent.agent_server import AgentServer  # noqa: E402
from maa.tasker import Tasker  # noqa: E402


class MainTest(unittest.TestCase):
    def start(self, data, platform):
        """像界面那样启动，返回运行任务时最后一次设置的电源状态和设置它的线程。"""
        power, during = [], []
        windows = Mock()
        windows.kernel32.SetThreadExecutionState = lambda state: power.append((state, threading.current_thread()))
        with (
            patch.multiple(
                AgentServer,
                start_up=Mock(return_value=True),
                join=lambda: during.extend(power[-1:]),
                shut_down=Mock(),
                register_custom_action=Mock(),
                register_custom_recognition=Mock(),
                add_context_sink=Mock(),
                add_tasker_sink=Mock(),
            ),
            patch.object(Tasker, 'set_log_dir'),
            patch.object(sys, 'argv', ['main.py', 'test']),
            patch.object(sys, 'platform', platform),
            patch.object(main.ctypes, 'windll', windows, create=True),
            patch.dict(os.environ, PI_USER_DATA_DIR=data),
        ):
            main.main()
        return during

    def test_windows_stays_awake_while_tasks_run(self):
        with tempfile.TemporaryDirectory() as data:
            self.assertEqual(self.start(data, 'win32'), [(0x80000003, threading.main_thread())])
            self.assertEqual(self.start(data, 'darwin'), [])


if __name__ == '__main__':
    unittest.main()
