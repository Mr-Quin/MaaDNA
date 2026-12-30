import base64
import contextlib
import functools
import hashlib
import importlib.util
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from src.remote import host as H
from src.remote import link as L
from src.remote import package as P
from src.remote import ssh as S
from src.remote.client import Client
from src.remote.machines import MachineError, Machines, clean

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PC = {'name': 'pc', 'host': 'me@pc', 'folder': 'C:\\dna'}


def script_in(command):
    return base64.b64decode(command.split()[-1]).decode('utf-16-le')


def ended(code=0, out=b'', err=b''):
    return subprocess.CompletedProcess([], code, out, err)


def port(number):
    return {'state': H.OPEN, 'port': number}


CLOSED = {'state': H.CLOSED}


class Tunnel:
    stdin = None

    def __init__(self):
        self.code = None

    def poll(self):
        return self.code

    def terminate(self):
        self.code = 0

    def wait(self, timeout=None):
        return self.code


class Remote:
    """replies 是那台电脑依次的回答，用完后重复最后一个。"""

    def __init__(self, *replies):
        self.replies, self.asked, self.tunnels, self.alive = list(replies), [], [], True
        self.accepts = True

    def ask(self, machine, what):
        self.asked.append(what)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    def open_tunnel(self, host, local, port):
        self.port = port
        self.tunnels.append(Tunnel())
        self.tunnels[-1].code = None if self.accepts else 255
        return self.tunnels[-1]


def until(check):
    end = time.monotonic() + 5
    while not check():
        if time.monotonic() > end:
            raise AssertionError('等不到')
        time.sleep(0.005)


