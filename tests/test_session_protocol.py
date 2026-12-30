# MCP 协议、连接和工具：参数不对就不调用，没有口令进不来，工具表和实现对得上
import inspect
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'agent'))

import mcp  # noqa: E402

from src.inventory.store import Store  # noqa: E402
from src.session.limits import Refused  # noqa: E402
from src.session.protocol import SCANS, SECTIONS, TOOLS, VERSIONS, failed, reply, said  # noqa: E402
from src.session.server import serving  # noqa: E402
from src.session.tools import HELD, Scan, Tools  # noqa: E402


def call(name, given, do=lambda name, given: said({'got': given})):
    return reply({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': name, 'arguments': given}}, do)


class ProtocolTest(unittest.TestCase):
    def test_the_version_asked_for_is_used_when_we_know_it(self):
        for asked, got in ((VERSIONS[1], VERSIONS[1]), ('2099-01-01', VERSIONS[0])):
            answer = reply({'id': 1, 'method': 'initialize', 'params': {'protocolVersion': asked}}, None)
            self.assertEqual(answer['result']['protocolVersion'], got)

    def test_notifications_get_no_answer_and_unknown_methods_an_error(self):
        self.assertIsNone(reply({'method': 'notifications/initialized'}, None))
        self.assertEqual(reply({'id': 1, 'method': 'server/discover'}, None)['error']['code'], -32601)
        self.assertEqual(reply([], None)['error']['code'], -32600)

    def test_malformed_calls_are_answered_not_run(self):
        do = mock.Mock()
        for params in (
            [1],
            {'name': ['look']},
            {'name': 'list_recordings', 'arguments': []},
            {'name': 'list_recordings', 'arguments': None},
        ):
            answer = reply({'id': 1, 'method': 'tools/call', 'params': params}, do)
            self.assertTrue('error' in answer or answer['result']['isError'], params)
        do.assert_not_called()

    def test_wrong_arguments_never_reach_the_tool(self):
        base = {'session': 'a', 'why': 'b'}
        for name, given in (
            ('click', {'text': '领取'}),
            ('click', {**base, 'x': 3, 'y': 0.5}),
            ('click', {**base, 'x': float('nan'), 'y': 0.5}),
            ('click', {**base, 'x': True, 'y': 0.5}),
            ('press_key', {**base, 'key': 'f', 'force': True}),
            ('run_scan', {**base, 'scan': 'LetterBuyMain'}),
            ('get_inventory', {'section': 'bought'}),
            ('get_inventory', {'limit': 1000}),
        ):
            do = mock.Mock()
            self.assertTrue(call(name, given, do)['result'].get('isError'), (name, given))
            do.assert_not_called()

    def test_right_arguments_reach_the_tool_unchanged(self):
        base = {'session': 'a', 'why': 'b'}
        for name, given in (
            ('click', {**base, 'x': 0, 'y': 0.5, 'picture': False}),
            ('scroll', {**base, 'x': 0.5, 'y': 1, 'notches': -20}),
            ('run_scan', {**base, 'scan': 'wedges'}),
            ('get_inventory', {'section': 'roster', 'limit': 200}),
        ):
            do = mock.Mock(return_value=said({'好': 1}))
            self.assertEqual(call(name, given, do)['result'], said({'好': 1}))
            do.assert_called_once_with(name, given)

    def test_every_tool_exists_and_takes_what_it_says(self):
        # stop_run 在 agent/mcp.py 里就答了
        for tool in (t for t in TOOLS if t['name'] != 'stop_run'):
            takes = inspect.signature(getattr(Tools, tool['name'])).parameters
            schema = tool['inputSchema']
            self.assertEqual(set(schema['properties']), set(takes) - {'self'}, tool['name'])
            needed = {k for k, p in takes.items() if p.default is p.empty and k != 'self'}
            self.assertEqual(set(schema['required']), needed, tool['name'])


class ToolsTest(unittest.TestCase):
    def test_another_agent_cannot_use_a_session(self):
        host = mock.Mock(session=mock.Mock(id='mine'))
        host.why_gone.return_value = '会话不存在'
        for name, given in (('look', {}), ('end_session', {'summary': ''}), ('run_scan', {'why': '', 'scan': 'forge'})):
            self.assertEqual(Tools(host).call(name, {'session': 'other', **given}), failed('会话不存在'))
        host.session.ask.assert_not_called()
        host.session.leave.assert_not_called()

    def test_a_click_without_a_place_is_not_made(self):
        host = mock.Mock(session=mock.Mock(id='mine'))
        for given in ({}, {'x': 0.5}, {'y': 0.5}):
            self.assertIn('请提供 text', Tools(host).call('click', {'session': 'mine', 'why': '', **given})['content'][0]['text'])
        host.session.ask.assert_not_called()

    def test_a_session_that_is_still_ending_is_not_said_to_have_ended(self):
        mine = mock.Mock(id='mine')
        mine.closed.wait.return_value = False
        answer = Tools(mock.Mock(session=mine)).call('end_session', {'session': 'mine', 'summary': '好了'})
        self.assertIn('仍在结束', answer['content'][0]['text'])
        self.assertTrue(answer['isError'])
        mine.leave.assert_called_once_with('好了')


def wedge(name, color, held):
    return {'tab': '角色', 'name': name, 'color': color, 'kind': '角色', 'stat': '生命+10%', 'cap': 5, 'held': held, 'seen': True}


class InventoryCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, 'inventory.json')
        self.tools = Tools(mock.Mock(session=None, inventory=self.path))
        now = time.time()
        self.data = {
            'version': 1,
            'characters': {
                'read_at': now - 7200,
                'items': {
                    '甲甲': {'finished': False, 'owned': True, 'level': 3, 'letters': 2},
                    '乙乙': {'finished': False, 'owned': False, 'level': None, 'letters': 0},
                    '丙丙': {'finished': False, 'owned': None, 'level': None, 'letters': None},
                },
            },
            'wedges': {
                'read_at': now - 40 * 86400,
                'totals': {'角色': [2, 4]},
                'items': [wedge('重压', '金', 12), wedge('重压', '紫', 0), wedge('坚韧', '金', None), wedge('坚韧', '蓝', 1)],
            },
            'weapon_recipes': {'read_at': now, 'items': []},
            'material_recipes': {'items': [{'name': f'材料{n}', 'owned': n, 'costs': []} for n in range(1, 81)]},
        }

    def ask(self, save=True, **given):
        if save:
            with open(self.path, 'w', encoding='utf-8') as f:
                json.dump(self.data, f, ensure_ascii=False)
        answer = self.tools.call('get_inventory', given)
        text = answer['content'][0]['text']
        return text if answer.get('isError') else json.loads(text)


class InventoryTest(InventoryCase):
    def test_the_sections_are_the_ones_that_can_be_listed(self):
        self.assertEqual(set(SECTIONS), set(HELD))
        self.assertLessEqual(set(SECTIONS.values()), set(SCANS))

    def test_the_summary_tells_missing_empty_and_old_apart(self):
        parts = self.ask()['sections']
        self.assertEqual(set(parts), set(SECTIONS))
        self.assertIsNone(parts['roster'])
        self.assertEqual((parts['weapon_recipes']['items'], parts['weapon_recipes']['scan']), (0, 'forge'))
        self.assertEqual((parts['characters']['items'], parts['characters']['hours_ago']), (3, 2))
        self.assertEqual(parts['wedges']['hours_ago'], 960)
        self.assertNotIn('parts', parts['characters'])
        self.assertEqual((parts['material_recipes']['items'], parts['material_recipes']['read_at']), (80, None))

    def test_what_could_not_be_read_is_neither_missing_nor_owned(self):
        for only, names in (('missing', ['乙乙']), ('owned', ['甲甲'])):
            got = self.ask(section='characters', only=only)
            self.assertEqual(([i['name'] for i in got['items']], got['total'], got['unread']), (names, 1, 1))
        for only, held in (('missing', [0]), ('owned', [12, 1]), ('duplicates', [12])):
            got = self.ask(section='wedges', only=only)
            self.assertEqual(([i['held'] for i in got['items']], got['unread']), (held, 1))
        self.assertNotIn('unread', self.ask(section='wedges'))

    def test_a_filter_the_section_cannot_answer_is_refused(self):
        self.assertIn('missing、owned', self.ask(section='characters', only='duplicates'))
        self.assertIn('不支持', self.ask(section='material_recipes', only='duplicates'))
        self.assertIn('「roster」', self.ask(section='roster'))

    def test_the_same_name_is_listed_once_for_each_kind(self):
        got = self.ask(section='wedges', search=' 重压 ')
        self.assertEqual(([i['color'] for i in got['items']], got['total'], got['totals']), (['金', '紫'], 2, {'角色': [2, 4]}))

    def test_a_tab_that_was_never_read_is_told_apart_from_an_empty_one(self):
        Store(self.path).put_part('wedges', 'tab', '角色', (1, 1), [wedge('重压', '金', 1)])
        for got in (self.ask(save=False)['sections']['wedges'], self.ask(save=False, section='wedges')):
            self.assertEqual(got['parts']['角色']['hours_ago'], 0)
            self.assertEqual(
                [name for name, at in got['parts'].items() if at is None], ['近战武器', '远程武器', '近战同律武器', '远程同律武器']
            )

    def test_each_tab_has_its_own_age(self):
        old = Store(self.path, now=lambda: time.time() - 40 * 86400)
        for kind in ('角色', '近战武器', '远程武器'):
            old.put_part('roster', 'kind', kind, (0, 1), [{'kind': kind, 'name': '甲甲', 'owned': False, 'level': 0}])
        Store(self.path).put_part('roster', 'kind', '角色', (1, 1), [{'kind': '角色', 'name': '甲甲', 'owned': True, 'level': 0}])
        got = self.ask(save=False, section='roster')
        self.assertEqual(got['hours_ago'], 960)
        self.assertEqual({k: at['hours_ago'] for k, at in got['parts'].items()}, {'角色': 0, '近战武器': 960, '远程武器': 960})

    def test_a_long_list_comes_in_parts_with_the_whole_count(self):
        first, last = self.ask(section='material_recipes'), self.ask(section='material_recipes', offset=70, limit=50)
        self.assertEqual((len(first['items']), first['total']), (50, 80))
        self.assertEqual((len(last['items']), last['total'], last['items'][0]['owned']), (10, 80, 71))
        self.assertEqual(self.ask(section='material_recipes', offset=200)['items'], [])

    def test_reading_changes_nothing_on_disk(self):
        self.assertTrue(all(part is None for part in self.ask(save=False)['sections'].values()))
        self.assertFalse(os.path.exists(self.path))
        for broken in ('{"version": 1,', '{"version": 99}', '[]'):
            with open(self.path, 'w', encoding='utf-8') as f:
                f.write(broken)
            self.assertIn('无法识别', self.ask(save=False))
            with open(self.path, encoding='utf-8') as f:
                self.assertEqual(f.read(), broken)
            self.assertEqual(os.listdir(os.path.dirname(self.path)), ['inventory.json'])


class ScanTest(InventoryCase):
    """run(会话, 扫描名, 消息) 在这里代替真正的扫描，会话只管执行。"""

    def setUp(self):
        super().setUp()
        self.go, self.runs = threading.Event(), []
        self.addCleanup(self.go.set)
        self.result = True

        def run(session, name, lines):
            self.runs.append(name)
            lines.append('武器配方 3 个')
            self.go.wait(5)
            return self.result

        def ask(do, timeout=90):
            self.timeout = timeout
            try:
                return do()
            except RuntimeError as e:
                raise Refused(f'操作失败：{e}')

        def act(what, why, check, do):
            view = mock.Mock(screen=self.screen)
            check(view)
            do(view)

        self.screen = 'world'
        self.mine = mock.Mock(id='s', ask=ask, act=act, agent='甲', goal='', count=1)
        self.tools.host.session, self.tools.host.scan = self.mine, run

    def start(self, name='forge'):
        return self.tools.call('run_scan', {'session': 's', 'why': '', 'scan': name})

    def status(self):
        return json.loads(self.tools.call('get_status', {})['content'][0]['text'])['scan']

    def finished(self):
        self.go.set()
        end = time.monotonic() + 5
        while self.status()['running'] and time.monotonic() < end:
            time.sleep(0.01)
        return self.status()

    def test_it_answers_at_once_and_the_status_tells_the_rest(self):
        self.assertIsNone(self.status())
        begun = json.loads(self.start()['content'][0]['text'])
        self.assertEqual((begun['name'], begun['running'], begun['succeeded']), ('forge', True, None))
        self.assertEqual(self.timeout, float('inf'))
        self.assertEqual(self.status()['lines'], ['武器配方 3 个'])
        done = self.finished()
        self.assertEqual((done['running'], done['succeeded'], done['why']), (False, True, ''))
        with mock.patch('src.session.tools.time', mock.Mock(monotonic=lambda: time.monotonic() + 100)):
            self.assertEqual(self.status()['seconds'], done['seconds'])

    def test_it_is_never_started_twice_and_other_actions_wait(self):
        self.start()
        for answer in (self.start(), self.start('letters'), self.tools.call('look', {'session': 's'})):
            self.assertIn('正在进行', answer['content'][0]['text'])
            self.assertTrue(answer['isError'])
        self.finished()
        self.assertEqual(self.runs, ['forge'])
        self.assertNotIn('isError', self.start('letters'))

    def test_a_failed_scan_says_so(self):
        self.result = False
        self.start()
        done = self.finished()
        self.assertEqual((done['succeeded'], done['why']), (False, '操作失败：扫描任务未完成'))

    def test_one_that_could_not_start_is_refused_and_the_last_result_stays(self):
        self.start()
        self.finished()
        self.screen = 'dungeon'
        for _ in range(2):
            self.assertIn('正在关卡中', self.start('letters')['content'][0]['text'])
        self.assertEqual((self.status()['name'], self.runs), ('forge', ['forge']))

    def test_a_refused_scan_does_not_hide_one_that_began_meanwhile(self):
        def made(name):
            scan = Scan(name)
            if name == 'letters':
                wait = scan.known.wait

                def late(timeout):
                    wait(timeout)
                    self.screen = 'world'
                    self.start('forge')

                scan.known.wait = late
            return scan

        self.screen = 'dungeon'
        with mock.patch('src.session.tools.Scan', made):
            self.assertIn('正在关卡中', self.start('letters')['content'][0]['text'])
        self.assertEqual((self.status()['name'], self.status()['running']), ('forge', True))
        self.assertIn('正在进行', self.start('wedges')['content'][0]['text'])
        self.assertEqual(self.runs, ['forge'])

    def test_the_file_is_left_alone_while_a_scan_may_replace_it(self):
        self.ask(section='material_recipes')
        self.start()
        with mock.patch('builtins.open', side_effect=PermissionError):
            self.assertEqual(self.ask(save=False, section='material_recipes')['total'], 80)
        self.finished()
        self.data['material_recipes']['items'].clear()
        self.assertEqual(self.ask(section='material_recipes')['total'], 0)


class ServerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.mark = os.path.join(folder.name, 'config', 'agent.json')

    def test_a_call_goes_through_and_only_while_the_task_runs(self):
        calls = []
        with serving(lambda name, given: calls.append((name, given)) or said({'好': 1}), self.mark):
            self.assertEqual(mcp.forward('look', {'session': 'a'}, self.mark), said({'好': 1}))
        self.assertEqual(calls, [('look', {'session': 'a'})])
        self.assertFalse(os.path.exists(self.mark))
        self.assertEqual(mcp.forward('look', {'session': 'a'}, self.mark), failed(mcp.CLOSED))

    def test_a_mark_left_by_a_crash_reads_as_not_running(self):
        with serving(lambda *_: None, self.mark):
            with open(self.mark, encoding='utf-8') as f:
                left = f.read()
        with open(self.mark, 'w', encoding='utf-8') as f:
            f.write(left)
        self.assertEqual(mcp.forward('get_status', {}, self.mark), failed(mcp.CLOSED))

    def test_requests_without_the_token_are_refused(self):
        call = mock.Mock()
        with serving(call, self.mark) as port:
            for headers in ({}, {'authorization': 'Bearer x'}):
                with self.assertRaises(urllib.error.HTTPError) as e:
                    urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{port}/mcp', b'{}', headers), timeout=5)
                self.assertEqual(e.exception.code, 403)
                e.exception.close()
        call.assert_not_called()

    def test_requests_that_are_too_long_or_broken_are_refused(self):
        call = mock.Mock()
        with serving(call, self.mark) as port:
            with open(self.mark, encoding='utf-8') as f:
                token = {'authorization': f'Bearer {json.load(f)["token"]}'}
            for body, headers, code in ((b'{', {}, 400), (b'{}', {'content-length': str(1 << 21)}, 413)):
                with self.assertRaises(urllib.error.HTTPError) as e:
                    urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{port}/mcp', body, {**token, **headers}), timeout=5)
                self.assertEqual(e.exception.code, code)
                e.exception.close()
        call.assert_not_called()

    def test_a_lost_answer_may_still_have_been_done(self):
        os.makedirs(os.path.dirname(self.mark))
        with socket.create_server(('127.0.0.1', 0)) as server:
            with open(self.mark, 'w', encoding='utf-8') as f:
                json.dump({'port': server.getsockname()[1], 'token': 'x'}, f)

            def hang_up():
                asked, _ = server.accept()
                with asked:
                    asked.recv(65536)

            threading.Thread(target=hang_up, daemon=True).start()
            answer = mcp.forward('click', {'session': 'a'}, self.mark)
        self.assertTrue(answer['isError'])
        self.assertIn('操作可能已执行', answer['content'][0]['text'])

    def test_tools_are_listed_even_when_the_task_is_not_running(self):
        lines = [
            {'id': 0, 'method': 'initialize', 'params': {}},
            {'method': 'notifications/initialized'},
            {'id': 1, 'method': 'tools/list'},
            {'id': 2, 'method': 'tools/call', 'params': {'name': 'get_status'}},
        ]
        env = {**os.environ, 'PYTHONIOENCODING': 'ascii', 'PI_USER_DATA_DIR': os.path.dirname(os.path.dirname(self.mark))}
        done = subprocess.run(
            [sys.executable, mcp.__file__], input='\n'.join(map(json.dumps, lines)).encode(), capture_output=True, env=env, timeout=30
        )
        answers = [json.loads(line) for line in done.stdout.decode('utf-8').splitlines()]
        self.assertEqual([a['id'] for a in answers], [0, 1, 2], done.stderr)
        self.assertEqual(len(answers[1]['result']['tools']), len(TOOLS))
        found = json.loads(answers[2]['result']['content'][0]['text'])
        self.assertEqual((found['session'], found['run']['running'], found['run']['tasks']), (None, False, []))


if __name__ == '__main__':
    unittest.main()
