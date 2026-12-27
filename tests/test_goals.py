import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.inventory import advice as A  # noqa: E402
from src.inventory import goals as G  # noqa: E402

NOW = 1_800_000_000
WEDGE_TOTALS = {'角色': [250, 347], '近战武器': [74, 92], '远程武器': [1, 1], '近战同律武器': [1, 1], '远程同律武器': [2, 2]}


def recipe(name, plans=1, owned=0, costs=((2, 2, '爆弹'), (1, 1)), ready=None, batch=1):
    enough = plans != 0 and all(None not in c[:2] and c[0] >= c[1] for c in costs)
    named = lambda c: {'name': c[2], 'from': ['铸造']} if len(c) > 2 else {}
    return {
        'name': name, 'batch': batch, 'plans': plans, 'owned': owned, 'coins': 280000, 'ready': enough if ready is None else ready,
        'costs': [{'have': c[0], 'need': c[1], **named(c)} for c in costs],
    }  # fmt: skip


def offer(level=0, letters=0, owned=True, finished=False):
    return {'finished': finished, 'owned': owned, 'level': level, 'letters': letters}


def wedge(name, color='金', held=0, seen=None, craft=None, letters=None, tab='角色', stat='生命+10%', kind='角色', sources=()):
    return {
        'tab': tab, 'name': name, 'color': color, 'kind': kind, 'stat': stat, 'cap': 5, 'held': held,
        'seen': bool(held) if seen is None else seen, 'craft': craft, 'letters': letters, 'from': list(sources),
    }  # fmt: skip


def person(name, owned=True, level=0, kind='角色'):
    return {'kind': kind, 'name': name, 'owned': owned, 'level': level}


def held(section, items, at=NOW, **more):
    return {section: {'read_at': at, **more, 'items': items}}


def names(found):
    return [g['name'] for g in found]


class SourceTest(unittest.TestCase):
    def test_the_levels_are_those_of_the_task(self):
        with open(os.path.join(ROOT, 'assets', 'tasks', 'Nightbook.json'), encoding='utf-8') as f:
            cases = json.load(f)['option']['NightbookLevel']['cases']
        self.assertEqual([f'Lv.{n}' for n in G.LEVELS], [c['name'] for c in cases])

    def test_one_level_in_many_spellings(self):
        for text in (
            '夜航手册 Lv.70',
            '夜航手册Lv.70',
            '夜航手册 LV.70',
            '夜航手册 Lv．70',
            '夜航手册 lv 70',
            '夜航手册1v.7O',
            '夜航手Lv.70',
            '夜航手册Ly.70',
        ):
            self.assertEqual(G.source(text), {'do': 'nightbook', 'level': 'Lv.70', 'enemy': None}, text)
        for text in ('浴血 精锐士官 Lv.70', '浴血精锐士官LV.70', '夜航手册 浴血精锐士官 Lv.70'):
            self.assertEqual(G.source(text), {'do': 'nightbook', 'level': 'Lv.70', 'enemy': '浴血精锐士官'}, text)

    def test_a_misread_prefix(self):
        for text in ('夜肮手册Lv.70', '夜航于册Lv.70', '夜航册Lv.70'):
            self.assertEqual(G.source(text), {'do': 'nightbook', 'level': 'Lv.70', 'enemy': None}, text)
        self.assertEqual(G.source('密函 Lv.50')['do'], 'other')

    def test_the_last_two_pages_do_not_follow_the_level_of_the_enemy(self):
        for text, level in (
            ('侵蚀 帝皇之仁 Lv.80', 'Lv.75'),
            ('侵蚀“爆炸狂" Lv.75', 'Lv.80'),
            ('复仇芳尽秽兽 Lv.75', 'Lv.80'),
            ('侵蚀芳烬秽兽 Lv.75', 'Lv.75'),
            ('侵蚀精锐士官 Lv.80', 'Lv.80'),
            ('没见过的敌人 Lv.80', 'Lv.80'),
            ('夜航手册 Lv.75', 'Lv.75'),
            ('夜航手册 侵蚀红衫铁卫 Lv.75', 'Lv.80'),
        ):
            self.assertEqual(G.source(text)['level'], level, text)
        names = [n for page in G.PAGES.values() for n in page.split()]
        self.assertFalse([(a, b) for a in names for b in names if a != b and G.craft.one_off(a, b)])

    def test_other_sources(self):
        self.assertEqual(G.source('侵蚀魁蕊秽兽 LV.75'), {'do': 'nightbook', 'enemy': '侵蚀魁蕊秽兽', 'level': 'Lv.75'})
        # 手册里 Lv.20 那一页也有 Lv.10 的关卡
        self.assertEqual(G.source('爆破疾冲秽兽 Lv.10'), {'do': 'nightbook', 'enemy': '爆破疾冲秽兽', 'level': 'Lv.20'})
        self.assertEqual(G.source('命运纺锤'), {'do': 'shop', 'source': '命运纺锤'})
        # 任务里没有的等级刷不了，多半是读错了
        for text in ('重铸回收器概率获取', '夜航手册 Lv.71', '夜航手册', '深境委托 Lv.70'):
            self.assertEqual(G.source(text), {'do': 'other', 'source': text})


