# 用真正的 MaaFramework 跑获取角色和武器的流水线。商店、铸造页和整备页都是假的，打关卡换成掉落几样东西
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from maa.resource import Resource
from maa.tasker import Tasker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402
import custom  # noqa: E402
from custom import collect, forge, goal, inventory, mission, screen, unlock  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.inventory import forge as F  # noqa: E402
from src.inventory import letters as L  # noqa: E402
from src.inventory.catalog import recipe  # noqa: E402
from src.run.job import Played, job_from  # noqa: E402
from tests import spending  # noqa: E402
from tests.telling import Reports  # noqa: E402
from tests.test_goals import held, offer, person  # noqa: E402
from tests.test_inventory import Shop  # noqa: E402
from tests.test_inventory_pipeline import BUY, Counter, joined  # noqa: E402
from tests.test_pursuit import arm  # noqa: E402
from tests.test_tree import Workshop  # noqa: E402
from tests.test_unlock import Loadout, Person  # noqa: E402

GUN, SWORD = '裂魂', '烈焰孤沙'
PART = next(name for name, need in recipe(GUN).costs if need == 1)
HERE = {'recognition': {'type': 'DirectHit'}}


class Hands(Counter):
    """画面跟着现在该做的事走：商店、铸造页或整备页。"""

    def __init__(self, forge, shop, loadout):
        super().__init__(shop)
        self.forge, self.loadout, self.visits = forge, loadout, []

    @property
    def page(self):
        step = goal.NOW.pursuit.step() if goal.NOW.pursuit else 'buy' if inventory.desk.job else 'forge'
        if goal.NOW.pursuit and step in ('forge', 'loadout', 'buy') and self.visits[-1:] != [step]:
            self.visits.append(step)
        return {'buy': self.shop, 'loadout': self.loadout}.get(step, self.forge)

    def screencap(self):
        self.shown = self.shop.shown_now = self.page.screen()
        return self.shown.img

    def click(self, x, y):
        if self.page is self.shop:
            return super().click(x, y)
        self.page.click(x / 1280, y / 720)
        return True

    def scroll(self, dx, dy):
        if self.page is self.shop:
            return super().scroll(dx, dy)
        self.page.scroll(dy < 0)
        return True

    def click_key(self, keycode):
        assert self.page is not self.shop, '在商店按了键'
        self.page.back()
        return True


class Claiming(Workshop):
    """按了领取以后，记下当时选好的目标。"""

    claimed = ()

    def back(self):
        self.claimed = [*self.claimed, goal.NOW.pursuit]


