# tools/check.py 能放过现在的资源，也能发现改坏的
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'tools')]

import check  # noqa: E402


def problems(checked, change=lambda nodes: None):
    """改动节点以后，check_guard 或 check_spending 报告的问题。"""
    nodes, where = check.load([])
    change(nodes)
    found = []
    checked(nodes, where, found)
    return found


def swap(old, new):
    return lambda text: text.replace(old, new)


class NodesTest(unittest.TestCase):
    """节点引用的东西都要存在，否则要到运行时才会失败。"""

    def test_what_does_not_exist_is_found(self):
        self.assertEqual(problems(check.check_nodes), [])

        def follow(nodes):
            nodes['LettersLoop']['next'].append('[JumpBack]NoSuchNode')

        def part(nodes):
            nodes['LetterGot']['recognition']['param']['all_of'].append('NoSuchNode')

        def forget(nodes):
            nodes['ClaimRenownForget']['action']['param']['custom_action_param']['forget'].append('NoSuchNode')

        def action(nodes):
            nodes['LetterNext']['action']['param']['custom_action'] = 'NoSuchAction'

        def look(nodes):
            nodes['LetterPay']['recognition'] = {'type': 'Custom', 'param': {'custom_recognition': 'NoSuchLook'}}

        def image(nodes):
            nodes['LetterLevel6']['recognition']['param']['template'] = ['Inventory/NoSuchImage.png']

        for change, told in (
            (follow, 'Letters.json: LettersLoop 引用了不存在的节点 NoSuchNode'),
            (part, 'Letters.json: LetterGot 引用了不存在的节点 NoSuchNode'),
            (forget, 'ClaimPages.json: ClaimRenownForget 引用了不存在的节点 NoSuchNode'),
            (action, 'Letters.json: LetterNext 用了没有注册的 NoSuchAction'),
            (look, 'Letters.json: LetterPay 用了没有注册的 NoSuchLook'),
            (image, 'Letters.json: LetterLevel6 缺图片 Inventory/NoSuchImage.png'),
        ):
            self.assertEqual(problems(check.check_nodes, change), [told], change.__name__)

    def test_a_name_used_twice_is_found(self):
        """后读到的会盖掉前面的，两个文件里就有一个不起作用。"""
        with tempfile.TemporaryDirectory() as folder:
            for file in ('A.json', 'B.json'):
                path = Path(folder, 'pipeline', file)
                path.parent.mkdir(exist_ok=True)
                path.write_text('{"$comment": "说明", "Same": {}}', 'utf-8')
            found = []
            with patch.object(check, 'BASE', Path(folder)):
                check.load(found)
        self.assertEqual(found, ['B.json: 节点 Same 和 A.json 里的重名'])


class LoopTest(unittest.TestCase):
    """跳转后返回的节点要有次数上限，每个节点都要有地方用到。"""

    def test_a_jump_that_could_repeat_for_ever_is_found(self):
        self.assertEqual(problems(check.check_limits), [])

        def click(nodes):
            del nodes['PopupBlankClose']['max_hit']

        def step(nodes):
            del nodes['__GalleryMenu']['max_hit']

        def scene(nodes):
            nodes['SceneAnyEnterMap']['action'] = {'type': 'Click'}

        for change in (click, step, scene):
            found = problems(check.check_limits, change)
            self.assertEqual(len(found), 1, change.__name__)
            self.assertIn('要有 max_hit', found[0])

    def test_a_node_dropped_from_its_only_list_is_found(self):
        def unused(change=lambda nodes: None):
            return problems(lambda *given: check.check_reached(*given[:2], check.read_sources(), given[2]), change)

        self.assertEqual(unused(), [])
        found = unused(lambda nodes: nodes['MoonHunterDone']['next'].remove('MoonHunterEnd'))
        self.assertEqual(found, ['MoonHunter.json: 没有地方用到 MoonHunterEnd'])