class CharacterTest(unittest.TestCase):
    def test_the_roster_decides_and_the_shop_tells_the_letters(self):
        roster = [
            person('甲甲', level=6),
            person('乙乙', level=2),
            person('丙丙', False),
            person('丁丁', level=None),
            person('戊戊', level=5),
        ]
        shop = {'乙乙': offer(1, 3), '丙丙': offer(None, 0, False), '甲甲': offer(6), '戊戊': offer(None, None, finished=True)}
        found = G.goals(held('roster', roster) | held('characters', shop))
        self.assertEqual([(g['name'], g['owned'], g['have'], g['want'], g['short']) for g in found],
                         [('丙丙', False, 0, 6, 6), ('乙乙', True, 2, 6, 4), ('丁丁', True, None, 6, None)])  # fmt: skip
        self.assertEqual(found[1]['ways'], [{'do': 'letters', 'name': '乙乙', 'held': 3, 'sold': True, 'needs': None}])
        self.assertEqual(found[2]['ways'], [])

    def test_what_the_shop_saw_later_is_not_lost(self):
        roster = held('roster', [person('甲甲', level=2), person('乙乙', False), person('丙丙', False), person('丁丁', level=3)], NOW - 99)
        shop = held('characters', {'甲甲': offer(4), '乙乙': offer(1), '丙丙': offer(None), '丁丁': offer(None, 0, False)})
        found = {g['name']: (g['owned'], g['have']) for g in G.goals(roster | shop)}
        # 丙丙没拥有时的 0 级不是现在的等级
        self.assertEqual(found, {'甲甲': (True, 4), '乙乙': (True, 1), '丙丙': (True, None), '丁丁': (True, 3)})

    def test_without_the_roster_the_shop_list_is_used(self):
        found = G.goals(held('characters', {'甲甲': offer(None, None, finished=True), '乙乙': offer(4), '丙丙': offer(None, None, None)}))
        self.assertEqual(
            [(g['name'], g['have'], g['short'], g['ways'][0]['held']) for g in found], [('乙乙', 4, 2, 0), ('丙丙', None, None, None)]
        )

    def test_a_shop_that_was_not_read_leaves_the_letters_open(self):
        way = G.goals(held('roster', [person('甲甲', level=1)]))[0]['ways'][0]
        self.assertEqual((way['do'], way['held'], way['sold']), ('letters', None, None))


