# agent 进程的启动
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent')]

import main  # noqa: E402
from custom import notify  # noqa: E402
from maa.agent.agent_server import AgentServer  # noqa: E402
from maa.tasker import Tasker  # noqa: E402


class MainTest(unittest.TestCase):
    def start(self, data, platform='win32', connects=True, told=True):
        """像界面那样启动，返回运行任务时最后一次设置的电源状态和设置它的线程。told 是界面有没有说数据放在哪里。"""
        power, during, self.order = [], [], []

        def join():
            self.order.append('join')
            during.extend(power[-1:])

        windows = Mock()
        windows.kernel32.SetThreadExecutionState = lambda state: power.append((state, threading.current_thread()))
        with (
            patch.multiple(
                AgentServer,
                start_up=Mock(return_value=connects),
                join=join,
                shut_down=lambda: self.order.append('shut_down'),
                register_custom_action=Mock(),
                register_custom_recognition=Mock(),
                add_context_sink=Mock(),
                add_tasker_sink=Mock(),
            ),
            patch.object(Tasker, 'set_log_dir'),
            patch.object(sys, 'argv', ['main.py', 'test']),
            patch.object(sys, 'platform', platform),
            patch.object(main.ctypes, 'windll', windows, create=True),
            patch.object(main, 'ROOT', os.path.join(data, 'app') if told else data),
            patch.dict(os.environ, PI_USER_DATA_DIR=data if told else ''),
            patch.object(notify, 'finished', lambda: self.order.append('finished')),
        ):
            main.main()
        return during

    def test_windows_stays_awake_while_tasks_run(self):
        with tempfile.TemporaryDirectory() as data:
            self.assertEqual(self.start(data, 'win32'), [(0x80000003, threading.main_thread())])
            self.assertEqual(self.start(data, 'darwin'), [])

    def test_the_notice_is_sent_after_the_run_and_before_the_window_lets_go(self):
        with tempfile.TemporaryDirectory() as data:
            self.start(data)
            self.assertEqual(self.order, ['join', 'finished', 'shut_down'])
            with self.assertRaisesRegex(SystemExit, '无法与界面建立连接'):
                self.start(data, connects=False)
            self.assertEqual(self.order, [])

    def test_the_data_is_beside_the_program_when_the_window_does_not_say(self):
        for told in (True, False):
            with tempfile.TemporaryDirectory() as data:
                self.start(data, told=told)
                self.assertEqual(notify.record.path, os.path.join(data, 'config', 'run.json'))

    def test_only_old_files_in_the_debug_folder_are_deleted(self):
        now, day = time.time(), 24 * 3600
        with tempfile.TemporaryDirectory() as data:
            ages = {
                'debug/maafw.log': 0,
                'debug/maafw.bak.20261201.log': 8,
                'debug/mxu-agent-0-4312.log': 6,
                'debug/on_error/20261201_ClaimGuild.png': 8,
                'traces/20261201-080000/trace.html': 30,
                'config/run.json': 30,
                'elsewhere/old.log': 30,
            }
            for name, days in ages.items():
                path = os.path.join(data, *name.split('/'))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                open(path, 'w').close()
                os.utime(path, (now - days * day,) * 2)
            self.link(os.path.join(data, 'elsewhere'), os.path.join(data, 'debug', 'link'))
            self.start(data)
            left = {name for name in ages if os.path.exists(os.path.join(data, *name.split('/')))}
        self.assertEqual(set(ages) - left, {'debug/maafw.bak.20261201.log', 'debug/on_error/20261201_ClaimGuild.png'})

    @staticmethod
    def link(target, place):
        if sys.platform == 'win32':
            import _winapi

            _winapi.CreateJunction(target, place)
        else:
            os.symlink(target, place)


if __name__ == '__main__':
    unittest.main()