class MainTest(unittest.TestCase):
    """运行一次要做全部检查，发现问题时返回失败，持续集成才会停下。"""

    def run_main(self, change=lambda nodes: None):
        nodes, where = check.load([])
        change(nodes)
        with (
            patch.object(check, 'load', lambda problems: (nodes, where)),
            patch.object(sys, 'argv', ['check.py']),
            contextlib.redirect_stdout(io.StringIO()) as told,
        ):
            return check.main(), told.getvalue()

    def test_a_problem_fails_the_run(self):
        self.assertFalse(self.run_main()[0])

        def broken(nodes):
            nodes['LettersLoop']['next'][0] = 'NoSuchNode'
            nodes['ForgePay']['enabled'] = True
            nodes['ClaimRenown']['enabled'] = True
            nodes['MoonHunterDone']['next'].remove('MoonHunterEnd')
            del nodes['__GalleryMenu']['max_hit']
            nodes['LetterBuyMain']['desc'] = '买密函'

        failed, told = self.run_main(broken)
        self.assertTrue(failed)
        for each in (
            '不存在的节点 NoSuchNode',
            f'开头要加 {check.GUARD}',
            'ForgePay 要默认关闭',
            'ClaimRenown 要默认关闭',
            '没有地方用到 MoonHunterEnd',
            '__GalleryMenu 会跳转后返回',
            '入口 LetterBuyMain',
        ):
            self.assertIn(each, told)

    def test_results_that_differ_from_the_interface_fail_the_run(self):
        with patch.object(check, 'reported_results', lambda code: {'surprise'}):
            failed, told = self.run_main()
        self.assertTrue(failed)
        self.assertIn('Farm 的结果 surprise 没有写在 jobs.ts 的 results 中', told)


class GuardTest(unittest.TestCase):
    """执行输入动作的节点前面都要先看反作弊提示。"""

    def test_a_list_without_the_guard_is_found(self):
        self.assertEqual(problems(check.check_guard), [])

        def custom(nodes):
            nodes['LettersLoop']['next'].remove(check.GUARD)

        def mark(nodes):
            nodes['TheatreLost']['next'].remove(check.GUARD)

        def enough(nodes):
            reco = {'type': 'Custom', 'param': {'custom_recognition': 'Enough'}}
            nodes['MoonHunterEnd'].update(recognition=reco, action={'type': 'Click'})
            nodes['MoonHunterFinished']['next'] = ['MoonHunterEnd']

        def dot(nodes):
            nodes['MoonHunterEnd']['action'] = {'type': 'Custom', 'param': {'custom_action': 'TapDot'}}
            nodes['MoonHunterFinished']['next'] = ['MoonHunterEnd']

        def late(nodes):
            links = nodes['LettersLoop']['next']
            links.append(links.pop(links.index(check.GUARD)))

        for change in (custom, mark, enough, dot, late):
            self.assertEqual(len(problems(check.check_guard, change)), 1, change.__name__)