class WeaponTest(unittest.TestCase):
    def one(self, *sections):
        data = {}
        for s in sections:
            data |= s
        found = G.goals(data)
        self.assertEqual(len(found), 1, found)
        return found[0]

    def test_one_recipe_is_not_given_to_two_weapons(self):
        roster = [person(n, level=2, kind='近战武器') for n in ('长夜之刃', '长夜之刀')]
        found = G.goals(held('roster', roster) | held('weapon_recipes', [recipe('长夜之力', owned=4)]))
        self.assertEqual([(g['name'], g['usable'], g['to_get']) for g in found], [('长夜之刃', None, None), ('长夜之刀', None, None)])

    def test_unowned_first_and_the_nearest_of_them(self):
        recipes = [
            recipe('有一把', owned=1), recipe('差得远', 0, costs=((2, 2, '爆弹'), (0, 1), (0, 1))), recipe('差一样', 0), recipe('能铸造'),
        ]  # fmt: skip
        shop = {r['name']: offer(0 if r['owned'] else None, 0, r['owned'] > 0) for r in recipes}
        self.assertEqual(names(G.goals(held('weapon_recipes', recipes) | held('weapons', shop))), ['能铸造', '差一样', '差得远', '有一把'])

    def test_spare_copies_are_usable_now(self):
        roster = lambda level: held('roster', [person('甲甲甲', level=level, kind='近战武器')])
        copies = lambda n: held('weapon_recipes', [recipe('甲甲甲', owned=n)])
        goal = self.one(roster(1), copies(3))
        self.assertEqual((goal['kind_of'], goal['short'], goal['usable'], goal['to_get']), ('近战武器', 4, 2, 2))
        goal = self.one(roster(4), copies(3))
        self.assertEqual((goal['usable'], goal['to_get'], goal['ways']), (1, 0, []))
        goal = self.one(roster(1), copies(None))
        self.assertEqual((goal['usable'], goal['to_get']), (None, None))
        goal = self.one(roster(None), copies(2))
        self.assertEqual((goal['have'], goal['usable'], goal['to_get']), (None, 1, None))
        self.assertEqual(G.goals(roster(5) | copies(9)), [])

    def test_copies_counted_before_the_level_went_up_may_be_gone(self):
        copies = lambda n: held('weapon_recipes', [recipe('甲甲甲', owned=n)], NOW - 9)
        roster = held('roster', [person('甲甲甲', level=3, kind='近战武器')])
        goal = self.one(roster, copies(3))
        self.assertEqual((goal['short'], goal['usable'], goal['to_get']), (2, None, None))
        self.assertTrue(goal['ways'])
        self.assertEqual(G.summary(roster | copies(3))['weapon']['unread'], 1)
        # 只有正在用的那把，用不掉
        self.assertEqual(self.one(roster, copies(1))['usable'], 0)
        # 数副本以前商店里已经是这个等级，副本没有用过
        shop = lambda level: held('weapons', {'甲甲甲': offer(level)}, NOW - 20)
        self.assertEqual(self.one(roster, copies(3), shop(3))['usable'], 2)
        self.assertIsNone(self.one(roster, copies(3), shop(1))['usable'])

    def test_a_roster_with_only_one_kind_read(self):
        roster = held('roster', [person('近近近', level=1, kind='近战武器')], totals={'近战武器': [1, 1]}, read={'近战武器': NOW})
        recipes = held('weapon_recipes', [recipe('近近近', owned=1), recipe('远远远'), recipe('远远二', 0)])
        data = roster | recipes | held('weapons', {'店店店': offer(2), '远远远': offer(None, 0, False)})
        self.assertEqual(
            {g['name']: g['kind_of'] for g in G.goals(data)}, {'近近近': '近战武器', '远远远': None, '远远二': None, '店店店': None}
        )
        got = G.summary(data)['weapon']
        self.assertEqual([got[k] for k in ('owned', 'total', 'missing', 'complete')], [2, None, 2, False])
        self.assertEqual((list(got['tabs']), got['tabs']['近战武器']['total']), (['近战武器'], 1))
        # 两种都读过以后，清单里多出来的不再算
        data['roster'] = data['roster'] | {'totals': {'近战武器': [1, 1], '远程武器': [0, 0]}}
        self.assertEqual(names(G.goals(data)), ['近近近'])
        self.assertTrue(G.summary(data)['weapon']['complete'])

    def test_the_first_copy_counts_too(self):
        goal = self.one(held('roster', [person('甲甲甲', False, kind='近战武器')]), held('weapon_recipes', [recipe('甲甲甲')], NOW - 9))
        self.assertEqual((goal['short'], goal['usable'], goal['to_get']), (5, 0, 6))

    def test_a_weapon_crafted_after_the_roster_was_read(self):
        roster, crafted = [person('甲甲甲', False, kind='近战武器')], [recipe('甲甲甲', owned=1)]
        goal = self.one(held('roster', roster), held('weapon_recipes', crafted, NOW + 9))
        self.assertEqual((goal['owned'], goal['have'], goal['to_get']), (True, 0, 5))
        self.assertFalse(self.one(held('roster', roster), held('weapon_recipes', crafted, NOW - 9))['owned'])

    def test_letters_come_first_only_while_they_have_something_to_give(self):
        shop = held('weapons', {'甲甲甲': offer(None, 2, False)})
        goal = self.one(shop, held('weapon_recipes', [recipe('甲甲甲', 0)]))
        self.assertEqual([w['do'] for w in goal['ways']], ['letters', 'craft'])
        self.assertEqual((goal['ways'][0]['held'], goal['ways'][0]['needs']), (2, 1))
        goal = self.one(shop, held('weapon_recipes', [recipe('甲甲甲', costs=((0, 2, '爆弹'), (1, 1)))]))
        self.assertEqual([w['do'] for w in goal['ways']], ['craft', 'letters'])

    def test_a_missing_material_that_can_be_crafted_says_so(self):
        weapon = held('weapon_recipes', [recipe('甲甲甲', costs=((0, 2, '爆弹'), (1, 1)))])
        craft = lambda *materials: self.one(weapon, held('material_recipes', list(materials)))['ways'][0]
        self.assertEqual(craft()['lacking'], [{'name': '爆弹', 'count': 2, 'from': ['铸造'], 'craft': None}])
        way = craft(recipe('爆弹', 'unlimited', costs=((8, 4, '莲草'),)))
        self.assertEqual(
            (way['ready'], way['count'], way['lacking'][0]['craft']), (False, 0, {'do': 'craft', 'ready': True, 'count': 2, 'lacking': []})
        )
        self.assertIsNone(self.one(held('weapon_recipes', [recipe('甲甲甲', costs=((0, 2, '高级部件枪身'), (1, 1)))]),
                                   held('material_recipes', [recipe('中级部件枪身', 'unlimited')]))['ways'][0]['lacking'][0]['craft'])  # fmt: skip
        # 够做一个，但是要两个
        inner = craft(recipe('爆弹', 'unlimited', costs=((5, 4, '莲草'),)))['lacking'][0]['craft']
        self.assertEqual((inner['ready'], inner['count'], inner['lacking'][0]['name'], inner['lacking'][0]['count']), (False, 1, '莲草', 3))
        self.assertTrue(craft(recipe('爆弹', 'unlimited', costs=((5, 4, '莲草'),), batch=10))['lacking'][0]['craft']['ready'])

    def test_unread_numbers_leave_the_craft_open(self):
        way = lambda r: G.craft_way(r)
        self.assertEqual(
            way(recipe('甲', costs=((None, 2), (1, 1)), ready=False)), {'do': 'craft', 'ready': False, 'count': 0, 'lacking': None}
        )
        self.assertEqual(way(recipe('甲', None, ready=True)), {'do': 'craft', 'ready': True, 'count': None, 'lacking': None})
        # 按钮和数字对不上
        self.assertEqual(way(recipe('甲', ready=False)), {'do': 'craft', 'ready': None, 'count': None, 'lacking': []})
        self.assertIsNone(way(recipe('甲', 0) | {'ready': None})['ready'])

    def test_a_weapon_without_parts_of_its_own_has_no_letters(self):
        goal = self.one(held('weapon_recipes', [recipe('甲甲甲', costs=((0, 50, '原型'),))]))
        self.assertEqual([w['do'] for w in goal['ways']], ['craft'])

    def test_names_read_a_little_differently(self):
        goal = self.one(held('weapon_recipes', [recipe('红叶一滴', 0, 1)]), held('weapons', {'红叶滴': offer(1, 4)}))
        self.assertEqual((goal['name'], goal['have'], goal['ways'][0]['held']), ('红叶一滴', 1, 4))
        pair = held('weapon_recipes', [recipe('告谕圣音D', owned=1), recipe('告谕圣言')]) | held(
            'weapons', {'告谕圣音': offer(2), '告谕圣言': offer(None, 1, False)}
        )
        self.assertEqual([(g['name'], g['have']) for g in G.goals(pair)], [('告谕圣言', 0), ('告谕圣音D', 2)])

    def test_the_offer_of_another_weapon_is_not_borrowed(self):
        recipes = held('weapon_recipes', [recipe('告谕圣音D', owned=1), recipe('告谕圣言')])
        shop = held('weapons', {'告谕圣言': offer(None, 1, False)})
        found = {g['name']: g for g in G.goals(recipes | shop)}
        self.assertEqual((found['告谕圣言']['have'], found['告谕圣言']['ways'][-1]['held']), (0, 1))
        self.assertEqual((found['告谕圣音D']['owned'], found['告谕圣音D']['have']), (True, None))
        self.assertEqual([w['do'] for w in found['告谕圣音D']['ways']], ['craft'])
        # 只读了一种时，补上的也不能和另一把混在一起
        roster = held('roster', [person('告谕圣音', level=1, kind='近战武器')])
        self.assertEqual(sorted(names(G.goals(roster | recipes))), ['告谕圣言', '告谕圣音'])


