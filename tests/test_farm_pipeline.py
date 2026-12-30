# 用真正的 MaaFramework 跑刷取魔之楔的流水线。魔之匣是 test_collection.py 里那个假的，打关卡换成掉落几样东西
import json
import os
import re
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
from custom import collect, farm, mission, screen  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.inventory import collection  # noqa: E402
from src.inventory import wedges as W  # noqa: E402
from src.inventory.store import Store  # noqa: E402
from src.run.job import Failed, Lost, Played, Unplayable, job_from  # noqa: E402
from tests.telling import Reports  # noqa: E402
from tests.test_collection import Book, wedge  # noqa: E402
from tests.test_collection_pipeline import Hands  # noqa: E402
from tests.test_inventory_pipeline import QUICK  # noqa: E402

BLOODY, LEFT = '浴血精锐士官 Lv.70', '残火帝皇之仁 Lv.70'


def shelf():
    """角色分类里有 40 个收集过的和 3 个没收集过的。"""
    kept = [wedge(n, held=1, ways=()) for n in range(38)]
    kept += [wedge(38, held=0, name='甲之乙', ways=(BLOODY,)), wedge(39, held=0, name='甲之丙', ways=(LEFT,))]
    new = [wedge(50, held=0, name='甲之丁', ways=(BLOODY,)), wedge(51, held=0, ways=()), wedge(52, held=0, ways=())]
    page = Book({'角色': (40, kept + new)})
    for n, tab in enumerate(list(W.TABS)[1:]):
        page.tabs[tab] = (1, [wedge(500 + n, held=1, ways=())])
    return page


def drop(page, name):
    """刷到一个。第一次收集到的会挪到收集过的里面。"""
    collected, wedges = page.tabs['角色']
    n = next(n for n, w in enumerate(wedges) if w['name'] == name)
    found = {**wedges[n], 'held': wedges[n]['held'] + 1}
    rest = wedges[:n] + wedges[n + 1 :]
    if n >= collected:
        page.tabs['角色'] = collected + 1, [*rest[:5], found, *rest[5:]]
    else:
        wedges[n] = found


def listed(page, path, tabs=None):
    store = Store(path)
    for tab, (collected, wedges) in page.tabs.items():
        if tabs and tab not in tabs:
            continue
        fields = [{k: w[k] for k in ('name', 'color', 'held', 'kind', 'stat')} for w in wedges]
        more = [{'tab': tab, 'cap': 5, 'seen': n < collected, 'craft': None, 'letters': None} for n in range(len(wedges))]
        items = [{**f, **m, 'from': w['ways']} for f, m, w in zip(fields, more, wedges)]
        store.put_part('wedges', 'tab', tab, (collected, len(wedges)), items)


