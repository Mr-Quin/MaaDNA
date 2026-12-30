# 铸造武器和材料的流水线，画面是 test_smith.py 和 test_tree.py 里假的铸造页
import os
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

from custom.collect import Desk  # noqa: E402
from custom.forge import Bench, Smith, Survey  # noqa: E402
from steps import trace  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.inventory import forge as F  # noqa: E402
from tests.spending import SpendCase  # noqa: E402
from tests.telling import Reports  # noqa: E402
from tests.test_forge import astray, restless  # noqa: E402
from tests.test_inventory_pipeline import ESC, POPUPS, texts  # noqa: E402
from tests.test_smith import NAMES, Smithy, shelf  # noqa: E402
from tests.test_tree import WEAPONS, Workshop  # noqa: E402

SPACE = 32


class Rewarding(Workshop):
    """按空格领取后弹出获得物品的窗口。wait 是第几帧弹出，kind 是哪一种窗口。"""

    late = 0

    def __init__(self, wait, kind, *args, **options):
        super().__init__(*args, **options)
        self.wait = wait
        self.finish(kind)

    def finish(self, kind):
        self.kind, self.making, self.runs, self.finished = kind, ['爆弹'], {'爆弹': 2}, ('爆弹',)

    def back(self):
        self.late, self.making, self.runs = self.wait, [], {}
        self.held['爆弹'] += 2

    def screen(self):
        self.late -= self.late > 1
        return texts(30, *POPUPS[self.kind]) if self.late == 1 else super().screen()

    def click(self, x, y):
        if self.late != 1:
            super().click(x, y)
        elif abs(x * 1280 - POPUPS[self.kind][1][1]) < 9 and abs(y * 720 - POPUPS[self.kind][1][2]) < 9:
            self.late = 0


