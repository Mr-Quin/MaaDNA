# 一次运行的结果：写、读、请求停止、结束通知，以及 agent/mcp.py 的两个命令
import builtins
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace as NS
from unittest.mock import patch
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent')]

import mcp
import steps
from custom import notify

from src.device import anticheat
from src.run import record as R

GAME = {77: R.GAME}


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = folder.name
        self.record = R.Record()
        self.record.set_up(self.data)
        self.alive = {os.getpid(): 'python.exe', **GAME}

    def status(self, **given):
        return R.status(self.data, **{'alive': self.alive, **given})

    def text(self, **given):
        return '\n'.join(R.lines(self.status(**given)))


class StatusTest(Case):
    def test_nothing_has_run_yet(self):
        found = self.status(alive={})
        self.assertEqual((found['running'], found['game_running'], found['tasks'], found['quiet_seconds']), (False, False, [], None))
        self.assertEqual(self.text(alive={}), '任务：未运行\n游戏：未运行')

    def test_a_run_from_start_to_end(self):
        self.record.begin('委托密函', 'x')
        self.record.said('委托密函：已挑战 1/5 局，本局 10 轮')
        self.record.said('任务失败时的画面：')
        found = self.status()
        self.assertTrue(found['running'] and found['game_running'])
        self.assertEqual(found['tasks'][0] | {'began': 0}, {'name': '委托密函', 'began': 0, 'ended': None, 'result': '运行中', 'said': '委托密函：已挑战 1/5 局，本局 10 轮', 'trace': 'x', 'waits': False})  # fmt: skip
        self.assertRegex(self.text(), r'本次运行：\n  委托密函：运行中（\d\d:\d\d 开始）。委托密函：已挑战 1/5 局')
        self.record.end(R.DONE)
        # 任务结束以后才来的消息不算它的
        self.record.said('别的')
        self.record.begin('领取奖励', 'y')
        self.record.end(R.FAILED)
        found = self.status(alive=GAME)
        self.assertEqual([(t['result'], t['said'][:4]) for t in found['tasks']], [('完成', '委托密函'), ('未完成', '')])
        self.assertFalse(found['running'])
        self.assertRegex(self.text(alive=GAME), r'任务：未运行\n游戏：运行中\n上次运行（\d\d-\d\d）：')

    def test_a_run_that_was_cut_off_is_not_shown_as_running(self):
        self.record.begin('夜航手册', 'x')
        # 编号被别的程序用了也一样
        for alive in ({}, {os.getpid(): 'notepad.exe'}):
            found = self.status(alive=alive)
            self.assertEqual((found['running'], found['tasks'][0]['result']), (False, '意外中断'))

    def test_how_long_nothing_was_recorded(self):
        self.record.begin('夜航手册', 'x')
        self.assertIsNone(self.status()['quiet_seconds'])
        page = os.path.join(self.data, 'traces', 'x', 'trace.html')
        os.makedirs(os.path.dirname(page))
        open(page, 'w').close()
        now = os.path.getmtime(page)
        self.assertIn('最近记录：30 秒前\n', self.text(now=now + 30))
        self.assertIn('最近记录：12 分钟前，请留意任务是否卡住', self.text(now=now + 720))
        self.assertNotIn('最近记录', self.text(now=now + 720, alive={}))

    def test_the_anti_cheat_lock_is_shown(self):
        self.record.begin('甲', '')
        with open(os.path.join(self.data, 'config', 'anticheat_stop'), 'w'):
            pass
        self.assertTrue(self.status()['anti_cheat_stop'])
        self.assertIn('反作弊锁定', self.text())

    def test_a_file_that_cannot_be_written_or_read_does_not_matter(self):
        with patch.object(os, 'replace', side_effect=PermissionError), patch.object(R, 'PAUSE', 0):
            self.record.begin('甲', '')
        # 只被占用一会时，最后一次写入不能丢
        real, busy = os.replace, [PermissionError, PermissionError]
        with patch.object(os, 'replace', lambda *a: (_ for _ in ()).throw(busy.pop()) if busy else real(*a)):
            self.record.end(R.DONE)
        self.assertEqual(self.status()['tasks'][0]['result'], '完成')

    def test_a_state_that_cannot_be_read_is_not_taken_for_stopped(self):
        self.record.begin('甲', '')
        with patch.object(R, 'open', side_effect=PermissionError, create=True), patch.object(R, 'PAUSE', 0):
            self.assertRaises(R.Unknown, self.status)
        looks = [self.status(), R.Unknown(), self.status(), self.status(alive={})]

        def look(_):
            found = looks.pop(0)
            if isinstance(found, Exception):
                raise found
            return found

        self.assertEqual(R.request_stop(self.data, look=look, sleep=lambda _: None), (True, '任务已停止'))
        self.assertEqual(looks, [])
        with open(R.where(self.data), 'w') as f:
            f.write('{')
        self.assertRaises(R.Unknown, self.status)

    def test_the_process_list(self):
        listed = '"System","4","Services","0","1,234 K"\r\n"python.exe","812","Console","1","9 K"\r\n信息\r\n'.encode()
        with patch.object(R.os, 'name', 'nt'), patch.object(R.subprocess, 'run') as run:
            run.return_value.stdout = listed
            self.assertEqual(R.processes(), {4: 'System', 812: 'python.exe'})
            run.return_value.stdout = b''
            self.assertRaises(R.Unknown, R.processes)
            run.side_effect = R.subprocess.TimeoutExpired('tasklist', 20)
            self.assertRaises(R.Unknown, R.processes)