class WedgeTest(unittest.TestCase):
    def test_only_gold_ones_are_wanted_more_than_once(self):
        data = held(
            'wedges', [wedge('重压', held=3), wedge('重压', '紫', 3), wedge('重压', '蓝'), wedge('坚毅', held=12), wedge('坚毅', None, 1)]
        )
        self.assertEqual([(g['name'], g['color'], g['want']) for g in G.goals(data)], [('重压', '蓝', 1)])
        self.assertEqual([(g['color'], g['have'], g['want'], g['short']) for g in G.goals(data, 10)], [('蓝', 0, 1, 1), ('金', 3, 10, 7)])

    def test_same_names_stay_apart(self):
        found = G.goals(held('wedges', [wedge('重压', kind='角色，雷属性'), wedge('重压', kind='角色，火属性'), wedge('重压', '紫')]))
        self.assertEqual(len({tuple(g[k] for k in G.WEDGE_ID) for g in found}), 3)

    def test_an_unread_count_is_not_zero(self):
        goals = G.goals(held('wedges', [wedge('甲', held=None, seen=True, sources=['夜航手册 Lv.70']), wedge('乙')]))
        self.assertEqual([(g['name'], g['owned'], g['have'], g['short']) for g in goals], [('乙', False, 0, 1), ('甲', None, None, None)])
        self.assertEqual(G.farm(held('wedges', [wedge('甲', held=None, seen=True, sources=['夜航手册 Lv.70'])])), [])

    def test_ways_in_the_order_they_are_worth(self):
        sources = ['重铸回收器概率获取', '命运纺锤', '侵蚀 魁蕊秽兽 Lv.75', '夜航手册 LV.70', '浴血 精锐士官 Lv.70', '夜航手册 Lv.55']
        ways = lambda **k: G.goals(held('wedges', [wedge('甲', sources=sources, **k)]))[0]['ways']
        self.assertEqual(
            [w['do'] for w in ways(craft=0, letters=0)], ['nightbook', 'nightbook', 'nightbook', 'letters', 'shop', 'craft', 'other']
        )
        self.assertEqual([w['do'] for w in ways(craft=2, letters=1)][:3], ['craft', 'letters', 'nightbook'])
        self.assertEqual([(w['level'], w['enemy']) for w in ways()[:2]], [('Lv.55', None), ('Lv.70', '浴血精锐士官')])
        self.assertEqual([w for w in ways(craft=0) if w['do'] == 'craft'], [{'do': 'craft', 'ready': False, 'count': 0, 'lacking': None}])

    def test_a_way_whose_number_was_not_read(self):
        data = held('wedges', [wedge('甲', sources=['铸造', '密函', '重铸回收器概率获取', '夜航手册 Lv.70'])])
        ways = {w['do']: w for w in G.goals(data)[0]['ways']}
        self.assertEqual(list(ways), ['nightbook', 'letters', 'craft', 'other'])
        self.assertEqual(ways['craft'], {'do': 'craft', 'ready': None, 'count': None, 'lacking': None})
        self.assertEqual(ways['letters'], {'do': 'letters', 'name': '甲', 'held': None, 'sold': None, 'needs': None})
        self.assertIsNone(G.farm(data)[0]['wedges'][0]['craft'])
        self.assertEqual(G.farm(held('wedges', [wedge('甲', sources=['夜航手册 Lv.70'])]))[0]['wedges'][0]['craft'], 0)