class SmithPipelineTest(SpendCase):
    def forge(self, page, *cases, **options):
        return self.run_task(page, 'ForgeMakeMain', 'ForgeMakeStart', *cases, **options)

    def setUp(self):
        self.told = Reports(self)

    def test_forging_nothing_is_told_apart(self):
        real = ('ForgeMakeMode', '直接铸造')
        self.assertTrue(self.forge(Smithy(shelf(三角缪斯={'owned': 0})), real), self.said)
        self.assertEqual((self.told.clear(), self.told.parts), ([], []))
        self.assertTrue(self.forge(Smithy(shelf(三角缪斯={'owned': 0})), ('ForgeMakeMaterials', '跳过')), self.said)
        self.assertEqual(self.told.clear(), ['plan'])
        self.assertTrue(self.forge(Smithy(shelf()), real), self.said)
        self.assertEqual(self.told.clear(), ['nothing'])
        page = Workshop({'金砂': 0, '排斥结晶': 0}, weapons=WEAPONS[:2])
        self.assertTrue(self.forge(page, real), self.said)
        self.assertEqual((self.told.parts[0], self.told.parts[-1]), ([(0, 40, '个')], [(40, 40, '个')]))
        self.assertEqual(self.told.clear(), [])
        # 刚才开始的材料还没有铸造完
        self.assertTrue(self.forge(page, real), self.said)
        self.assertEqual(self.told.clear(), ['waiting'])

    def test_forging(self):
        page = Smithy(shelf(三角缪斯={'owned': 0}, 未来之鸽={'owned': 0}), bombs=9)
        recipe = {'name': '三角缪斯', 'plans': 1, 'owned': 0, 'ready': True, 'costs': []}
        saved = {'weapon_recipes': {'read_at': 1, 'items': [recipe]}}
        self.assertTrue(self.forge(page, ('ForgeMakeMode', '直接铸造'), saved=saved), self.said)
        self.assertEqual((page.making, self.keys), (['三角缪斯', '未来之鸽'], []))
        self.assertIn('共开始铸造 2 把武器：三角缪斯、未来之鸽', self.said)
        self.assertEqual(self.saved['weapon_recipes']['items'], [{**recipe, 'plans': 0, 'ready': None, 'making': True}])

    def test_forging_is_rehearsed_by_default(self):
        page = Smithy(shelf(三角缪斯={'owned': 0}, 未来之鸽={'owned': 0}))
        self.assertTrue(self.forge(page, ('ForgeMakeMaterials', '跳过')), self.said)
        self.assertEqual((page.making, page.cancelled), ([], 2))
        self.assertIn('可以铸造：三角缪斯、未来之鸽。当前执行方式为「只列出计划」，未铸造', self.said)
        self.assertIn('无法判断能否同时铸造', self.said)

    def test_named_weapons(self):
        page = Smithy(shelf(), bombs=9)
        cases = ('ForgeMakeMode', '直接铸造'), ('ForgeMakeTarget', '指定名称')
        self.assertTrue(self.forge(page, *cases, attach={'名称': '孤雏的羽迹'}), self.said)
        self.assertEqual(page.making, ['孤雏的羽迹'])
        self.assertFalse(self.forge(Smithy(shelf()), *cases))
        self.assertIn('填写武器的名称', self.said)

    def test_no_more_than_the_limit(self):
        real, both = ('ForgeMakeMode', '直接铸造'), {'三角缪斯': {'owned': 0}, '未来之鸽': {'owned': 0}}
        page = Smithy(shelf(**both), bombs=9)
        self.assertTrue(self.forge(page, real, ('ForgeMakeMaterials', '跳过'), attach={'最多铸造': '1'}), self.said)
        self.assertEqual(page.making, ['三角缪斯'])
        page = Workshop({'金砂': 99, '排斥结晶': 99})
        self.assertTrue(self.forge(page, real, attach={'最多铸造': '1'}), self.said)
        self.assertEqual(page.runs, {'爆弹': 2})

    def test_a_name_is_missing_only_after_the_whole_list(self):
        """铸造够了就不再往下看，这时不能说没有找到。"""
        cases, names = (('ForgeMakeMode', '直接铸造'), ('ForgeMakeTarget', '指定名称')), {'名称': '裂魂、雾中之剑'}
        for most, missing in (('1', False), ('5', True)):
            page = Smithy(shelf(), bombs=9)
            self.assertTrue(self.forge(page, *cases, ('ForgeMakeMaterials', '跳过'), attach={**names, '最多铸造': most}), self.said)
            self.assertEqual((page.making, '没有找到「雾中之剑」' in self.said), (['裂魂'], missing))

    def test_a_click_without_an_answer_is_not_repeated(self):
        page, clicks = Smithy(shelf(三角缪斯={'owned': 0})), []
        page.ignored, click = True, page.click
        page.click = lambda x, y: (clicks.append((x, y)) if page.asking else None, click(x, y))
        self.assertFalse(self.forge(page, ('ForgeMakeMode', '直接铸造')))
        self.assertEqual((page.making, len(clicks), self.told.results), ([], 1, []))
        self.assertIn('确定铸造「三角缪斯」后，确认窗口没有关闭', self.said)

    def test_an_anti_cheat_message_stops_before_paying(self):
        self.addCleanup(anticheat.tripped.clear)
        weapon, material = Smithy(shelf(三角缪斯={'owned': 0})), Workshop({'金砂': 99, '排斥结晶': 99})
        for page, alarm in ((weapon, lambda: weapon.asking), (material, lambda: material.asking and material.times == 8)):
            with self.subTest(type(page)):
                self.assertFalse(self.forge(page, ('ForgeMakeMode', '直接铸造'), alarm=alarm))
                self.assertEqual((page.making, self.after, self.locked), ([], [], True))
                self.assertIn('已停止并锁定所有任务', self.said)

    def test_why_nothing_was_forged(self):
        real = ('ForgeMakeMode', '直接铸造')
        page = Workshop({'金砂': 99, '排斥结晶': 99})
        page.broke = True
        self.assertTrue(self.forge(page, real), self.said)
        self.assertEqual((page.runs, self.told.clear()), ({}, []))
        self.assertIn('可能是铜币不足', self.said)
        page = Smithy(shelf(三角缪斯={'owned': 0}))
        page.blurred = ('三角缪斯',)
        self.assertTrue(self.forge(page, real, ('ForgeMakeMaterials', '跳过')), self.said)
        self.assertEqual((page.making, self.told.clear()), ([], []))
        self.assertIn('「三角缪斯」有数字未能读取，已跳过', self.said)

    def test_nothing_is_forged_unless_every_check_agrees(self):
        for node in ('__ForgePayTitle', '__ForgePayButton'):
            page = Smithy(shelf(三角缪斯={'owned': 0}))
            self.assertFalse(self.forge(page, ('ForgeMakeMode', '直接铸造'), tamper=node))
            # 停在确认窗口上
            self.assertEqual((page.making, page.asking), ([], '三角缪斯'))
        for node in ('__BatchPayTitle', '__BatchPayButton'):
            page = Workshop({'金砂': 99, '排斥结晶': 99})
            self.assertFalse(self.forge(page, ('ForgeMakeMode', '直接铸造'), tamper=node))
            self.assertEqual((page.runs, page.asking, page.times), ({}, '爆弹', 8))

    def test_forging_the_missing_materials(self):
        page = Workshop({'爆弹': 2, '金砂': 54, '排斥结晶': 42})
        self.assertTrue(self.forge(page, ('ForgeMakeMode', '直接铸造')), self.said)
        self.assertEqual(page.runs, {'裂魂': 1, '爆弹': 6, '利刃药剂': 1, '排斥结晶': 10})
        self.assertIn('已开始铸造「爆弹」×6', self.said)
        self.assertIn('缺少的材料无法通过铸造补齐，已跳过：棘刺绝响（棘刺绝响的原型 50 个）', self.said)
        saved = {r['name']: r for r in self.saved['material_recipes']['items']}
        self.assertTrue(saved['爆弹']['making'])
        self.assertEqual(saved['金砂']['owned'], page.held['金砂'])

    def test_claims_first(self):
        """弹窗可能马上出来，也可能已经开始看列表了才出来。都不用离开铸造页。"""
        for wait, kind in ((1, '领取'), (6, '领取'), (1, '确认')):
            page = Rewarding(wait, kind, {'金砂': 99, '排斥结晶': 99}, weapons=WEAPONS[:3])
            with self.subTest(kind, wait=wait):
                self.assertTrue(self.forge(page, ('ForgeMakeMode', '直接铸造'), at='铸造'), self.said)
                self.assertEqual((self.keys, self.game.opened, page.runs), ([SPACE, ESC, ESC], [], {'裂魂': 1, '爆弹': 4}))
                self.assertIn('等待共用材料的武器：烈焰孤沙、薄暮契约。材料完成后再次运行「铸造武器」即可铸造', self.said)

    def test_nothing_is_claimed_when_only_planning(self):
        page = Rewarding(1, '领取', {'金砂': 99, '排斥结晶': 99}, weapons=WEAPONS[:3])
        self.assertTrue(self.forge(page, at='铸造'), self.said)
        self.assertEqual((self.keys, page.making), ([ESC, ESC], ['爆弹']))

    def test_from_the_world_and_back(self):
        """打开时列表停在中间，上次的材料说明还开着，中途有弹窗。"""
        page = Workshop({'爆弹': 9}, weapons=[*WEAPONS, *NAMES[4:]])
        page.tip, page.opens_at = ('别的材料', 1), 3
        cases = ('ForgeMakeMode', '直接铸造'), ('ForgeMakeMaterials', '跳过')
        self.assertTrue(self.forge(page, *cases, attach={'最多铸造': '1'}, at='大世界', popups=['刷新', '确认']), self.said)
        self.assertEqual(page.making, [WEAPONS[0]])
        self.assertEqual((self.game.at, self.game.opened, self.game.popups, self.game.missed), ('大世界', ['铸造'], [], []))

    def test_a_page_that_cannot_be_read_ends_with_a_message(self):
        blank, wild, late = Smithy(shelf()), restless(Smithy(shelf())), restless(Smithy(shelf()), after=1)
        lost = astray(Smithy(shelf()))
        blank.scroll = lambda down: setattr(blank, 'screen', lambda: texts(0))
        for page in (blank, wild, late, lost):
            self.assertFalse(self.forge(page, patience=300))
            self.assertIn('在铸造页长时间没有进展', self.said)
        # 每次回到顶部滚 12 下
        self.assertEqual((sum(wild.rolls), len(wild.rolls)), (0, 20 * 12))
        self.assertEqual((sum(late.rolls), len(lost.tabs)), (150, 20))

    def test_says_what_comes_after(self):
        page = Workshop({'金砂': 0, '排斥结晶': 0}, weapons=WEAPONS[:2])
        self.assertTrue(self.forge(page, ('ForgeMakeMode', '直接铸造')), self.said)
        self.assertEqual(page.runs, {'金砂': 16, '排斥结晶': 24})
        self.assertIn('全部完成约需 4 小时', self.said)
        self.assertIn('将继续铸造「爆弹」×4', self.said)

    def test_materials_are_rehearsed_by_default(self):
        page = Workshop({'金砂': 99, '排斥结晶': 99})
        self.assertTrue(self.forge(page), self.said)
        self.assertEqual(page.runs, {})
        self.assertIn('需要铸造的材料已核对，未铸造：「爆弹」×8、「利刃药剂」×2，共需铜币 500,000', self.said)
        self.assertEqual(self.keys, [])

    def test_a_bug_in_reading_or_deciding_stops_at_once_and_says_so(self):
        for where, name in ((F, 'read_page'), (Smith, 'step'), (Smith, 'take')):
            page, real, calls = Smithy(shelf(三角缪斯={'owned': 0})), getattr(where, name), []

            def broken(*args, real=real, calls=calls):
                # 已经要停下时照常运行
                if where is Smith and args[0].problem:
                    return real(*args)
                calls.append(1)
                raise KeyError('名称')

            with self.subTest(name), patch.object(where, name, broken), patch.object(trace, 'log') as log:
                self.assertFalse(self.forge(page, ('ForgeMakeMode', '直接铸造')))
                self.assertIn('程序内部错误。任务已停止', self.said)
                self.assertEqual((page.making, len(calls)), ([], 1))
                self.assertEqual(sum("KeyError: '名称'" in c.args[0] for c in log.call_args_list), 1)

    def test_a_new_run_does_not_count_the_time_since_the_last_one(self):
        desk = Desk(None, None, None, Mock())
        desk.start(Mock())
        desk.clock.idle -= 99
        ended = desk.clock.idle
        desk.start(Mock())
        desk.clock.look(object(), '')
        self.assertGreater(desk.clock.now(), ended)

    def test_only_forging_may_click_the_buttons_on_the_right(self):
        bench, store = Bench(), Mock(names=set)
        button = (F.BUTTONS[0] + F.BUTTONS[2]) / 2, F.BUTTONS[1]
        for job, step, allowed in ((Smith, 'open', True), (Smith, 'pay', True), (Smith, 'icon', False), (Survey, 'open', False)):
            bench.start(store, job)
            with self.subTest(step), patch.object(job, 'step', lambda *_, step=step: (step, button)):
                self.assertEqual(bench.step(None), (step, button) if allowed else None)


if __name__ == '__main__':
    unittest.main()