class StopTest(Case):
    def test_the_request_is_seen_once(self):
        self.record.begin('甲', '')
        self.assertFalse(self.record.asked_to_stop())
        polls = []

        def sleep(_):
            polls.append(self.record.asked_to_stop())
            if len(polls) == 3:
                self.alive = {}

        self.assertEqual(R.request_stop(self.data, look=lambda _: self.status(), sleep=sleep), (True, '任务已停止'))
        self.assertEqual(polls, [True, False, False])

    def test_a_run_that_does_not_stop_is_said(self):
        self.record.begin('甲', '')
        stopped, note = R.request_stop(self.data, wait=2, look=lambda _: self.status(), sleep=lambda _: None)
        self.assertFalse(stopped)
        self.assertIn('尚未停止', note)
        self.assertIn('正在停止', self.text())

    def test_a_wait_of_the_app_itself_is_said_to_end_first(self):
        self.record.begin('定时等待', '', waits=True)
        stopped, note = R.request_stop(self.data, wait=1, look=lambda _: self.status(), sleep=lambda _: None)
        self.assertFalse(stopped)
        self.assertIn('「定时等待」结束后', note)

    def test_nothing_to_stop_leaves_no_request_behind(self):
        self.assertEqual(R.request_stop(self.data, look=lambda _: self.status(alive={})), (True, '当前没有任务在运行'))
        self.assertFalse(os.path.exists(self.record.mark))

    def test_an_old_request_does_not_stop_the_next_run(self):
        self.record.begin('甲', '')
        R.request_stop(self.data, wait=1, look=lambda _: self.status(), sleep=lambda _: None)
        again = R.Record()
        again.set_up(self.data)
        self.assertFalse(again.asked_to_stop())