class GoalPipelineTest(unittest.TestCase):
    def setUp(self):
        self.told = Reports(self)

    REAL = ('GoalMode', '直接执行')

    def go(self, *cases, workshop=None, shop=None, people=(), drops=(), saved=None, inputs=None, more=None):
        """drops 是每一局的结果：Played，或者会改动假界面的函数。"""
        anticheat.tripped.clear()
        forge.bench.__init__()
        inventory.desk.__init__()
        unlock.DESK.start(None)
        goal.NOW.start(None, None)
        screen.look.key = None
        workshop = workshop or Workshop({'爆弹': 9}, weapons=(SWORD, GUN), owned=(SWORD,))
        shop = shop or Shop({L.CHARACTERS: [['止流', 2, 0, False]], L.WEAPONS: [[GUN, None, 0, False]]}, 999)
        game, said, runs, drops = Hands(workshop, shop, Loadout(*people or [Person('止流', 3, 2)])), [], [], list(drops)
        with open(check.ASSETS / 'tasks' / 'Goal.json', encoding='utf-8') as f:
            options = json.load(f)['option']
        override = {}

        def add(changes):
            for node, what in changes.items():
                mine = override.setdefault(node, {})
                mine['attach'] = {**mine.get('attach', {}), **what.get('attach', {})}
                mine.update({k: v for k, v in what.items() if k != 'attach'})

        for option, case in cases or [('GoalKinds', '武器')]:
            add(next(c for c in options[option]['cases'] if c['name'] == case).get('pipeline_override', {}))
        add({'GoalStart': {'attach': inputs or {}}})
        nodes = check.load([])[0]
        for name in nodes:
            if name.startswith(('Goal', 'Letter', '__Letter', 'Forge', 'Unlock')):
                override.setdefault(name, {}).update(post_delay=0, rate_limit=0, timeout=4000)
        for node, roi in {**spending.SEEN, '__LetterPayButton': [round(BUY[0] * 1280) - 10, round(BUY[1] * 720) - 10, 20, 20]}.items():
            override[node] = {'recognition': {'type': 'DirectHit', 'param': {'roi': roi}}}
        for node in ('InForge', 'InLoadout', 'InLetterShop', 'LetterGot', '__LetterPayTitle'):
            override.setdefault(node, {}).update(HERE)
        for node in ('ForgeMakeFinish', 'UnlockFinish', 'LettersFinish', 'GoalRoster', 'GoalClaimed'):
            override[node].update(next=[])
        for node, what in (more or {}).items():
            override.setdefault(node, {}).update(what)

        def call(session, chosen, before=0):
            runs.append((f'{job_from(chosen).target}', chosen['每局轮次'], before, session.letter_only(chosen['密函'])))
            result = drops.pop(0) if drops else None
            if isinstance(result, Played):
                return result
            if result:
                result()
            return Played('')

        tell = lambda context, text, **_: said.append(text)
        read = lambda context, image, *regions: ''.join(F.text(game.shown, r) for r in regions)
        waits = lambda session, note, done, most: said.append(f'{note}，等待刷新')
        resource, tasker = Resource(), Tasker()
        resource.post_bundle(str(check.BASE)).wait()
        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', lambda context: NS(read=lambda img, *_: list(game.shown.items))),
            patch.object(forge, 'enlarged', read),
            patch.object(collect, 'enlarged', read),
            patch.object(inventory, 'zoomed', lambda context, image, region: joined(game.shown, region)),
            patch.object(mission.Session, '__init__', lambda self, context, data: vars(self).update(context=context, nav=Mock())),
            patch.object(mission.Session, 'call', call),
            patch.object(goal, 'wait_for_refresh', waits),
            patch.object(forge, 'say', tell),
            patch.object(inventory, 'say', tell),
            patch.object(unlock, 'say', tell),
            patch.object(goal, 'say', tell),
            patch.object(screen, 'say', tell),
        ):
            path = os.path.join(data, 'inventory', 'inventory.json')
            os.makedirs(os.path.dirname(path))
            kinds = {'角色': 1, '近战武器': 1, '远程武器': 1}
            data_now = {
                **held('roster', [person('止流', level=2), arm(SWORD, True, 5), arm(GUN)], read=kinds),
                **held('characters', {'止流': offer(2)}),
                **held('weapons', {GUN: offer(owned=False, level=None)}),
                **(saved or {}),
            }
            with open(path, 'w', encoding='utf-8') as f:
                json.dump({'version': 1, **data_now}, f)
            custom.register(resource, data)
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            job = tasker.post_task('GoalMain', override).wait()
            with open(path, encoding='utf-8') as f:
                self.saved = json.load(f)
        self.said, self.runs, self.game, self.results = said, runs, game, self.told.clear()
        return job.succeeded

    def test_a_weapon_from_letters_to_the_forge(self):
        workshop = Workshop({'爆弹': 9, PART: 0}, weapons=(SWORD, GUN), owned=(SWORD,))
        drops = [None, lambda: workshop.held.update({PART: 1})]
        self.assertTrue(self.go(self.REAL, ('GoalKinds', '武器'), workshop=workshop, drops=drops), self.said)
        self.assertEqual([r[1:3] for r in self.runs], [(10, 0), (10, 1)])
        self.assertIn('武器', self.runs[0][0])
        self.assertEqual(self.game.visits, ['forge', 'buy', 'forge', 'buy', 'forge'])
        self.assertEqual(sum(n for _, n in self.game.shop.paid), 10)
        self.assertEqual(workshop.making, [GUN])
        self.assertEqual((self.results, self.said[-1]), ([], f'任务结束，共挑战 2 局，使用线索 100 个。开始铸造「{GUN}」'))

    def test_only_a_plan_by_default(self):
        workshop = Workshop({'爆弹': 9, PART: 0}, weapons=(SWORD, GUN), owned=(SWORD,))
        self.assertTrue(self.go(workshop=workshop), self.said)
        self.assertEqual((self.runs, self.game.shop.paid, workshop.making, self.results), ([], [], [], ['plan']))
        self.assertIn('购买密函 10 张', self.said[-1])
        self.assertTrue(self.go(), self.said)
        self.assertEqual((self.game.forge.making, self.game.visits), ([], ['forge']))
        self.assertIn(f'可以铸造「{GUN}」', self.said[-1])
        self.assertTrue(self.go(workshop=Workshop({'爆弹': 0}, weapons=(GUN,))), self.said)
        self.assertEqual((self.game.forge.runs, self.results), ({}, ['plan']))
        self.assertIn(f'为「{GUN}」铸造共用材料「爆弹」×2，共需铜币', self.said[-1])

    def test_finished_weapons_are_claimed_before_choosing(self):
        workshop = Claiming({'爆弹': 9}, weapons=(GUN,))
        seen = {'ForgeMakeClaim': {'recognition': {'type': 'DirectHit'}, 'max_hit': 1, 'post_wait_freezes': 0}}
        self.assertTrue(self.go(self.REAL, ('GoalKinds', '武器'), workshop=workshop, more=seen), self.said)
        self.assertEqual(workshop.claimed, [None])

    def test_the_shop_list_is_read_first_when_there_is_none(self):
        workshop = Workshop({'爆弹': 9, PART: 0}, weapons=(GUN,))
        self.assertTrue(self.go(workshop=workshop, saved={'weapons': {}, 'characters': {}}), self.said)
        self.assertEqual(set(self.saved['weapons']['items']), {GUN})
        self.assertIn(f'为「{GUN}」购买密函 10 张', self.said[-1])

    def test_a_character(self):
        him = Person('止流', 25, 2)
        drops = [lambda: setattr(him, 'pieces', 31)]
        self.assertTrue(self.go(self.REAL, ('GoalKinds', '角色'), people=[him], drops=drops), self.said)
        self.assertEqual((him.level, him.pieces, len(self.runs)), (3, 1, 1))
        self.assertEqual(self.game.visits, ['loadout', 'buy', 'loadout'])
        self.assertIn('解锁「止流」的第三根源', self.said[-1])

    def test_named_ones(self):
        named = ('GoalTarget', '指定名称')
        self.assertTrue(self.go(self.REAL, named, inputs={'名称': f'{SWORD}、{GUN}', '最多局数': '1'}), self.said)
        self.assertTrue(any(f'「{SWORD}」已满级' in t for t in self.said))
        self.assertEqual(self.game.forge.making, [GUN])
        self.assertFalse(self.go(self.REAL, named, inputs={'名称': '没有这个'}))
        self.assertIn('没有这个', self.said[-1])
        self.assertFalse(self.go(self.REAL, named))
        self.assertIn('填写角色或武器的名称', self.said[-1])
        self.assertEqual(self.game.visits, [])

    def test_the_ends_are_told_apart(self):
        lacking = lambda **held: Workshop({'爆弹': 9, PART: 0, **held}, weapons=(SWORD, GUN), owned=(SWORD,))
        weapons, gone = ('GoalKinds', '武器'), Played('没有合适的委托', skipped=True)
        self.assertTrue(self.go(self.REAL, weapons, workshop=lacking(), inputs={'最多局数': '1'}))
        self.assertEqual((len(self.runs), self.results), (1, ['limit']))
        poor = Shop({L.WEAPONS: [[GUN, None, 0, False]]}, 5)
        self.assertTrue(self.go(self.REAL, weapons, workshop=lacking(), shop=poor))
        self.assertEqual((self.runs, self.results), ([], ['short']))
        self.assertTrue(self.go(self.REAL, weapons, workshop=lacking(), drops=[gone]))
        self.assertEqual(self.results, ['no_mission'])
        self.assertTrue(self.go(self.REAL, weapons, ('GoalNone', '等到下次刷新'), workshop=lacking(), drops=[gone, gone]))
        self.assertEqual((len(self.runs), self.results, sum('等待刷新' in t for t in self.said)), (2, ['no_mission'], 1))

    def test_a_goal_that_cannot_go_on(self):
        lacking = lambda **held: Workshop({'爆弹': 9, PART: 0, **held}, weapons=(SWORD, GUN), owned=(SWORD,))
        weapons = ('GoalKinds', '武器')
        none = Played('没有可用的密函', skipped=True, letters_left=False)
        self.assertTrue(self.go(self.REAL, weapons, workshop=lacking(), drops=[none]))
        self.assertEqual(self.results, ['stuck'])
        self.assertTrue(self.go(self.REAL, weapons, workshop=lacking(**{PART: 1, '爆弹': 0})))
        self.assertEqual((self.runs, self.results), ([], ['waiting']))
        done = held('roster', [arm(GUN, True, 5)], read={'角色': 1, '近战武器': 1, '远程武器': 1})
        self.assertTrue(self.go(self.REAL, weapons, saved=done))
        self.assertEqual((self.game.visits, self.results), ([], ['nothing']))

    def test_nothing_is_paid_unless_every_check_agrees(self):
        for node in ('__ForgePayTitle', '__ForgePayButton', '__LetterPayTitle', '__LetterPayButton'):
            workshop = Workshop({'爆弹': 9, **({PART: 0} if 'Letter' in node else {})}, weapons=(GUN,))
            more = {node: spending.MISSING, 'ForgeMakeLoop': {'timeout': 1200}, 'LettersLoop': {'timeout': 1200}}
            self.assertFalse(self.go(self.REAL, ('GoalKinds', '武器'), workshop=workshop, more=more))
            self.assertEqual((workshop.making, self.game.shop.paid, self.runs), ([], [], []))

    def test_every_counter_used_by_a_visit_starts_again(self):
        """max_hit 整个任务一起算，漏掉一个，局数多了就会停在那里。"""
        nodes = check.load([])[0]
        for start in ('GoalForge', 'GoalLoadout', 'GoalBuy'):
            found, left = set(), [start]
            while left:
                name = left.pop()
                if name not in found:
                    found.add(name)
                    node = nodes[name]
                    links = [node.get(key, ()) for key in ('next', 'on_error')]
                    left += [n.split(']')[-1] for link in links for n in ([link] if isinstance(link, str) else link)]
            reset = nodes[f'{start}Start']['action']['param']['custom_action_param']['reset']
            self.assertEqual({n for n in found if 'max_hit' in nodes[n]} - set(reset), set())


if __name__ == '__main__':
    unittest.main()