class SpendingRuleTest(unittest.TestCase):
    """tools/check.py 能发现绕过核对的改法。"""

    def problems(self, change):
        return problems(check.check_spending, change)

    def test_the_rule(self):
        self.assertEqual(self.problems(lambda nodes: None), [])

        def enable(nodes):
            nodes['ForgePay']['enabled'] = True

        def shortcut(nodes):
            nodes['UnlockLeave']['next'] = ['SourcePay']

        def skip(nodes):
            nodes['RecallPay']['recognition']['param']['all_of'] = ['__RecallPayButton']

        def borrow(nodes):
            nodes['UnlockLeave']['recognition'] = {'type': 'And', 'param': {'all_of': ['__SourcePayButton']}}

        def hurry(nodes):
            nodes['UnlockLeave']['recognition'] = {'type': 'OCR', 'param': {'expected': ['加速铸造']}}

        def step(nodes):
            nodes['ForgeMakeClose']['recognition']['param']['custom_recognition_param']['is'] = 'pay'

        def seventh(nodes):
            nodes['__SourcePayTitle']['recognition']['param']['expected'] = ['根源']

        def press(nodes):
            nodes['__SourcePayButton']['action'] = {'type': 'Click'}

        def link(nodes):
            nodes['UnlockLeave']['next'] = ['__SourcePayButton']

        def either(nodes):
            nodes['UnlockLeave']['recognition'] = {'type': 'Or', 'param': {'any_of': ['__SourcePayButton']}}

        def blind(nodes):
            nodes['LetterNext'] = {'action': {'type': 'Click', 'param': {'target': [742, 517, 60, 14]}}}
            nodes['LettersLoop']['next'].append('LetterNext')

        def target(nodes):
            nodes['UnlockBack'] = {'action': {'type': 'Click', 'param': {'target': '__LetterPayButton'}}}

        def plain(nodes):
            nodes['UnlockBack'] = {'recognition': {'type': 'OCR', 'param': {'expected': ['^确定$']}}, 'action': {'type': 'Click'}}

        def space(nodes):
            nodes['LettersLoop']['next'].append('[JumpBack]ClaimSpace')

        def other_key(nodes):
            nodes['UnlockBack']['action'] = {'type': 'ClickKey', 'param': {'key': 32}}

        for change, told in (
            (enable, '要默认关闭'),
            (shortcut, '不能直接走到'),
            (skip, '要依次核对'),
            (borrow, '核对的内容'),
            (hurry, '会花费东西的按钮'),
            (step, '会花费东西的按钮'),
            (seventh, '第七根源'),
            (press, '只能用来识别'),
            (link, '不能使用'),
            (either, '不能使用'),
            (blind, '要由 agent 识别'),
            (target, '要由 agent 识别'),
            (plain, '要由 agent 识别'),
            (space, '只能按 Esc'),
            (other_key, '只能按 Esc'),
        ):
            self.assertIn(told, '\n'.join(self.problems(change)), change.__name__)


class GivingTest(unittest.TestCase):
    """惠赠物品只在「惠赠」界面提交，并且只在勾选「声名」时。"""

    def test_another_way_to_the_submit_button_is_found(self):
        self.assertEqual(problems(check.check_giving), [])

        def enable(nodes):
            del nodes['ClaimRenown']['enabled']

        def button(nodes):
            nodes['ClaimRenownPage']['next'].append('[JumpBack]ClaimRenownSubmit')

        def page(nodes):
            nodes['ClaimGuild']['next'] = ['ClaimRenownGiftPage']

        def region(nodes):
            nodes['ClaimGuild']['on_error'] = ['ClaimRenownPage']

        for change, told in ((enable, '要默认关闭'), (button, '不能直接走到'), (page, '不能直接走到'), (region, '不能直接走到')):
            found = problems(check.check_giving, change)
            self.assertEqual((len(found), told in ''.join(found)), (1, True), change.__name__)


