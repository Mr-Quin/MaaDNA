import base64
import hashlib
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
import zipfile
from unittest import mock

from src.remote import host as H
from src.remote import link as L
from src.remote import package as P
from src.remote import ssh as S
from src.remote.client import Client
from src.remote.machines import MachineError, Machines, clean

PC = {'name': 'pc', 'host': 'me@pc', 'folder': 'C:\\dna'}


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

    def ask(self, machine, what):
        self.asked.append(what)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    def open_tunnel(self, host, local, port):
        self.port = port
        self.tunnels.append(Tunnel())
        return self.tunnels[-1]


def until(check):
    end = time.monotonic() + 5
    while not check():
        if time.monotonic() > end:
            raise AssertionError('等不到')
        time.sleep(0.005)


class LinkTest(unittest.TestCase):
    def start(self, *replies, install=None):
        version = mock.patch.object(P, 'version', lambda: 'v0.3.0')
        version.start()
        self.addCleanup(version.stop)
        self.remote = Remote(*replies)
        self.link = L.Link(
            self.remote.ask, self.remote.open_tunnel, install, lambda local: self.remote.alive, sleep=lambda s: time.sleep(0.005)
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
        for state in (H.NO_PAGE, H.NO_TASK, H.NO_GUARD, H.NOT_STARTED, H.STUCK, 'nofolder', 'notapp', 'old', 'error', 'new'):
            self.start({'state': state})
            self.reach(L.FAILED)
            self.assertNotIn('连接失败', self.link.state()['text'], state)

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
            sent = base64.b64decode(L.command(f'a{quote}; evil {quote}', 'open').split()[-1]).decode('utf-16-le')
            self.assertIn(f"'a{quote * 2}; evil {quote * 2}'", sent)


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