class FarmTest(unittest.TestCase):
    def test_levels_with_more_unfinished_wedges_first(self):
        data = held('wedges', [
            wedge('甲', sources=['夜航手册Lv.70', '浴血 精锐士官 LV.70']),
            wedge('乙', '紫', sources=['夜航手册 LV.70', '夜航手册 Lv.55'], craft=1),
            wedge('丙', held=1, sources=['夜航手册 Lv.55']),
            wedge('丁', '紫', held=1, sources=['夜航手册 Lv.55']),
            wedge('戊', sources=['侵蚀 魁蕊秽兽 Lv.75', '夜航手册 Lv.99']),
            wedge('己', sources=['夜航手册 Lv.40']),
        ])  # fmt: skip
        found = G.farm(data)
        self.assertEqual([(r['level'], r['count'], names(r['wedges'])) for r in found],
                         [('Lv.70', 2, ['甲', '乙']), ('Lv.40', 1, ['己']), ('Lv.75', 1, ['戊']), ('Lv.55', 1, ['乙'])])  # fmt: skip
        self.assertEqual((found[0]['wedges'][0]['enemies'], found[0]['wedges'][1]['craft']), (['浴血精锐士官'], 1))
        self.assertEqual([(r['level'], r['count']) for r in G.farm(data, 10)], [('Lv.55', 2), ('Lv.70', 2), ('Lv.40', 1), ('Lv.75', 1)])