class InterfaceTest(unittest.TestCase):
    """assets/tasks、jobs.ts 和界面代码互相对得上。"""

    def problems(self, file='', edit=None, without=None):
        """用 edit 改动一个文件的内容，或者去掉一个节点的动作以后报告的问题。"""
        nodes = check.load([])[0]
        if without:
            del nodes[without]['action']
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            shutil.copytree(check.ASSETS / 'tasks', root / 'assets' / 'tasks')
            shutil.copy(check.ASSETS / 'interface.json', root / 'assets')
            shutil.copytree(check.JOBS.parent.parent, root / 'mxu')
            if file:
                text = (root / file).read_text('utf-8')
                self.assertNotEqual(edit(text), text)
                (root / file).write_text(edit(text), 'utf-8')
            found = []
            with patch.object(check, 'ASSETS', root / 'assets'), patch.object(check, 'JOBS', root / 'mxu' / 'ui' / 'jobs.ts'):
                check.check_interface(nodes, found)
            return found

    def test_the_project_has_no_problems(self):
        found = []
        nodes, where = check.load(found)
        check.check_nodes(nodes, where, found)
        self.assertEqual(found + self.problems(), [])

    def test_a_task_that_does_nothing_is_found(self):
        self.assertIn('入口 TestNoticeMain 什么都不做', ''.join(self.problems(without='TestNoticeMain')))

    def test_a_task_that_cannot_simply_be_aborted_must_say_so(self):
        jobs = 'mxu/ui/jobs.ts'
        found = '\n'.join(self.problems(jobs, swap('leaves: true', 'manual: true')))
        for task in ('Letters', 'Farm', 'Nightbook', 'Commission', 'Theatre', 'MoonHunter', 'Fishing'):
            self.assertIn(f'{task} 是否会进入关卡', found)
        self.assertEqual(len(self.problems(jobs, swap('Claim: {', 'Claim: { leaves: true,'))), 1)
        for old, new in (('abortable:', 'other:'), ("abortable: (v) => v.pick('", "abortable: (v) => v.pick('Other")):
            found = '\n'.join(self.problems(jobs, swap(old, new)))
            for task in ('LetterBuy', 'ForgeMake', 'Unlock'):
                self.assertRegex(found, f'{task} 的「.*」会消耗物品，要在 jobs.ts 的 abortable', new)

    def test_what_a_task_uses_must_be_written_in_the_interface(self):
        found = self.problems('mxu/ui/jobs.ts', swap("'UnlockMode') === '直接解锁'", "'UnlockMode') === '直接铸造'"))
        self.assertIn('Unlock 的「直接解锁」会消耗物品，要在 jobs.ts 的 uses 中写明', found)

    def test_an_option_that_spends_must_be_reset_by_the_import(self):
        found = self.problems('mxu/ui/jobs.ts', swap("'ForgeMakeMode', 'UnlockMode'", "'UnlockMode'"))
        self.assertEqual(len(found), 1)
        self.assertIn('要把 ForgeMakeMode 写进 jobs.ts 的 MODES', found[0])

    def test_names_written_in_the_interface_code_must_exist(self):
        for file, old, new, name in (
            ('assets/tasks/Runs.json', '"不限局数"', '"无限"', '不限局数'),
            ('assets/tasks/Theatre.json', '"不限层数"', '"无限"', '不限层数'),
            ('assets/tasks/Letters.json', '"name": "一直等待"', '"name": "等待"', '一直等待'),
            ('assets/tasks/Settings.json', '"不使用"', '"关闭"', 'Manual 没有「不使用」'),
            ('assets/tasks/Inventory.json', '"直接铸造"', '"铸造"', '直接铸造'),
            ('assets/tasks/Inventory.json', '"entry": "LetterBuyMain"', '"entry": "Buying"', '入口 Buying 不存在'),
            ('assets/tasks/Inventory.json', '"LetterBuyTarget",', '"LetterBuyAim",', '不存在的选项 LetterBuyAim'),
            ('assets/tasks/Inventory.json', '"LetterPay": {', '"LetterPays": {', '不存在的节点 LetterPays'),
            ('assets/tasks/Inventory.json', '"default_case": "未拥有"', '"default_case": "没有的"', '默认值 没有的 不存在'),
            ('assets/tasks/LiftStop.json', '"LiftStop"', '"Lift"', 'LiftStop'),
            ('assets/tasks/TestNotice.json', '"TestNotice"', '"Notice"', 'TestNotice'),
            ('mxu/ui/Tools.tsx', "name: 'Session'", "name: 'Sessions'", 'Sessions'),
            ('mxu/web-remote.patch', "taskName !== 'LiftStop'", "taskName !== 'Unlocking'", 'Unlocking'),
        ):
            with self.subTest(name):
                self.assertIn(name, '\n'.join(self.problems(file, swap(old, new))))

    def test_an_option_may_only_switch_count_and_pass_values(self):
        for change in ('"next": ["ForgePay"]', '"recognition": "DirectHit"'):
            found = self.problems('assets/tasks/Inventory.json', swap('"LetterPay": {', f'"LetterPay": {{ {change},'))
            self.assertEqual(len(found), 1, change)

    def test_nothing_spends_until_the_player_picks_it(self):
        def first(text):
            data = json.loads(text)
            data['option']['UnlockMode'].pop('default_case')
            data['option']['UnlockMode']['cases'].reverse()
            return json.dumps(data)

        inventory, preset = 'assets/tasks/Inventory.json', '"name": "LetterBuy",'
        for file, edit in (
            (inventory, swap('"default_case": "只列出计划"', '"default_case": "直接解锁"')),
            (inventory, first),
            ('assets/tasks/Presets.json', swap(preset, preset + '"option": {"LetterBuyMode": "直接购买"},')),
        ):
            self.assertIn('不能是默认值', '\n'.join(self.problems(file, edit)))

    def test_a_preset_holds_nothing_from_one_computer(self):
        """预设会带到每台电脑上。"""
        name = '"name": "LetterBuy",'
        for text in ('C:/Games/start.exe', 'https://example.com', '__MXU_LAUNCH__'):
            found = self.problems('assets/tasks/Presets.json', swap(name, f'{name} "note": "{text}",'))
            self.assertIn('含有只属于某台电脑的内容', '\n'.join(found), text)

    def test_only_its_own_option_hands_in_items(self):
        claim, own = 'assets/tasks/Claim.json', '"ClaimRenown": { "enabled": true }'
        for old, new in (
            ('"ClaimGuild": { "enabled": true }', f'"ClaimGuild": {{ "enabled": true }}, {own}'),
            ('"entry": "ClaimMain",', f'"entry": "ClaimMain", "pipeline_override": {{ {own} }},'),
        ):
            self.assertIn('只有「声名」选项', '\n'.join(self.problems(claim, swap(old, new))))

    def test_an_input_that_could_break_the_settings_is_found(self):
        field = {'name': 'n', 'default': '3', 'pipeline_type': 'int', 'verify': '^[0-9]{1,3}$'}
        option = {'inputs': [field], 'pipeline_override': {'A': {'max_hit': '{n}'}}}
        for verify, bad in (('^[0-9]{1,3}$', True), ('^[0-9]*$', True), ('^(0|[1-9][0-9]*)$', False)):
            problems, field['verify'] = [], verify
            check.check_inputs({'O': option}, {}, problems)
            self.assertEqual(bool(problems), bad, verify)
        option['pipeline_override'] = {'A': {'attach': {'次数': '{n}'}}}
        for kind, kept, bad in (('int', 3, True), ('string', 4, True), ('string', 3, False)):
            problems, field['pipeline_type'] = [], kind
            check.check_inputs({'O': option}, {'A': {'attach': {'次数': kept}}}, problems)
            self.assertEqual(bool(problems), bad, (kind, kept))