class PageTest(Case):
    """traces 里给用户看的那一页。"""

    def setUp(self):
        super().setUp()
        self.trace = steps.Trace()
        self.trace.root = os.path.join(self.data, 'traces')
        for name, value in (('trace', self.trace), ('record', self.record)):
            patcher = patch.object(steps, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.trace.begin('甲')
        self.page = os.path.join(self.trace.folder, 'trace.html')

    def lines(self):
        with open(self.page, encoding='utf-8') as f:
            return re.findall(r'</time>(.*?)</p>', f.read())

    def test_a_step_without_a_message_is_listed_by_its_name(self):
        self.trace.names['ClickGo'] = '点击前往'
        context = NS(tasker=NS(controller=NS(cached_image=None)), get_node_data=lambda _: None)
        for details in ({'name': 'ClickGo', 'focus': None}, {'name': 'ClickGo'}):
            steps.Steps().on_raw_notification(context, 'Node.Action.Succeeded', details)
        self.assertEqual(self.lines(), ['点击前往', '点击前往'])

    def test_a_stop_asked_for_elsewhere_stops_the_list_at_the_next_step(self):
        stops = []
        context = NS(tasker=NS(controller=NS(cached_image=None), post_stop=lambda: stops.append(1)), get_node_data=lambda _: None)
        self.record.begin('甲', '')
        for asked, times in ((False, 0), (True, 1), (False, 1)):
            if asked:
                open(self.record.mark, 'w').close()
            steps.Steps().on_raw_notification(context, 'Node.Action.Succeeded', {'name': 'ClickGo'})
            self.assertEqual(len(stops), times)

    def test_what_is_said_while_the_page_is_locked_is_written_later(self):
        def locked(path, *args, **more):
            if path == self.page:
                raise PermissionError
            return real(path, *args, **more)

        real = open
        with patch.object(builtins, 'open', locked):
            self.trace.line('第一句')
        # 任务结束时还没解锁，等一会再写
        tries = [locked, locked]
        with patch.object(builtins, 'open', lambda *args, **more: (tries.pop() if tries else real)(*args, **more)):
            with patch.object(steps.time, 'sleep'):
                self.trace.end(R.FAILED)
        self.assertEqual(self.lines(), ['第一句', '任务未完成'])


class Inbox(BaseHTTPRequestHandler):
    def do_GET(self):
        body = self.rfile.read(int(self.headers.get('content-length') or 0)).decode()
        self.server.got.append((self.command, unquote(self.path), body))
        self.send_response(self.server.code)
        self.end_headers()

    do_POST = do_GET

    def log_message(self, *_):
        pass


class NoticeTest(Case):
    def setUp(self):
        super().setUp()
        self.inbox = HTTPServer(('127.0.0.1', 0), Inbox)
        self.inbox.got, self.inbox.code = [], 200
        threading.Thread(target=self.inbox.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(self.inbox.server_close)
        self.addCleanup(self.inbox.shutdown)
        self.addCleanup(anticheat.tripped.clear)
        self.url = f'http://127.0.0.1:{self.inbox.server_port}'
        self.record.begin('委托密函', 'x')
        self.record.said('任务结束，共挑战 5 局')
        self.record.end(R.DONE)
        self.record.address = f'{self.url}/secret'
        patcher = patch.object(notify, 'record', self.record)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_plain_text_is_posted(self):
        notify.finished()
        [(method, path, body)] = self.inbox.got
        self.assertEqual((method, path), ('POST', '/secret'))
        self.assertRegex(body, r'^MaaDNA：1 项完成\n委托密函：完成（\d\d:\d\d–\d\d:\d\d）。任务结束，共挑战 5 局$')
        self.assertIn('运行结束通知：已发送', self.text())

    def test_the_address_may_take_the_title_and_message(self):
        self.record.address = self.url + '/key/{title}?body={message}'
        notify.finished()
        [(method, path, _)] = self.inbox.got
        self.assertEqual(method, 'GET')
        self.assertRegex(path, r'^/key/MaaDNA：1 项完成\?body=委托密函：完成')

    def test_discord_gets_json_within_its_limit(self):
        for address in (
            'https://discord.com/api/webhooks/1/secret',
            'https://discordapp.com/api/webhooks/1/secret',
            'https://ptb.discord.com/api/v10/webhooks/1/secret?thread_id=2',
        ):
            sent = notify.request(address, '标题', '内容')
            self.assertEqual((sent.full_url, sent.get_method()), (address, 'POST'))
            self.assertEqual(sent.get_header('Content-type'), 'application/json')
            self.assertEqual(json.loads(sent.data), {'content': '标题\n内容', 'allowed_mentions': {'parse': []}})
        content = json.loads(notify.request(address, '标题', '长' * 3000).data)['content']
        self.assertEqual((len(content), content[-1]), (2000, '…'))
        for other in ('https://example.com/discord.com/api/webhooks/1', 'https://discord.com.example.com/api/webhooks/1'):
            self.assertEqual(notify.request(other, '标题', '内容').data.decode(), '标题\n内容')

    def test_every_request_names_the_app(self):
        for address in ('https://discord.com/api/webhooks/1/x', 'https://ntfy.sh/x', 'https://example.com/{message}'):
            self.assertEqual(notify.request(address, '标题', '内容').get_header('User-agent'), 'MaaDNA')

    def test_a_failure_is_kept_without_the_address(self):
        self.inbox.code = 404
        notify.finished()
        self.assertEqual(self.status()['notice'], '发送失败，服务器返回 404')
        self.record.address = 'http://127.0.0.1:1/secret'
        notify.finished()
        self.assertEqual(self.status()['notice'], '发送失败，无法连接（ConnectionRefusedError）')
        self.record.address = 'file:///etc/hosts'
        notify.finished()
        self.assertIn('https://', self.status()['notice'])
        with open(R.where(self.data), encoding='utf-8') as f:
            self.assertNotIn('secret', f.read())

    def test_a_run_the_user_stopped_is_not_sent_but_an_anti_cheat_stop_is(self):
        self.record.stop()
        notify.finished()
        self.assertEqual(self.inbox.got, [])
        anticheat.tripped.set()
        notify.finished()
        self.assertEqual(len(self.inbox.got), 1)

    def test_nothing_is_sent_without_an_address_or_a_task(self):
        self.record.address = ''
        notify.finished()
        empty = R.Record()
        empty.set_up(self.data)
        empty.address = self.url
        with patch.object(notify, 'record', empty):
            notify.finished()
        self.assertEqual(self.inbox.got, [])

    def test_the_test_notice_says_what_happened(self):
        said = []
        with patch.object(notify, 'say', lambda _, text: said.append(text)):
            self.assertTrue(notify.TestNotice().run(None, None))
            self.record.address = ''
            self.assertFalse(notify.TestNotice().run(None, None))
        # 只运行了测试通知时，结束后不再发一条
        self.record.address = self.url
        notify.finished()
        self.assertEqual(len(self.inbox.got), 1)
        self.assertIn('已发送', said[0])
        self.assertIn('请先', said[1])

    def test_the_window_can_send_one_without_the_agent(self):
        def send(address):
            asked = {'address': address, 'title': 'MaaDNA：「日常」未能运行', 'message': '任务启动失败: 未搜索到任何窗口'}
            command = [sys.executable, '-I', os.path.join('agent', 'notice.py')]
            done = subprocess.run(command, cwd=ROOT, input=json.dumps(asked, ensure_ascii=False).encode(), capture_output=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr.decode(errors='replace'))
            return done.stdout.decode()

        self.assertEqual(send(self.url + '/secret'), '')
        self.assertEqual(self.inbox.got, [('POST', '/secret', 'MaaDNA：「日常」未能运行\n任务启动失败: 未搜索到任何窗口')])
        self.inbox.code = 404
        self.assertEqual(send(self.url + '/secret'), '服务器返回 404')

    def test_a_server_that_does_not_answer_is_given_up_in_time(self):
        with patch.object(notify, 'TOTAL', 0.1), patch.object(notify.urllib.request, 'urlopen', lambda *_, **__: time.sleep(1)):
            began = time.monotonic()
            notify.finished()
        self.assertLess(time.monotonic() - began, 0.8)
        self.assertEqual(self.status()['notice'], '发送失败，服务器没有及时回应')


class CommandTest(Case):
    def run_command(self, word):
        out = io.StringIO()
        with patch.object(mcp, 'DATA', self.data), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return mcp.command(word), out.getvalue()

    def test_the_commands(self):
        self.record.begin('甲', '')
        with patch.object(R, 'processes', lambda: GAME):
            self.assertEqual(self.run_command('stop'), (0, '当前没有任务在运行\n'))
            code, text = self.run_command('status')
        self.assertEqual(code, 0)
        self.assertIn('甲：意外中断', text)
        self.assertEqual(self.run_command('别的')[0], 2)

    def test_an_agent_can_ask_without_the_session_task(self):
        self.record.begin('甲', '')
        with patch.object(mcp, 'DATA', self.data), patch.object(R, 'processes', lambda: self.alive):
            with patch.object(mcp, 'forward', lambda *_: mcp.failed(mcp.CLOSED)):
                got = json.loads(mcp.answer('get_status', {})['content'][0]['text'])
                self.assertTrue(mcp.answer('look', {})['isError'])
            self.assertEqual((got['session'], got['run']['tasks'][0]['name']), (None, '甲'))
            with patch.object(mcp, 'forward', lambda *_: mcp.said({'session': '乙'})):
                self.assertEqual(json.loads(mcp.answer('get_status', {})['content'][0]['text'])['session'], '乙')
        with patch.object(mcp, 'DATA', self.data), patch.object(R, 'processes', side_effect=R.Unknown('无法读取')):
            for tool in ('get_status', 'stop_run'):
                self.assertTrue(mcp.answer(tool, {})['isError'])
        with patch.object(mcp, 'DATA', self.data), patch.object(R, 'processes', dict):
            self.assertTrue(json.loads(mcp.answer('stop_run', {})['content'][0]['text'])['stopped'])


if __name__ == '__main__':
    unittest.main()