class SummaryTest(unittest.TestCase):
    def test_the_game_totals_are_used(self):
        roster = [person('甲甲'), person('乙乙', False), person('丙丙丙', kind='近战武器'), person('丁丁丁', False, kind='远程武器')]
        totals = {'角色': [26, 31], '近战武器': [19, 32], '远程武器': [20, 38]}
        wedges = [wedge('甲', held=4), wedge('乙', held=0, seen=True), wedge('丙', held=None, seen=True), wedge('丁', tab='近战武器')]
        data = held('roster', roster, totals=totals) | held('wedges', wedges, totals=WEDGE_TOTALS)
        got = G.summary(data | held('weapon_recipes', [recipe('丙丙丙', owned=3), recipe('丁丁丁')]))
        self.assertEqual(got['character'] | {'tabs': 0},
                         {'owned': 26, 'total': 31, 'missing': 5, 'duplicates': 0, 'unread': 0, 'complete': True, 'tabs': 0})  # fmt: skip
        self.assertEqual([got['weapon'][k] for k in ('owned', 'total', 'missing', 'duplicates', 'unread')], [39, 70, 31, 2, 0])
        self.assertEqual(got['weapon']['tabs']['近战武器']['duplicates'], 2)
        self.assertEqual([got['wedge']['tabs']['角色'][k] for k in ('owned', 'missing', 'duplicates', 'unread')], [250, 97, 3, 1])
        self.assertEqual((got['wedge']['owned'], got['wedge']['total']), (328, 443))
        self.assertTrue(got['wedge']['complete'])

    def test_without_totals_the_items_are_counted(self):
        tab = G.summary(held('wedges', [wedge('甲', held=2), wedge('乙')], totals={'角色': None}))['wedge']['tabs']['角色']
        self.assertEqual((tab['owned'], tab['total'], tab['missing'], tab['duplicates']), (1, 2, 1, 1))
        items = [wedge('甲', held=None) | {'seen': None}, wedge('乙')]
        tab = G.summary(held('wedges', items))['wedge']['tabs']['角色']
        self.assertEqual((tab['owned'], tab['total'], tab['missing'], tab['unread']), (None, 2, None, 1))

    def test_wedge_tabs_that_were_not_read_yet(self):
        got = G.summary(held('wedges', [wedge('甲', held=1)], totals={'角色': [1, 1]}))['wedge']
        self.assertEqual([got[k] for k in ('owned', 'total', 'missing', 'complete')], [1, None, 0, False])
        self.assertEqual(got['tabs']['角色']['total'], 1)

    def test_a_weapon_that_cannot_be_crafted_is_not_unread(self):
        roster = held('roster', [person('甲甲甲', level=3, kind='近战武器')])
        got = G.summary(roster | held('weapon_recipes', [recipe('乙乙丙')]))['weapon']['tabs']['近战武器']
        self.assertEqual((got['duplicates'], got['unread']), (None, 0))
        self.assertEqual(G.summary(roster)['weapon']['unread'], 1)

    def test_a_partial_list_does_not_know_the_total(self):
        got = G.summary(held('characters', {'甲甲': offer(3), '乙乙': offer(None, 0, False)}))['character']
        self.assertEqual((got['owned'], got['total'], got['missing'], got['complete']), (1, None, 1, False))
        self.assertIsNone(G.summary(held('weapons', {'甲甲甲': offer(3)}))['weapon']['duplicates'])