class ResultsTest(unittest.TestCase):
    """tools/check.py 核对 agent 报告的结果和 jobs.ts 声明的一致。"""

    AGENT = "from custom.message import result, say\n\nresult(context, 'plan' if a else 'short' if b else 'nothing')\n"
    JOBS = "export const JOBS = {\n  Farm: { icon: 'x'%s },\n  Unlock: {\n    icon: 'y',\n  },\n};\n"

    def problems(self, declared, agent=AGENT, file='farm'):
        found = []
        check.check_results({file: agent}, self.JOBS % declared, found)
        return found

    def test_both_sides_agree(self):
        self.assertEqual(self.problems(", results: { nothing: '无', plan: '计划', short: '少' }"), [])
        self.assertEqual(self.problems('', agent="result(context, 'x')"), [])

    def test_differences_are_found(self):
        self.assertEqual(len(self.problems('')), 3)
        self.assertIn('agent 不会报告', self.problems(", results: { nothing: '无', plan: '计划', short: '少', more: '多' }")[0])

    def test_names_that_cannot_be_checked(self):
        for name in ('name', '1', "'a' if short else name"):
            self.assertIn('直接写出名称', self.problems('', agent=f'from custom.message import result\nresult(context, {name})\n')[0])
        self.assertIn('REPORTERS', self.problems('', file='claim')[0])
        self.assertIn(
            '不能叫 done',
            self.problems(", results: { done: '完成' }", agent="from custom.message import result\nresult(context, 'done')\n")[0],
        )


if __name__ == '__main__':
    unittest.main()