class FarmPipelineTest(unittest.TestCase):
    def farm(self, page, drops=(), saved=True, **settings):
        """drops 是每一局的结果：刷到的名称，或者要抛出的错误。saved 是已经保存过清单，写成分类时只保存过那几个。"""
        anticheat.tripped.clear()
        screen.look.key = None
        game, said, runs, drops = Hands(page), [], [], list(drops)
        ours = ('Wedge', 'Farm', '__Mission')
        override = {n: {**QUICK, 'timeout': 9000} for n in check.load([])[0] if n.startswith(ours)}
        override['InWedgeBook'] = {'recognition': {'type': 'DirectHit'}}
        override['WedgeFinish']['next'] = []
        override['FarmStart']['attach'] = {'最高等级': 'Lv.80', **settings}

        def call(session, chosen, before=0):
            runs.append((f'{job_from(chosen).target}', chosen['每局轮次'], before))
            result = drops.pop(0) if drops else None
            if isinstance(result, Exception):
                raise result
            if result:
                drop(page, result)
            return Played('')

        tell = lambda context, text, **_: said.append(text)
        resource, tasker = Resource(), Tasker()
        resource.post_bundle(str(check.BASE)).wait()
        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', lambda context: NS(read=lambda img, *_: list(game.shown.items))),
            patch.object(collect, 'enlarged', lambda *_: ''),
            patch.object(mission.Session, '__init__', lambda self, context, data: vars(self).update(context=context, nav=Mock())),
            patch.object(mission.Session, 'call', call),
            patch.object(collect, 'say', tell),
            patch.object(farm, 'say', tell),
            patch.object(screen, 'say', tell),
            patch.object(collect, 'FrameClock', lambda: screen.FrameClock(game.time)),
        ):
            path = os.path.join(data, 'inventory', 'inventory.json')
            if saved:
                listed(page, path, None if saved is True else saved)
            custom.register(resource, data)
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            job = tasker.post_task('FarmMain', override).wait()
            if saved:
                with open(path, encoding='utf-8') as f:
                    self.saved = {i['name']: i['held'] for i in json.load(f)['wedges']['items']}
        self.said, self.runs, self.page = said, runs, page
        self.assertEqual(page.bought, 0)
        return job.succeeded

    def setUp(self):
        self.told = Reports(self)

    def test_it_farms_until_nothing_is_missing(self):
        self.assertTrue(self.farm(shelf(), [None, '甲之丁', '甲之乙', '甲之丙'], 最多局数='9'), self.said)
        one, two = '夜航手册 Lv.70 「浴血精锐士官」', '夜航手册 Lv.70 「残火帝皇之仁」'
        self.assertEqual(self.runs, [(one, 20, 0), (one, 20, 1), (one, 20, 2), (two, 20, 3)])
        self.assertEqual([self.saved[n] for n in ('甲之乙', '甲之丙', '甲之丁')], [1, 1, 1])
        self.assertEqual(
            [t for t in self.said if t.startswith('已获得')], [f'已获得「{n}」（金）1 个' for n in ('甲之丁', '甲之乙', '甲之丙')]
        )
        self.assertIn('共挑战 4 局，获得', self.said[-1])

    def test_a_check_opens_only_what_is_farmed(self):
        clicks, page = [], shelf()
        select = page.click
        page.click = lambda x, y: (clicks.append((x, y)), select(x, y))
        self.assertTrue(self.farm(page, 最多局数='6'), self.said)
        # 六局一共核对七次，每次只看一格，已经选中时再点一次
        self.assertEqual(len(self.runs), 6)
        self.assertLessEqual(len(clicks), 14)
        self.assertIn('未获得', self.said[-1])
        self.assertRegex(self.said[-2], '仍可刷取.*甲之丁')
        # 核对时不说整份清单的情况，也不报读清单的进度
        self.assertNotIn('未收集的魔之楔', ''.join(self.said))
        self.assertNotIn('类', [unit for parts in self.told.parts for _, _, unit in parts])

    def test_every_counter_used_by_a_check_starts_again(self):
        """max_hit 整个任务一起算，漏掉一个，局数多了就会停在那里。"""
        nodes = check.load([])[0]
        found, left = set(), ['FarmLoop']
        while left:
            name = left.pop()
            if name not in found:
                found.add(name)
                node = nodes[name]
                left += [n.split(']')[-1] for key in ('next', 'on_error') for n in node.get(key, ())]
        counted = {n for n in found if 'max_hit' in nodes[n]}
        reset = nodes['FarmCheckStart']['action']['param']['custom_action_param']['reset']
        self.assertIn('__SceneOpenMainMenu', counted)
        self.assertEqual(counted - set(reset), set())

    def test_a_stage_that_cannot_be_played(self):
        self.assertTrue(self.farm(shelf(), [Unplayable('暂不支持', ''), '甲之丙'], 最多局数='1'), self.said)
        self.assertEqual([r[0][-7:] for r in self.runs], ['「浴血精锐士官」'[-7:], '「残火帝皇之仁」'[-7:]])
        self.assertRegex(self.said[-2], '无法挑战.*甲之乙.*甲之丁')
        self.assertFalse(self.farm(shelf(), [Unplayable('暂不支持', '')] * 9))
        self.assertIn('均无法挑战', self.said[-1])

    def test_a_run_that_cannot_go_on_ends_the_task(self):
        self.assertFalse(self.farm(shelf(), [Failed('无法继续')]))
        self.assertEqual((len(self.runs), self.said[-1]), (1, '无法继续'))

    def test_a_lost_run_moves_on_to_lower_levels(self):
        page = shelf()
        page.tabs['角色'][1].append(wedge(60, held=0, name='甲之戊', ways=('夜航手册 Lv.50',)))
        self.assertTrue(self.farm(page, [Lost('挑战失败'), '甲之戊'], 最多局数='1'), self.said)
        self.assertEqual([r[0].split('「')[0].strip() for r in self.runs], ['夜航手册 Lv.70', '夜航手册 Lv.50 第 1 个关卡'])
        self.assertIn('后续仅挑战 Lv.65 及以下的关卡', self.said)
        self.assertRegex(self.said[-2], '更高等级.*甲之乙.*甲之丁')
        self.assertIn('共挑战 1 局，另有 1 局挑战失败，获得甲之戊', self.said[-1])

    def test_only_lost_runs_fail_the_task(self):
        self.assertFalse(self.farm(shelf(), [Lost('挑战失败')], 最多局数='1'))
        self.assertEqual(len(self.runs), 1)
        self.assertIn('挑战失败 1 局', self.said[-1])

    def test_stages_above_the_limit(self):
        self.assertTrue(self.farm(shelf(), 最高等级='Lv.65'), self.said)
        self.assertEqual(self.said[-1], '等级上限内无可刷取的目标魔之楔，任务结束')
        self.assertEqual(self.runs, [])
        self.assertRegex(self.said[-2], '更高等级.*甲之乙')

    def test_names(self):
        self.assertTrue(self.farm(shelf(), ['甲之丙'], 指定=True, 名称='甲之丙、甲之乙', 最多局数='1'), self.said)
        self.assertEqual(len(self.runs), 1)
        for names, told in (('', '填写'), ('甲之无', '未找到「甲之无」')):
            self.assertFalse(self.farm(shelf(), 指定=True, 名称=names))
            self.assertEqual(self.runs, [])
            self.assertIn(told, ''.join(self.said))

    def test_without_a_list_it_reads_one_first(self):
        self.assertTrue(self.farm(shelf(), ['甲之丁'], saved=False, 最多局数='1'), self.said)
        self.assertEqual(len(self.runs), 1)
        self.assertIn('已获得「甲之丁」（金）1 个', self.said)

    def test_a_list_that_was_cut_off_is_read_again(self):
        page = shelf()
        page.tabs['近战武器'][1].append(wedge(70, held=0, name='甲之己', ways=(BLOODY,)))
        self.assertTrue(self.farm(page, ['甲之丁'], saved=('角色',), 最多局数='1'), self.said)
        self.assertTrue(any(re.search('可能掉落 3 种.*甲之己', t) for t in self.said), self.said)

    def test_wrong_settings_are_told_before_the_list_is_read(self):
        for wrong in ({'指定': True, '名称': ''}, {'最多局数': '0'}):
            page = shelf()
            page.click = lambda x, y: self.fail('不该操作游戏')
            self.assertFalse(self.farm(page, saved=False, **wrong))
            self.assertEqual(len(self.said), 1)

    def test_a_list_that_cannot_be_read_is_not_tried_again(self):
        page = shelf()
        page.deaf = 9999
        with patch.object(collection, 'OPEN_WAIT', 0.3):
            self.assertFalse(self.farm(page, saved=False))
        self.assertEqual(self.runs, [])

    def test_nothing_to_farm_is_not_an_error(self):
        page = shelf()
        page.tabs['角色'] = (3, [wedge(n, held=1) for n in range(3)])
        self.assertTrue(self.farm(page), self.said)
        self.assertEqual((self.runs, self.told.clear()), ([], ['nothing']))
        self.assertTrue(self.farm(shelf(), 最高等级='Lv.65'), self.said)
        self.assertEqual(self.told.clear(), ['nothing'])
        self.assertTrue(self.farm(shelf(), ['甲之丙'], 最多局数='1'), self.said)
        self.assertEqual(self.told.results, [])

    def test_a_dead_click_ends_with_a_message(self):
        page = shelf()
        page.deaf = 99
        with patch.object(collection, 'OPEN_WAIT', 0.3):
            self.assertFalse(self.farm(page))
        self.assertIn('说明没有变化', ''.join(self.said))
        self.assertEqual(self.runs, [])


if __name__ == '__main__':
    unittest.main()