class StageTest(unittest.TestCase):
    def test_the_stage_that_drops_the_most(self):
        data = held(
            'wedges',
            [
                wedge('甲之一', sources=['夜航手册 Lv.70']),
                wedge('甲之二', sources=['浴血精锐士官 Lv.70']),
                wedge('甲之三', sources=['残火帝皇之仁 Lv.70', '浴血 精锐士官 LV.70']),
                wedge('甲之四', sources=['夜航手册 Lv.50']),
                wedge('甲之五', craft=2, sources=['浴血精锐士官 Lv.70']),
                wedge('甲之六', held=3, sources=['夜航手册 Lv.50']),
            ],
        )
        told = lambda found: [(s['level'], s['enemy'], names(s['wedges'])) for s in found]
        self.assertEqual(
            told(G.stages(data)),
            [
                ('Lv.70', '浴血精锐士官', ['甲之一', '甲之二', '甲之三']),
                ('Lv.70', '残火帝皇之仁', ['甲之一', '甲之三']),
                ('Lv.50', None, ['甲之四']),
            ],
        )
        self.assertEqual(
            told(G.stages(data, names=['甲之四', '甲之二'])), [('Lv.50', None, ['甲之四']), ('Lv.70', '浴血精锐士官', ['甲之二'])]
        )
        self.assertEqual(G.stages(data, names=['甲之五']), [])
        self.assertEqual(G.stages({}), [])

    def test_why_a_named_one_is_not_farmed(self):
        data = held(
            'wedges',
            [
                wedge('甲之一', sources=['夜航手册 Lv.70']),
                wedge('甲之二', craft=2, sources=['夜航手册 Lv.70']),
                wedge('甲之三', craft=0, letters=0, sources=['命运纺锤']),
                wedge('甲之四', held=1),
                wedge('甲之五', held=None),
                wedge('甲之六'),
            ],
        )
        told = lambda copies, *names: list(A.unfarmed(data, copies, names))
        self.assertEqual(told(1), [])
        self.assertEqual(told(1, '甲之一'), [])
        for name, why in (
            ('甲之二', '可通过铸造补足'),
            ('甲之三', '密函、命运纺锤、铸造'),
            ('甲之四', '已达到目标数量'),
            ('甲之五', '读取失败'),
            ('甲之六', '夜航手册关卡不掉落'),
        ):
            self.assertIn(name, told(1, name)[0])
            self.assertIn(why, told(1, name)[0])
        self.assertRegex(told(10, '甲之四')[0], '夜航手册关卡不掉落')
        # 铸造两个还是不够十个
        self.assertEqual(told(10, '甲之二'), [])
        self.assertEqual([w['name'] for s in G.stages(data, 10, ['甲之二']) for w in s['wedges']], ['甲之二'])

    def test_only_one_color_of_a_name_drops(self):
        gold = [wedge('甲之一', kind=kind, letters=0) for kind in ('火属性', '雷属性')]
        data = held('wedges', [*gold, wedge('甲之一', color='紫', sources=['夜航手册 Lv.65'])])
        self.assertEqual(list(A.unfarmed(data, 1, ['甲之一'])), ['夜航手册关卡不掉落「甲之一」（金），获取途径：密函'])

    def test_a_stage_misread_once_is_the_same_stage(self):
        rows = ['守护突击列兵 Lv.70', '守护突击列岳|v.70', '守护 突击列兵 Lv.70', '守护突击列兵Lv.75']
        found = G.stages(held('wedges', [wedge(f'甲{n}', sources=[text]) for n, text in enumerate(rows)]))
        self.assertEqual(
            [(s['level'], s['enemy'], len(s['wedges'])) for s in found], [('Lv.70', '守护突击列兵', 3), ('Lv.75', '守护突击列兵', 1)]
        )

    def test_a_craft_count_that_was_not_read_does_not_hide_the_stage(self):
        self.assertEqual(len(G.stages(held('wedges', [wedge('甲', sources=['铸造', '夜航手册 Lv.70'])]))), 1)