class LinkTest(unittest.TestCase):
    def start(self, *replies, install=None, alive=True, accepts=True):
        version = mock.patch.object(P, 'version', lambda: 'v0.3.0')
        version.start()
        self.addCleanup(version.stop)
        self.remote, self.now = Remote(*replies), 0
        self.remote.alive, self.remote.accepts = alive, accepts

        def sleep(seconds):
            self.now += seconds
            time.sleep(0.005)

        self.link = L.Link(
            self.remote.ask, self.remote.open_tunnel, install, lambda local: self.remote.alive, sleep=sleep, clock=lambda: self.now
        )
        self.addCleanup(self.link.disconnect)
        self.link.connect(PC)

    def reach(self, state):
        until(lambda: self.link.state()['state'] == state)

    def test_an_open_program_is_joined(self):
        self.start(port(5000))
        self.reach(L.CONNECTED)
        self.assertEqual((['open v0.3.0'], 5000), (self.remote.asked, self.remote.port))

    def installing(self, *problems):
        """安装时依次出的错，没有出错就是装好了。"""
        self.installed = 0

        def install(machine, say, stopped):
            self.installed += 1
            say('正在下载 MaaDNA：50%')
            if problems:
                raise problems[0]

        return install

    def test_a_computer_without_the_program_gets_it(self):
        self.start({'state': L.MISSING}, port(5000), install=self.installing())
        self.reach(L.CONNECTED)
        self.assertEqual((1, ['open v0.3.0', 'open']), (self.installed, self.remote.asked))

    def test_a_program_removed_after_installing_is_reported(self):
        self.start({'state': L.MISSING}, install=self.installing())
        self.reach(L.FAILED)
        self.assertIn('安全软件', self.link.state()['text'])

    def test_a_failed_install_is_reported(self):
        self.start({'state': L.MISSING}, install=self.installing(L.LinkError('没有空间')))
        self.reach(L.FAILED)
        self.assertEqual(('没有空间', ['open v0.3.0']), (self.link.state()['text'], self.remote.asked))

    def test_the_old_program_still_opens_when_the_update_fails(self):
        self.start({'state': H.OUTDATED}, port(5000), install=self.installing(L.LinkError('下载中断')))
        self.reach(L.CONNECTED)
        self.assertIn('下载中断', self.link.state()['note'])
        self.assertEqual(['open v0.3.0', 'open'], self.remote.asked)

    def test_an_unexpected_problem_does_not_stop_the_old_program(self):
        self.start({'state': H.OUTDATED}, port(5000), install=self.installing(ValueError('不是 JSON')))
        self.reach(L.CONNECTED)
        self.assertIn('不是 JSON', self.link.state()['note'])

    def test_an_older_program_that_stays_open_is_mentioned(self):
        for version, mentioned in (('v0.2.9', True), ('v0.3.0', False), ('v0.4.0', False)):
            self.start({**port(5000), 'version': version})
            self.reach(L.CONNECTED)
            self.assertEqual(mentioned, 'v0.2.9' in self.link.state()['note'], version)

    def test_cancelling_an_update_does_not_open_the_program(self):
        began, cancelled = threading.Event(), threading.Event()

        def install(machine, say, stopped):
            began.set()
            cancelled.wait(5)
            raise L.LinkError('已取消')

        self.start({'state': H.OUTDATED}, install=install)
        began.wait(5)
        self.link.disconnect()
        cancelled.set()
        self.link.thread.join(5)
        self.assertEqual((['open v0.3.0'], L.IDLE), (self.remote.asked, self.link.state()['state']))

    def test_a_dropped_connection_comes_back_without_opening_the_program(self):
        self.start(port(5000), L.LinkError('网络断了'), port(8000))
        self.reach(L.CONNECTED)
        self.remote.tunnels[0].code = 255
        until(lambda: self.link.state()['times'] == 2)
        self.assertEqual((['open v0.3.0', 'look', 'look'], 8000), (self.remote.asked, self.remote.port))

    def test_a_closed_program_ends_the_connection(self):
        self.start(port(5000), CLOSED)
        self.reach(L.CONNECTED)
        self.remote.alive = False
        self.reach(L.FAILED)
        self.assertIn('已关闭', self.link.state()['text'])
        self.assertEqual(0, self.remote.tunnels[0].code)

    def test_every_answer_has_a_message(self):
        unknown = '无法识别远程电脑返回的信息'
        for state, said in (
            ('nopage', '未启用网页界面'),
            ('notask', '无法在远程电脑上创建计划任务'),
            ('noguard', '未应用本项目的补丁'),
            ('notstarted', '请确认远程电脑已登录 Windows'),
            ('stuck', '网页界面没有响应'),
            ('nofolder', '未找到文件夹「C:\\dna」'),
            ('notapp', '「C:\\dna」中未找到 MaaDNA.exe'),
            ('old', '版本过旧'),
            ('error', '出错：没有权限'),
            ('new', unknown),
        ):
            with self.subTest(state):
                self.start({'state': state, 'why': '没有权限'})
                self.reach(L.FAILED)
                self.assertIn(said, self.link.state()['text'])

    def test_a_page_that_cannot_be_reached_is_reported(self):
        for accepts in (False, True):
            with self.subTest(accepts=accepts):
                self.start(port(5000), alive=False, accepts=accepts)
                self.reach(L.FAILED)
                self.assertIn('允许端口转发', self.link.state()['text'])
                self.assertEqual((1, True), (len(self.remote.tunnels), self.remote.tunnels[0].code is not None))
                # 通了但没有回应的要多等一会
                self.assertEqual(accepts, self.now >= 30)

    def test_cancelling_while_the_page_does_not_answer_closes_the_tunnel(self):
        self.start(port(5000), alive=False)
        self.link.clock = lambda: 0
        until(lambda: self.remote.tunnels)
        self.link.disconnect()
        until(lambda: self.remote.tunnels[0].code == 0)
        self.link.thread.join(5)
        self.assertEqual(L.IDLE, self.link.state()['state'])

    def test_disconnecting_closes_the_tunnel(self):
        self.start(port(5000))
        self.reach(L.CONNECTED)
        self.link.disconnect()
        self.assertEqual(L.IDLE, self.link.state()['state'])
        until(lambda: self.remote.tunnels[0].code == 0)

    def test_cancelling_does_not_wait_for_the_other_computer(self):
        asked, answer = threading.Event(), threading.Event()

        def slow(machine, what):
            asked.set()
            answer.wait(5)
            return port(5000)

        remote = Remote()
        link = L.Link(slow, remote.open_tunnel, answers=lambda local: True)
        link.connect(PC)
        asked.wait(5)
        began = time.monotonic()
        link.disconnect()
        self.assertLess(time.monotonic() - began, 1)
        self.assertEqual(L.IDLE, link.state()['state'])
        answer.set()
        link.thread.join(5)
        self.assertEqual(([], L.IDLE), (remote.tunnels, link.state()['state']))

    def test_connecting_twice_leaves_one_tunnel(self):
        self.start(port(5000))
        for _ in range(5):
            self.link.connect(PC)
        self.reach(L.CONNECTED)
        until(lambda: sum(t.code is None for t in self.remote.tunnels) == 1)
        self.link.disconnect()
        until(lambda: not any(t.code is None for t in self.remote.tunnels))

    def test_a_local_port_in_use_is_not_taken(self):
        with socket.socket() as other:
            other.bind(('127.0.0.1', 0))
            other.listen()
            taken = other.getsockname()[1]
            self.assertNotEqual(taken, L.free_port(taken))

    def test_quotes_cannot_break_out_of_the_script(self):
        for quote in "'\u2018\u2019\u201a\u201b":
            sent = script_in(L.command(f'a{quote}; evil {quote}', 'open'))
            self.assertIn(f"'a{quote * 2}; evil {quote * 2}'", sent)

    def test_the_page_of_the_other_computer_is_only_on_this_one(self):
        with mock.patch.object(L.subprocess, 'Popen') as opened:
            L.open_tunnel('me@pc', 12701, 5000)
        (args,), how = opened.call_args
        self.assertEqual('127.0.0.1:12701:127.0.0.1:5000', args[args.index('-L') + 1])
        self.assertEqual(['--', 'me@pc'], args[-3:-1])
        # 客户端意外退出时，靠这个输入断开来结束 ssh
        self.assertEqual(subprocess.PIPE, how['stdin'])

    def test_what_the_other_computer_answers(self):
        chatter = '欢迎\n{"state": "open", "port": 5000}\r\n再见\n'.encode()
        with mock.patch.object(L, 'run', return_value=ended(out=chatter)) as run:
            self.assertEqual({'state': 'open', 'port': 5000}, L.ask(PC, 'look'))
        args = run.call_args.args[0]
        self.assertEqual(('ssh', ['--', 'me@pc']), (args[0], args[-3:-1]))
        self.assertIn(r'"$folder\agent\remote.py" look', script_in(args[-1]))


class HostTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        os.makedirs(os.path.join(self.root, 'config'))
        self.save({'version': '1.0', 'instances': [{'name': '日常'}], 'settings': {'webServerEnabled': False}})
        self.build(b'...' + H.GUARD + b'...')
        self.number(self.root, 'v0.9.0')
        # 程序是否开着、监听哪些端口、有没有打开它的计划任务
        self.running, self.ports, self.task, self.admin = False, [], True, True
        self.did, self.page, self.starts = [], 12701, True
        self.by_hand = self.working = False

    def build(self, program):
        with open(os.path.join(self.root, 'MaaDNA.exe'), 'wb') as f:
            f.write(program)

    def number(self, folder, version):
        with open(os.path.join(folder, 'interface.json'), 'w') as f:
            json.dump({'version': version}, f)

    def save(self, settings):
        self.settings = os.path.join(self.root, 'config', 'mxu-MaaDNA.json')
        with open(self.settings, 'w', encoding='utf-8') as f:
            json.dump(settings, f, ensure_ascii=False)

    def saved(self):
        with open(self.settings, encoding='utf-8') as f:
            return json.load(f)

    def shell(self, script):
        if script == H.RUNNING:
            return ['running\r', *(f'{p}\r' for p in self.ports)] if self.running else ['']
        if script == H.FIND_TASK:
            return ['found\r'] if self.task else ['']
        self.did.append(script)
        if script == H.MAKE_TASK:
            if not self.admin:
                return None
            self.task = True
        elif script == H.CLOSE:
            if self.by_hand:
                return None
            self.running = False
        elif self.starts:
            self.running, self.ports = True, [50001, self.page]
        return ['']

    def host(self):
        return H.Host(
            self.root, shell=self.shell, answers=lambda port: port == self.page, busy=lambda port: self.working, sleep=lambda s: None
        )

    def test_an_open_program_is_left_alone(self):
        self.running, self.ports = True, [50001, 12701]
        self.assertEqual({**port(12701), 'version': 'v0.9.0'}, self.host().open())
        self.assertEqual([], self.did)
        self.assertFalse(self.saved()['settings']['webServerEnabled'])

    def test_a_closed_program_is_opened_with_its_page_on(self):
        self.assertEqual({**port(12701), 'version': 'v0.9.0'}, self.host().open())
        self.assertEqual([H.START_TASK], self.did)
        self.assertEqual([{'name': '日常'}], self.saved()['instances'])
        self.assertTrue(self.saved()['settings']['webServerEnabled'])

    def test_the_first_time_makes_the_task(self):
        self.task = False
        self.assertEqual({**port(12701), 'version': 'v0.9.0'}, self.host().open())
        self.assertEqual([H.MAKE_TASK, H.START_TASK], self.did)

    def test_nothing_is_changed_without_the_task(self):
        self.task = self.admin = False
        self.assertEqual({'state': H.NO_TASK}, self.host().open())
        self.assertEqual([H.MAKE_TASK], self.did)
        self.assertFalse(self.saved()['settings']['webServerEnabled'])

    def test_a_program_that_was_never_opened_has_no_settings(self):
        os.remove(self.settings)
        os.rmdir(os.path.dirname(self.settings))
        self.assertEqual({**port(12701), 'version': 'v0.9.0'}, self.host().open())
        self.assertEqual(
            {'theme': 'system', 'language': 'system', 'webServerEnabled': True, 'allowLanAccess': False}, self.saved()['settings']
        )

    def test_only_its_own_older_program_is_updated(self):
        own = os.path.join(self.root, *H.OWN)
        os.makedirs(own)
        self.number(own, 'v0.9.0')
        with mock.patch.dict(os.environ, LOCALAPPDATA=self.root):
            older = [
                H.Host(folder).outdated(newest) for folder, newest in ((own, 'v0.10.0'), (own, 'v0.9.0'), (own, ''), (self.root, 'v0.10.0'))
            ]
        self.assertEqual([True, False, False, False], older)

    def test_an_older_program_stays_open_until_it_is_replaced(self):
        self.running, self.ports = True, [12701]
        with mock.patch.object(H.Host, 'outdated', lambda host, newest: True):
            self.working = True
            self.assertEqual(H.OPEN, self.host().open('v0.10.0')['state'])
            self.working = False
            self.assertEqual({'state': H.OUTDATED}, self.host().open('v0.10.0'))
        self.assertEqual([], self.did)

    def test_a_program_is_closed_only_when_nobody_uses_it(self):
        self.running, self.ports = True, [12701]
        self.working = True
        self.assertEqual({'state': H.BUSY}, self.host().close())
        self.working, self.by_hand = False, True
        self.assertEqual({'state': H.BUSY}, self.host().close())
        self.by_hand = False
        self.assertEqual({'state': H.CLOSED, 'was_open': True}, self.host().close())
        self.assertEqual({'state': H.CLOSED, 'was_open': False}, self.host().close())

    def test_what_counts_as_in_use(self):
        idle = {'window_visible': False, 'starting': [], 'instances': {'a': {'is_running': False}}}
        for now, used in (
            ({}, False),
            ({'window_visible': True}, True),
            ({'starting': ['a']}, True),
            ({'instances': {'a': {'is_running': False}, 'b': {'is_running': True}}}, True),
        ):
            with mock.patch.object(H, 'ask_page', lambda port, what, now=now: {**idle, **now}):
                self.assertEqual(used, H.in_use(12701), now)

    def test_the_page_is_not_turned_on_without_the_guard(self):
        self.build(b'...')
        self.assertEqual({'state': H.NO_GUARD}, self.host().open())
        self.assertFalse(self.saved()['settings']['webServerEnabled'])

    def test_turning_the_page_on_keeps_it_off_the_network(self):
        self.save({'settings': {'webServerEnabled': False, 'allowLanAccess': True}})
        self.host().open()
        self.assertEqual({'webServerEnabled': True, 'allowLanAccess': False}, self.saved()['settings'])

    def test_a_page_the_user_turned_on_is_left_as_it_is(self):
        settings = {'webServerEnabled': True, 'allowLanAccess': True}
        self.save({'settings': settings})
        self.assertEqual({**port(12701), 'version': 'v0.9.0'}, self.host().open())
        self.assertEqual(settings, self.saved()['settings'])

    def test_an_open_program_without_its_page_is_reported(self):
        self.running = True
        self.assertEqual(H.NO_PAGE, self.host().open()['state'])
        self.assertEqual([], self.did)

    def test_a_program_that_never_comes_up_is_reported(self):
        self.starts = False
        self.assertEqual({'state': H.NOT_STARTED}, self.host().open())
        self.starts, self.page = True, None
        self.ports = []
        self.running = True
        self.assertEqual({'state': H.STUCK}, self.host().open())

    def test_a_script_that_fails_is_not_taken_for_done(self):
        with mock.patch.object(H.subprocess, 'run', return_value=ended(1, b'found')) as run:
            self.assertIsNone(H.Host(self.root).powershell('x'))
            run.return_value = ended(0, b'found\r\n')
            self.assertTrue(H.Host(self.root).has_task())
        self.assertEqual(os.path.join(self.root, 'MaaDNA.exe'), run.call_args.kwargs['env']['DNA_EXE'])

    def test_only_the_page_of_the_program_counts_as_its_page(self):
        class Page(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(self.server.pages.get(self.path, b'<html>'))

            def log_message(self, *_):
                pass

        with HTTPServer(('127.0.0.1', 0), Page) as server, mock.patch.dict(os.environ, http_proxy='http://127.0.0.1:1'):
            server.pages = {}
            threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
            self.addCleanup(server.shutdown)
            at = server.server_port
            self.assertFalse(H.page_answers(at))
            server.pages['/api/maa/initialized'] = b'{"initialized": true}'
            self.assertTrue(H.page_answers(at))
            server.shutdown()
        self.assertFalse(H.page_answers(at))


class AgentTest(unittest.TestCase):
    """agent/remote.py：客户端只看得到它输出的那一行。"""

    def run_with(self, *words, **does):
        spec = importlib.util.spec_from_file_location('agent_remote', os.path.join(ROOT, 'agent', 'remote.py'))
        remote = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(remote)
        out = io.StringIO()
        with mock.patch.object(remote, 'Host', return_value=mock.Mock(**does)), mock.patch.object(sys, 'argv', ['remote.py', *words]):
            with contextlib.redirect_stdout(out):
                remote.main()
        return S.answer(ended(out=out.getvalue().encode()))

    def test_what_is_asked_is_done_and_answered(self):
        does = {name: mock.Mock(return_value={'state': name}) for name in ('look', 'open', 'close')}
        for words in (('look',), ('open',), ('open', 'v0.3.0'), ('close',)):
            self.assertEqual({'state': words[0]}, self.run_with(*words, **does))
            does[words[0]].assert_called_with(*words[1:])
        self.assertEqual([1, 2, 1], [do.call_count for do in does.values()])
        with self.assertRaises(SystemExit):
            self.run_with('delete', **does)

    def test_what_goes_wrong_is_answered_too(self):
        said = self.run_with('open', open=mock.Mock(side_effect=PermissionError('没有权限')))
        self.assertEqual({'state': 'error', 'why': 'PermissionError: 没有权限'}, said)


@unittest.skipUnless(os.name == 'nt', '要在 Windows 上运行')
class ScriptTest(unittest.TestCase):
    """真的运行客户端发过去的 PowerShell。"""

    def test_what_it_says_about_a_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            app = os.path.join(folder, "My 'App'")

            def said():
                done = subprocess.run(L.command(app, 'look'), capture_output=True, timeout=60)
                return json.loads(done.stdout)['state']

            self.assertEqual('nofolder', said())
            os.makedirs(app)
            self.assertEqual('notapp', said())
            open(os.path.join(app, 'MaaDNA.exe'), 'w').close()
            self.assertEqual('old', said())

    def test_nothing_is_installed(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(H, 'TASK', 'MaaDNA nothing'):
            done = subprocess.run(L.command('', 'look'), capture_output=True, timeout=60, env={**os.environ, 'LOCALAPPDATA': folder})
            self.assertEqual({'state': L.MISSING}, S.answer(done))

    def test_what_uses_the_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            env = {**os.environ, 'LOCALAPPDATA': folder}
            own = os.path.join(folder, *H.OWN)
            os.makedirs(own)
            exe = shutil.copy(os.path.join(os.environ['SystemRoot'], 'System32', 'findstr.exe'), own)

            def said():
                return S.answer(subprocess.run(P.script(P.IN_USE), capture_output=True, timeout=60, env=env))['state']

            self.assertEqual('free', said())
            with subprocess.Popen([exe, 'x'], stdin=subprocess.PIPE) as using:
                self.assertEqual('busy', said())
                using.stdin.close()

    def test_a_program_that_is_not_open(self):
        host = H.Host(tempfile.gettempdir())
        self.assertEqual({'state': H.CLOSED}, host.look())
        self.assertFalse(host.has_task())

    def test_a_task_is_recognised_in_a_chinese_folder(self):
        made = "Register-ScheduledTask -TaskName $env:DNA_TASK -Action (New-ScheduledTaskAction -Execute $env:DNA_EXE -Argument '--tray') | Out-Null"
        gone = "Unregister-ScheduledTask -TaskName $env:DNA_TASK -Confirm:$false"
        with mock.patch.object(H, 'TASK', 'MaaDNA test'):
            here, other = H.Host('C:\\游戏\\MaaDNA'), H.Host('C:\\其他\\MaaDNA')
            self.assertIsNotNone(here.powershell(made))
            self.addCleanup(here.powershell, gone)
            self.assertEqual((True, False), (here.has_task(), other.has_task()))


@unittest.skipUnless(os.name == 'nt', '要在 Windows 上运行')
class UnpackTest(unittest.TestCase):
    """真的运行安装用的 PowerShell，只是换了用户文件夹。"""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.user = os.path.join(folder.name, '玩家 one')
        self.app = os.path.join(self.user, *H.OWN)
        os.makedirs(self.user)

    def put(self, *files, to=''):
        for path, text in files:
            path = os.path.join(self.app + to, path)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w', encoding='utf-8') as f:
                f.write(text)

    def files(self, to=''):
        found = {}
        for folder, _, names in os.walk(self.app + to):
            for name in names:
                with open(os.path.join(folder, name), encoding='utf-8') as f:
                    found[os.path.relpath(os.path.join(folder, name), self.app + to).replace(os.sep, '/')] = f.read()
        return found

    def unpack(self, sha256=None, broken=False):
        zipped = os.path.join(self.user, 'new.zip')
        with zipfile.ZipFile(zipped, 'w') as z:
            z.writestr('MaaDNA.exe', 'new')
            z.writestr('src/new.py', 'new')
        if broken:
            with open(zipped, 'r+b') as f:
                f.truncate(60)
        env = {**os.environ, 'USERPROFILE': self.user, 'LOCALAPPDATA': self.user}
        package = {'name': 'new.zip', 'sha256': sha256 or P.digest(zipped)}
        done = subprocess.run(P.script(P.UNPACK, **package), capture_output=True, timeout=60, env=env)
        self.assertFalse(os.path.exists(zipped))
        return S.answer(done)['state']

    NEW = {'MaaDNA.exe': 'new', 'src/new.py': 'new'}
    OLD = (('MaaDNA.exe', 'old'), ('src/old.py', 'old'), ('config/mxu-MaaDNA.json', '设置'), ('inventory/a.json', '清单'))
    UPDATED = {**NEW, 'config/mxu-MaaDNA.json': '设置', 'inventory/a.json': '清单'}

    def test_installing(self):
        self.assertEqual('installed', self.unpack())
        self.assertEqual(self.NEW, self.files())

    def test_updating_keeps_what_the_user_has(self):
        self.put(*self.OLD)
        self.assertEqual('installed', self.unpack())
        self.assertEqual(self.UPDATED, self.files())
        self.assertEqual(['MaaDNA'], os.listdir(os.path.dirname(self.app)))

    def test_an_update_that_stopped_halfway_is_finished(self):
        for moved in range(3):
            with self.subTest(moved=moved):
                shutil.rmtree(self.app, ignore_errors=True)
                self.put(*self.NEW.items(), *self.OLD[2 : 2 + moved], to='.new')
                self.put(*self.OLD[:2], *self.OLD[2 + moved :], to='.old')
                self.assertEqual('installed', self.unpack())
                self.assertEqual(self.UPDATED, self.files())
                self.assertEqual(['MaaDNA'], os.listdir(os.path.dirname(self.app)))

    def test_a_package_that_cannot_be_unpacked_leaves_the_old_program(self):
        self.put(*self.OLD)
        self.assertEqual('failed', self.unpack(broken=True))
        self.assertEqual(dict(self.OLD), self.files())

    def test_a_program_in_use_is_left_alone(self):
        self.put(*self.OLD)
        with open(os.path.join(self.app, 'MaaDNA.exe')):
            self.assertEqual('busy', self.unpack())
        self.assertEqual(dict(self.OLD), self.files())

    def helper(self, answer):
        """代替 python.exe 回答 agent\\remote.py close。"""
        self.put(*self.OLD, ('agent/remote.py', ''))
        self.asked = os.path.join(self.user, 'asked.txt')
        os.makedirs(os.path.join(self.app, 'python'))
        source = f'public class P {{ public static void Main(string[] a) {{ System.IO.File.WriteAllText(@"{self.asked}", a[1]); System.Console.Write(@"{answer}"); }} }}'
        out = os.path.join(self.app, 'python', 'python.exe')
        subprocess.run(
            [
                'powershell',
                '-NoProfile',
                '-Command',
                'Add-Type -TypeDefinition $env:SOURCE -OutputAssembly $env:OUT -OutputType ConsoleApplication',
            ],
            check=True,
            timeout=60,
            env={**os.environ, 'SOURCE': source, 'OUT': out},
        )

    def test_the_running_program_is_closed_first(self):
        self.helper('{""state"": ""closed"", ""was_open"": false}')
        self.assertEqual('installed', self.unpack())
        with open(os.path.join(self.app, 'MaaDNA.exe')) as f:
            self.assertEqual('new', f.read())
        with open(self.asked) as f:
            self.assertEqual('close', f.read())

    def test_a_program_that_cannot_be_closed_is_kept(self):
        self.helper('{""state"": ""busy""}')
        self.assertEqual('running', self.unpack())
        with open(os.path.join(self.app, 'MaaDNA.exe')) as f:
            self.assertEqual('old', f.read())

    def test_a_damaged_package_changes_nothing(self):
        self.put(*self.OLD)
        self.assertEqual('damaged', self.unpack('0' * 64))
        self.assertEqual(dict(self.OLD), self.files())


class Reply(io.BytesIO):
    def __init__(self, body, status):
        super().__init__(body)
        self.status = status


class DownloadTest(unittest.TestCase):
    BODY = b'0123456789'

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = folder.name
        self.package = {'version': 'v1', 'name': 'MaaDNA-1.zip', 'size': 10, 'sha256': hashlib.sha256(self.BODY).hexdigest()}
        self.asked, self.said, self.body, self.resumes = [], [], self.BODY, True

    def opener(self, url, start):
        self.asked.append(start)
        return Reply(self.body[start:], 206) if start and self.resumes else Reply(self.body, 200)

    def download(self, stopped=None):
        path = P.download(self.package, self.said.append, stopped or threading.Event(), self.store, self.opener)
        with open(path, 'rb') as f:
            self.assertEqual(self.BODY, f.read())

    def leave(self, name, body):
        with open(os.path.join(self.store, name), 'wb') as f:
            f.write(body)

    def test_it_is_downloaded_once(self):
        self.leave('MaaDNA-0.zip', b'old')
        self.leave('other.zip', b'?')
        self.download()
        self.download()
        self.assertEqual([0], self.asked)
        self.assertEqual('正在下载 MaaDNA：100%', self.said[-1])
        self.assertEqual({'MaaDNA-1.zip', 'other.zip'}, set(os.listdir(self.store)))

    def test_the_details_are_downloaded_once(self):
        self.body = json.dumps({'size': 10, 'sha256': 'AB' * 32}).encode()
        for _ in range(2):
            self.assertEqual('ab' * 32, P.about('v1', self.store, self.opener)['sha256'])
        self.assertEqual([0], self.asked)

    def test_details_cannot_add_to_the_script(self):
        self.body = json.dumps({'size': 10, 'sha256': "'; evil"}).encode()
        with self.assertRaises(ValueError):
            P.about('v1', self.store, self.opener)
        self.assertEqual([], os.listdir(self.store))

    def test_a_damaged_file_left_behind_is_downloaded_again(self):
        self.leave('MaaDNA-1.zip', b'x' * 10)
        self.download()
        self.assertEqual([0], self.asked)

    def test_a_file_that_only_has_to_be_checked_is_not_downloaded(self):
        self.leave('MaaDNA-1.zip.part', self.BODY)
        self.download()
        self.assertEqual([], self.asked)

    def test_what_the_player_is_told_when_the_server_refuses(self):
        self.leave('MaaDNA-1.zip.part', b'x' * 12)
        for problem, said, left in (
            (urllib.error.HTTPError('', 404, '', None, None), 'HTTP 404', ['MaaDNA-1.zip.part']),
            (urllib.error.URLError('没有网络'), '从中断处继续。（没有网络）', ['MaaDNA-1.zip.part']),
            # 留下的文件比安装包还大，不删掉就永远下载不了
            (urllib.error.HTTPError('', 416, '', None, None), 'HTTP 416', []),
        ):
            with mock.patch.object(self, 'opener', side_effect=problem), self.assertRaises(S.LinkError) as e:
                self.download()
            self.assertIn(said, str(e.exception))
            self.assertEqual(left, os.listdir(self.store))
        for problem, said in (
            (urllib.error.HTTPError('', 404, '', None, None), 'HTTP 404'),
            (urllib.error.URLError('没有网络'), '无法连接 GitHub'),
        ):
            with mock.patch.object(self, 'opener', side_effect=problem), self.assertRaisesRegex(S.LinkError, said):
                P.about('v1', self.store, self.opener)

    def test_it_goes_on_where_it_stopped(self):
        for self.resumes in (True, False):
            self.asked = []
            self.leave('MaaDNA-1.zip.part', self.BODY[:4])
            self.download()
            self.assertEqual([4], self.asked)
            os.remove(os.path.join(self.store, 'MaaDNA-1.zip'))

    def test_a_connection_that_ends_early_can_be_continued(self):
        self.body = self.BODY[:6]
        with self.assertRaises(S.LinkError):
            self.download()
        self.body = self.BODY
        self.download()
        self.assertEqual([0, 6], self.asked)

    def test_a_different_file_is_not_used(self):
        self.leave('MaaDNA-1.json', b'{}')
        self.body = b'x' * 10
        with self.assertRaises(S.LinkError):
            self.download()
        self.assertEqual([], os.listdir(self.store))

    def test_it_can_be_cancelled(self):
        stopped = threading.Event()
        stopped.set()
        with self.assertRaises(S.LinkError):
            self.download(stopped)


class InstallTest(unittest.TestCase):
    """整个安装过程，只有 ssh、scp 和下载是假的。"""

    ZIP = 'MaaDNA-win-x86_64-v1.zip'

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store, self.steps, self.said = folder.name, [], []
        self.replies = {'check': ended(out=b'{"state": "free"}'), 'send': ended(), 'unpack': ended(out=b'{"state": "installed"}')}
        sha256 = hashlib.sha256(b'0123456789').hexdigest()

        def opener(url, start):
            self.steps.append(url.rpartition('/')[2])
            return Reply(json.dumps({'size': 10, 'sha256': sha256}).encode() if url.endswith('.json') else b'0123456789', 200)

        for where, name, value in (
            (P, 'version', lambda: 'v1'),
            (P, 'about', functools.partial(P.about, store=self.store, opener=opener)),
            (P, 'download', functools.partial(P.download, store=self.store, opener=opener)),
            (S, 'run', self.run_command),
        ):
            patcher = mock.patch.object(where, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_command(self, args, wait, stopped=None):
        step = 'send' if args[0] == 'scp' else 'unpack' if 'ExtractToDirectory' in script_in(args[-1]) else 'check'
        self.steps.append(step)
        self.sent = {**getattr(self, 'sent', {}), step: args}
        return self.replies[step]

    def install(self, host='me@pc'):
        P.install({**PC, 'host': host}, self.said.append, threading.Event())

    def test_the_package_is_checked_sent_and_unpacked(self):
        self.install()
        self.assertEqual(['check', 'MaaDNA-win-x86_64-v1.json', self.ZIP, 'send', 'unpack'], self.steps)
        self.assertEqual(['--', os.path.join(self.store, self.ZIP), f'me@pc:{self.ZIP}'], self.sent['send'][-3:])
        self.assertIn(hashlib.sha256(b'0123456789').hexdigest(), script_in(self.sent['unpack'][-1]))
        self.assertEqual('正在远程电脑上安装 MaaDNA', self.said[-1])

    def test_an_ipv6_address_is_not_split_at_its_colons(self):
        for host, to in (('me@fe80::1', 'me@[fe80::1]'), ('fe80::1', '[fe80::1]')):
            self.install(host)
            self.assertEqual(f'{to}:{self.ZIP}', self.sent['send'][-1])

    def test_a_refused_installation_is_an_error(self):
        for state, said in (
            ('damaged', '安装包在传输过程中损坏'),
            ('busy', '文件正在使用中'),
            ('running', '请在任务结束并关闭窗口后重新连接'),
            ('failed', '无法在远程电脑上安装'),
        ):
            self.replies['unpack'] = ended(out=json.dumps({'state': state}).encode())
            with self.assertRaisesRegex(S.LinkError, said):
                self.install()

    def test_nothing_is_downloaded_for_a_folder_in_use(self):
        self.replies['check'] = ended(out=b'{"state": "busy"}')
        with self.assertRaisesRegex(S.LinkError, '文件正在使用中'):
            self.install()
        self.assertEqual(['check'], self.steps)

    def test_nothing_is_unpacked_when_sending_failed(self):
        self.replies['send'] = ended(1, err=b'scp: write remote: No space left on device')
        with self.assertRaisesRegex(S.LinkError, 'No space left'):
            self.install()
        self.assertNotIn('unpack', self.steps)

    def test_an_answer_cut_short_is_an_error(self):
        self.replies['unpack'] = ended(255, err=b'client_loop: send disconnect: Broken pipe')
        with self.assertRaisesRegex(S.LinkError, 'Broken pipe'):
            self.install()


class CommandTest(unittest.TestCase):
    def test_commands_fit_in_one_cmd_line(self):
        package = {'name': 'MaaDNA-win-x86_64-v10.10.10.zip', 'sha256': '0' * 64}
        for sent in (P.script(P.UNPACK, **package), L.command('C:\\' + 'x' * 250, 'open v10.10.10')):
            self.assertLess(len(sent), 8191)

    def test_a_command_can_be_cancelled(self):
        stopped = threading.Event()
        stopped.set()
        with self.assertRaisesRegex(S.LinkError, '取消'):
            S.run([sys.executable, '-c', 'import time; time.sleep(30)'], 30, stopped)

    def test_a_command_that_does_not_end_is_given_up(self):
        with self.assertRaisesRegex(S.LinkError, '响应超时'):
            S.run([sys.executable, '-c', 'import time; time.sleep(5)'], 0)

    def test_a_computer_without_ssh_is_told_so(self):
        with self.assertRaisesRegex(S.LinkError, '未找到 no-such-ssh 命令'):
            S.run(['no-such-ssh'], 5)

    def test_what_ssh_says_is_explained(self):
        for err, said in (
            (b'Host key verification failed.', '主机密钥验证失败'),
            (b'me@pc: Permission denied (publickey).', '请检查用户名和密钥'),
            (b'ssh: connect to host pc port 22: Operation timed out', '请确认电脑已开机'),
            (b'ssh: Could not resolve hostname pc', '请确认电脑已开机'),
            (b'ssh: connect to host pc port 22: Connection refused', '请确认电脑已开机'),
            (b'Warning: x\nkex_exchange_identification: banner', 'SSH 连接失败：kex_exchange_identification: banner'),
            (b'', '未知错误'),
        ):
            with self.subTest(err), self.assertRaisesRegex(S.LinkError, said):
                S.answer(ended(255, err=err))
        # 连上了，是那边的命令出错
        with self.assertRaisesRegex(S.LinkError, '无法识别远程电脑返回的信息'):
            S.answer(ended(1, 'python 不存在'.encode(), b'Connection refused'))


class MachinesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, 'machines.json')
        self.machines = Machines(self.path)

    def test_a_host_cannot_be_an_ssh_option(self):
        for host in ('-oProxyCommand=x', 'a b', 'a\0b', ''):
            with self.assertRaises(MachineError):
                clean({**PC, 'host': host})

    def test_pasted_paths_and_commands_are_tidied(self):
        got = clean({**PC, 'folder': ' "C:\\my app\\" ', 'host': 'ssh me@pc'})
        self.assertEqual(('C:\\my app\\', 'me@pc'), (got['folder'], got['host']))

    def test_names_of_windows_users_are_accepted(self):
        for host in ('张三@192.168.1.5', 'me@my-pc.local', '我的电脑'):
            self.assertEqual(host, clean({**PC, 'host': host})['host'])

    def names(self):
        return [m['name'] for m in self.machines.read()]

    def test_renaming_keeps_the_place(self):
        self.machines.save(PC)
        self.machines.save({**PC, 'name': 'two'})
        self.machines.save({**PC, 'name': 'one'}, old='pc')
        self.assertEqual(['one', 'two'], self.names())
        with self.assertRaises(MachineError):
            self.machines.save({**PC, 'name': 'two'})
        self.machines.remove('one')
        self.assertEqual(['two'], self.names())

    def test_one_broken_entry_leaves_the_others(self):
        self.machines.write([PC, {'folder': 'no-host'}, 'x'])
        self.assertEqual(['pc'], self.names())


class ClientTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.client = Client(os.path.join(folder.name, 'machines.json'))

    def ask(self, call, **asked):
        return self.client.answer(json.dumps({'call': call, 'asked': asked}))

    def test_a_saved_machine_is_listed(self):
        self.assertEqual({'ok': {'problem': '', 'name': 'me@pc'}}, self.ask('save', machine={**PC, 'name': ''}))
        self.assertEqual(['me@pc'], [m['name'] for m in self.ask('state')['ok']['machines']])
        self.assertIn('SSH', self.ask('save', machine={'host': '-x'})['ok']['problem'])

    def test_a_machine_can_be_connected_and_removed(self):
        self.client.link = mock.Mock(**{'state.return_value': {}})
        for name in ('one', 'two'):
            self.ask('save', machine={**PC, 'name': name})
        self.assertEqual({'ok': {}}, self.ask('connect', name='two'))
        self.client.link.connect.assert_called_once_with({**PC, 'name': 'two'})
        self.assertEqual({'ok': {}}, self.ask('remove', name='two'))
        self.assertEqual(['one'], [m['name'] for m in self.ask('state')['ok']['machines']])
        self.assertIn('「two」', self.ask('connect', name='two')['error'])
        self.client.link.connect.assert_called_once()

    def test_what_goes_wrong_is_answered(self):
        for line in ('', '[]', '{"call": "answer"}', '{"call": "connect", "asked": {"name": "gone"}}'):
            self.assertTrue(self.client.answer(line)['error'], line)

    def test_every_line_gets_a_line_until_the_input_ends(self):
        done = subprocess.run(
            [sys.executable, '-B', '-m', 'src.remote.client'],
            input=b'{"call": "state"}\nx\n',
            stdout=subprocess.PIPE,
            env={**os.environ, 'HOME': os.path.dirname(self.client.machines.path)},
            timeout=20,
        )
        state, wrong = map(json.loads, done.stdout.splitlines())
        self.assertEqual('idle', state['ok']['link']['state'])
        self.assertTrue(wrong['error'])
        self.assertEqual(0, done.returncode)


if __name__ == '__main__':
    unittest.main()