class AdviceTest(unittest.TestCase):
    def test_what_is_said(self):
        parts = held('roster', [person('甲甲甲', False, 0, '近战武器'), person('乙乙乙', False, 0, '近战武器'), person('丙丙', level=2)])
        parts |= held('weapon_recipes', [recipe('甲甲甲'), recipe('乙乙乙', costs=[(1, 3, '铁')])])
        parts |= held('characters', {'丙丙': offer(2, letters=4)}, NOW - 2 * A.DAY)
        parts |= held('wedges', [wedge('甲之一', craft=1), wedge('甲之二', sources=['浴血精锐士官 Lv.70', '侵蚀红衫铁卫 Lv.75'])])
        said = dict(A.advice(parts, now=NOW))
        self.assertEqual(said['可以铸造'], ['未拥有的武器：甲甲甲', '未持有的魔之楔：甲之一'])
        self.assertEqual(said['夜航手册'][0], 'Lv.70 「浴血精锐士官」，可能掉落 1 种所缺魔之楔：甲之二（金）')
        self.assertEqual(said['缺少材料'], ['乙乙乙：缺少铁 2 个'])
        self.assertEqual(said['需要密函'][0], '角色，已持有密函：丙丙')
        self.assertIn('更新魔之楔清单：未读取近战武器、远程武器、近战同律武器、远程同律武器', said['清单需要更新'])
        self.assertIn('超过 24 小时未更新：更新密函清单', said['清单需要更新'])

    def test_a_level_that_was_not_read_is_not_called_unfinished(self):
        said = dict(A.advice(held('weapon_recipes', [recipe('甲甲甲', owned=2)]), now=NOW))
        self.assertNotIn('可以铸造', said)
        self.assertEqual(said['等级未读出'], ['武器：甲甲甲'])

    def test_no_letters_for_a_weapon_that_only_lacks_shared_materials(self):
        data = held('roster', [person('甲甲甲', False, 0, '近战武器')]) | held(
            'weapon_recipes', [recipe('甲甲甲', costs=[(0, 2, '爆弹'), (1, 1)])]
        )
        said = dict(A.advice(data | held('weapons', {'甲甲甲': offer(0, 0, False)}), now=NOW))
        self.assertEqual(said['缺少材料'], ['甲甲甲：缺少爆弹 2 个'])
        self.assertNotIn('需要密函', said)

    def test_letters_for_wedges_and_what_weapons_share(self):
        data = held('wedges', [wedge('甲', craft=0, letters=0), wedge('乙', craft=0, letters=2), wedge('丙', craft=1, letters=0)])
        data |= held('roster', [person(n, False, 0, '近战武器') for n in ('甲甲甲', '乙乙乙')])
        data |= held('weapon_recipes', [recipe(n, costs=((3, 2, '爆弹'), (1, 1))) for n in ('甲甲甲', '乙乙乙')])
        said = dict(A.advice(data, now=NOW))
        self.assertEqual(said['需要密函'], ['魔之楔，已持有密函：乙', '魔之楔，未持有密函：甲'])
        self.assertEqual(said['可以铸造'][-1], '未拥有的武器共用材料，现有数量最多可铸造其中 1 把（爆弹持有 3 个，每把需要 2 个）')
        # 铸造清单里还没有、角色和武器清单里已经有了的
        data |= held('roster', [person('甲甲甲', True, 0, '近战武器'), person('乙乙乙', False, 0, '近战武器')])
        self.assertNotIn('共用材料', ''.join(dict(A.advice(data, now=NOW))['可以铸造']))

    def test_nothing_read_yet(self):
        self.assertEqual(
            A.advice({}, now=NOW),
            [('清单需要更新', ['尚未运行：更新角色和武器清单、更新魔之楔清单、更新铸造清单、更新密函清单'])],
        )

    def test_long_lists_are_cut(self):
        self.assertTrue(A.names([{'name': f'名{n}'} for n in range(30)]).endswith(' 等 30 种'))


class DataTest(unittest.TestCase):
    def test_missing_and_empty_sections(self):
        empty = {name: {} for name in G.SECTIONS}
        bare = {name: {'read_at': NOW, 'items': {} if name in ('characters', 'weapons') else []} for name in G.SECTIONS}
        for data in ({}, empty, bare, {name: None for name in G.SECTIONS}):
            self.assertEqual((G.goals(data, 10), G.farm(data)), ([], []))
            self.assertEqual(G.summary(data), {'character': None, 'weapon': None, 'wedge': None})

    def test_old_and_missing_sections_are_stale(self):
        data = held('wedges', [], NOW - 7200) | held('roster', [], NOW - 60) | held('bag', [], None)
        sections = ('wedges', 'roster', 'bag', 'weapons')
        self.assertEqual(G.stale(data, 3600, NOW, sections), {'wedges': 7200, 'bag': None, 'weapons': None})

    def test_results_are_ready_for_json_and_the_data_is_left_alone(self):
        data = held('roster', [person(None, None, None), person('甲甲甲', kind='近战武器')]) | held(
            'weapon_recipes', [recipe('甲甲甲', 0, 1)]
        )
        data |= held('characters', {'乙乙': offer()}) | held('wedges', [wedge(None, None, None, craft=1, sources=['夜航手册 Lv.70'])])
        before = json.dumps(data)
        for result in (G.goals(data, 10), G.farm(data, 10), G.summary(data), G.stale(data, 1)):
            self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual(json.dumps(data), before)


if __name__ == '__main__':
    unittest.main()
