import html
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.inventory.report import newest, page  # noqa: E402

NOW = 1_800_000_000
UNREAD = '未读出'


def wedge(name='赤羽之楔', held=1, **facts):
    base = {'tab': '角色', 'name': name, 'color': '金', 'kind': '角色', 'stat': '生命+10%', 'cap': 5, 'held': held, 'seen': True}
    return {**base, 'craft': None, 'letters': None, 'from': [], **facts}


def section(items, age=60, **more):
    return {'read_at': NOW - age, 'items': items, **more}


def recipe(name, owned=0, plans=1, costs=(), ready=True):
    return {'name': name, 'batch': 1, 'plans': plans, 'owned': owned, 'costs': list(costs), 'coins': 1, 'ready': ready}


def shown(fragment):
    return html.unescape(re.sub(r'<[^>]+>', '', fragment)).strip()


def rows(text, key):
    """一个分类里的每一行：(筛选用的状态, [格子里的文字])。"""
    panel = text.split(f'id="list-{key}"')[1].split('</section>')[0]
    found = re.findall(r'<tr data-s="([^"]*)"[^>]*>(.*?)</tr>', panel, re.S)
    return [(set(states.split()), [shown(c) for c in re.findall(r'<td[^>]*>(.*?)</td>', body, re.S)]) for states, body in found]


def notes(text):
    return [shown(s) for s in re.findall(r'<span class="stamp">(.*?</strong>)</span>', text) if ' hidden>' not in s]


class WedgeTest(unittest.TestCase):
    def read(self, *items):
        return rows(page({'version': 1, 'wedges': section(list(items))}, NOW), 'wedges')

    def test_copies_and_filters(self):
        found = self.read(wedge(held=40, craft=17), wedge(held=1), wedge(held=0, craft=0), wedge(held=0, seen=False))
        self.assertEqual([s for s, _ in found], [{'owned', 'dup', 'craft'}, {'owned'}, {'lack'}, {'lack', 'unseen'}])
        self.assertEqual([c[4] for _, c in found], ['40 重复 39', '1', '0 曾收集', '0'])
        self.assertEqual([c[6] for _, c in found], ['17', '无', '0', '无'])

    def test_ranks_of_gold_ones(self):
        found = self.read(wedge(rank=2), wedge(rank=5), wedge(rank=None), wedge(held=0), wedge(color='紫'))
        self.assertEqual([c[5] for _, c in found], ['2 / 5 满级还缺 7 个', '5 / 5', f'{UNREAD} / 5', '无', '无'])
        self.assertEqual(['growing' in s for s, _ in found], [True, False, False, False, False])

    def test_an_unread_count_is_neither_owned_nor_missing(self):
        ((states, cells),) = self.read(wedge(held=None, color=None, stat=None))
        self.assertEqual(states, {'unread'})
        self.assertEqual((cells[1], cells[3], cells[4]), (UNREAD, UNREAD, UNREAD))

    def test_sources(self):
        found = self.read(wedge(craft=0, letters=2, **{'from': ['夜航手册 Lv.55']}), wedge(), wedge(**{'from': None}))
        self.assertEqual([c[7] for _, c in found], ['铸造、夜航手册 Lv.55、委托密函（持有 2）', '无', UNREAD])

    def test_a_source_whose_number_was_not_read(self):
        ((states, cells),) = self.read(wedge(**{'from': ['铸造', '密函', '命运纺锤']}))
        self.assertIn('unread', states)
        self.assertEqual(cells[6:], [UNREAD, f'铸造、命运纺锤、委托密函（持有 {UNREAD}）'])

    def test_the_overview_and_the_filter_agree_on_what_was_never_collected(self):
        items = [wedge(held=0), wedge(held=0, seen=False), wedge()]
        text = page({'wedges': section(items, totals={'角色': [2, 3]})}, NOW)
        self.assertIn('未收集 1', shown(text.split('class="overview"')[1].split('</section>')[0]))
        self.assertEqual(sum('unseen' in s for s, _ in rows(text, 'wedges')), 1)
        self.assertIn('value="unseen"', text)

    def test_the_same_name_keeps_its_own_row(self):
        self.assertEqual([c[1] for _, c in self.read(wedge(color='金'), wedge(color='紫'))], ['金', '紫'])


class RosterTest(unittest.TestCase):
    roster = section(
        [
            {'kind': '角色', 'name': '甲乙', 'owned': True, 'level': None},
            {'kind': '角色', 'name': '丙丁', 'owned': False, 'level': 0},
            {'kind': '近战武器', 'name': '长夜之刃', 'owned': True, 'level': 2},
            {'kind': '远程武器', 'name': '落日之弓', 'owned': True, 'level': 5},
        ],
        totals={'角色': [1, 2], '近战武器': [None, 3], '远程武器': [1, 1]},
    )

    def test_characters(self):
        shop = section({'丙丁': {'finished': False, 'owned': False, 'level': None, 'letters': 3}}, age=120)
        found = rows(page({'roster': self.roster, 'characters': shop}, NOW), 'people')
        self.assertEqual(found[0], ({'owned', 'unread'}, ['甲乙', '已拥有', f'{UNREAD} / 6', '未列出']))
        self.assertEqual(found[1], ({'lack'}, ['丙丁', '未拥有', '无', '3']))

    def test_a_character_whose_name_was_not_read_is_marked(self):
        roster = section([{'kind': '角色', 'name': None, 'owned': True, 'level': 3}])
        self.assertEqual(rows(page({'roster': roster}, NOW), 'people')[0][0], {'owned', 'unread', 'growing'})

    def test_weapon_copies_come_from_the_recipes(self):
        text = page({'roster': self.roster, 'weapon_recipes': section([recipe('长夜之刀', owned=3)])}, NOW)
        found = rows(text, 'weapons')
        self.assertEqual(found[0], ({'owned', 'dup', 'growing'}, ['长夜之刃', '近战武器', '已拥有', '3 重复 2', '2 / 5', UNREAD]))
        self.assertEqual((found[1][0], found[1][1][3]), ({'owned'}, '无配方'))

    def test_each_kind_has_its_own_reading_time(self):
        blade = {'kind': '近战武器', 'name': '长夜之刃', 'owned': True, 'level': 0}
        roster = section([blade], age=300, read={'近战武器': NOW - 10, '远程武器': NOW - 300})
        shop = section({'长夜之刃': {'finished': False, 'owned': False, 'level': None, 'letters': 0}}, age=100)
        self.assertEqual(rows(page({'roster': roster, 'weapons': shop}, NOW), 'weapons')[0][1][2], '已拥有')

    def test_copies_counted_before_the_weapon_was_raised_may_be_gone(self):
        text = page({'roster': self.roster, 'weapon_recipes': section([recipe('长夜之刃', owned=3)], age=600)}, NOW)
        states, cells = rows(text, 'weapons')[0]
        self.assertEqual((states, cells[3]), ({'owned', 'growing', 'unread'}, UNREAD))

    def test_an_old_zero_does_not_contradict_an_owned_weapon(self):
        old = section([recipe('长夜之刃', owned=0)], age=9999)
        self.assertEqual(rows(page({'roster': self.roster, 'weapon_recipes': old}, NOW), 'weapons')[0][1][2:4], ['已拥有', UNREAD])

    def test_a_newer_purchase_wins_over_an_old_roster(self):
        shop = section({'丙丁': {'finished': True, 'owned': True, 'level': None, 'letters': None}}, age=1)
        found = rows(page({'roster': self.roster, 'characters': shop}, NOW), 'people')
        self.assertEqual(found[1], ({'owned'}, ['丙丁', '已拥有', '6 / 6', '已满级']))

    def test_without_a_roster_the_shop_and_the_recipes_are_listed_once(self):
        shop = section({'长夜之刃': {'finished': False, 'owned': True, 'level': 0, 'letters': None}})
        found = rows(page({'weapons': shop, 'weapon_recipes': section([recipe('长夜之刀', 1), recipe('新枪')])}, NOW), 'weapons')
        self.assertEqual([(c[0], c[3], c[5]) for _, c in found], [('长夜之刃', '1', UNREAD), ('新枪', '0', '未列出')])

    def copies(self, names, recipes):
        roster = section([{'kind': '近战武器', 'name': n, 'owned': True, 'level': 1} for n in names])
        found = rows(page({'roster': roster, 'weapon_recipes': section([recipe(n, c) for n, c in recipes])}, NOW), 'weapons')
        return [(c[3], 'unread' in s) for s, c in found]

    def test_a_stray_letter_does_not_hide_which_of_two_similar_weapons_it_is(self):
        self.assertEqual(
            self.copies(['长夜之刃', '长夜之刀·'], [('长夜之刃D', 3), ('长夜之刀', 2)]), [('3 重复 2', False), ('2 重复 1', False)]
        )

    def test_one_recipe_is_not_given_to_two_weapons(self):
        self.assertEqual(self.copies(['长夜之刃', '长夜之刀'], [('长夜之力', 4)]), [(UNREAD, True)] * 2)

    def test_numerals_tell_weapons_apart(self):
        self.assertEqual(self.copies(['长夜Ⅰ', '长夜Ⅱ'], [('长夜II', 2), ('长夜I', 1)]), [('1', False), ('2 重复 1', False)])

    def test_a_name_that_was_not_read_is_not_a_weapon_without_a_recipe(self):
        self.assertEqual(self.copies([None], [('长夜之刃', 4)]), [(UNREAD, True)])

    def test_without_a_roster_a_similar_weapon_is_still_listed(self):
        shop = section({'长夜之刃': {'finished': False, 'owned': True, 'level': 0, 'letters': 0}})
        recipes = section([recipe('长夜之刃D', 3), recipe('长夜之刀', 2)])
        for extra in ({}, {'roster': section([{'kind': '角色', 'name': '甲乙', 'owned': True, 'level': 1}])}):
            found = rows(page({'weapons': shop, 'weapon_recipes': recipes, **extra}, NOW), 'weapons')
            self.assertEqual([(c[0], c[3]) for _, c in found], [('长夜之刃', '3 重复 2'), ('长夜之刀', '2 重复 1')])

    def test_the_shop_can_use_a_shorter_name(self):
        roster = section([{'kind': '角色', 'name': '甲乙与丙丁', 'owned': True, 'level': 3}])
        shop = section({'甲乙': {'finished': False, 'owned': True, 'level': 4, 'letters': 7}}, age=1)
        self.assertEqual(rows(page({'roster': roster, 'characters': shop}, NOW), 'people')[0][1][2:], ['4 / 6', '7'])

    def test_overview(self):
        text = shown(page({'roster': self.roster}, NOW).split('class="overview"')[1].split('</section>')[0])
        self.assertIn('角色1 / 2未拥有 1，未读出 1', text)
        self.assertIn(f'近战武器{UNREAD} / 3', text)

    def test_overview_of_recipes_and_clues(self):
        weapons = [recipe('甲'), recipe('乙', ready=False), recipe('丙', ready=None)]
        data = {'weapon_recipes': section(weapons), 'clues': {'read_at': NOW, 'at_least': 340}}
        text = shown(page(data, NOW).split('class="overview"')[1].split('</section>')[0])
        self.assertIn('武器铸造1 / 3可铸造', text)
        self.assertIn('密函线索至少 340', text)
        self.assertNotIn('材料铸造0', text)


class ForgeTest(unittest.TestCase):
    ore = {'have': 2, 'need': 10, 'name': '银石', 'from': ['旧矿采集']}

    def test_what_a_recipe_lacks(self):
        part, gone = {'have': 0, 'need': 1}, {'have': None, 'need': 2}
        weapons = [recipe('甲', plans=0, costs=[self.ore, part], ready=False), recipe('乙', costs=[gone], ready=None), recipe('丙')]
        materials = [recipe('丁', plans='unlimited', costs=[part], ready=False)]
        found = rows(page({'weapon_recipes': section(weapons), 'material_recipes': section(materials)}, NOW), 'recipes')
        self.assertEqual([c[5] for _, c in found], ['设计稿 1；银石 8（旧矿采集）；专用部件 1', UNREAD, '无', '未识别的材料 1'])
        self.assertEqual([c[4] for _, c in found], ['不可铸造', UNREAD, '可铸造', '不可铸造'])
        self.assertEqual([s & {'craft', 'short', 'unread'} for s, _ in found], [{'short'}, {'unread'}, {'craft'}, {'short'}])

    def materials(self, *recipes):
        return rows(page({'material_recipes': section(list(recipes))}, NOW), 'materials')

    def test_materials_tell_what_the_recipes_need(self):
        ore, jar = self.materials(recipe('银石', owned=4), recipe('罐子', costs=[self.ore], plans='unlimited', ready=False))
        self.assertEqual(ore, ({'owned', 'short'}, ['银石', '4', '单次 10，还差 6', '可铸造', '旧矿采集']))
        self.assertEqual(jar, ({'lack'}, ['罐子', '0', '未列出', '不可铸造', '未列出']))

    def test_a_material_without_a_recipe(self):
        found = self.materials(recipe('罐子', costs=[self.ore], ready=False))
        self.assertEqual(found[1], ({'owned', 'short'}, ['银石', '2', '单次 10，还差 8', '无配方', '旧矿采集']))

    def test_enough_materials_but_not_craftable(self):
        rich = {'have': 3, 'need': 1}
        ((_, cells),) = rows(page({'weapon_recipes': section([recipe('甲', costs=[rich], ready=False)])}, NOW), 'recipes')
        self.assertEqual(cells[4:], ['不可铸造', '材料足够，铜币可能不足'])

    def test_an_unread_count_is_not_zero(self):
        ((states, cells),) = self.materials(recipe('铜石', owned=None))
        self.assertEqual((states, cells[1]), ({'unread'}, UNREAD))

    def test_a_material_never_counted(self):
        weapons = section([recipe('甲', costs=[{**self.ore, 'have': None}], ready=None)])
        ((states, cells),) = rows(page({'weapon_recipes': weapons}, NOW), 'materials')
        self.assertEqual((states, cells[:3]), ({'unread'}, ['银石', UNREAD, UNREAD]))

    def test_a_recipe_in_production_is_neither_ready_nor_short(self):
        data = {'weapon_recipes': section([{**recipe('甲', ready=None), 'making': True}])}
        ((states, cells),) = rows(page(data, NOW), 'recipes')
        self.assertEqual((states, cells[4]), ({'lack'}, '正在铸造或待领取'))

    def test_the_newest_count_of_a_material_wins(self):
        for age, held in ((1, '2'), (999, '4')):
            weapons = section([recipe('甲', costs=[self.ore], ready=False)], age=age)
            materials = section([recipe('银石', owned=4)], age=100)
            ((_, cells),) = rows(page({'weapon_recipes': weapons, 'material_recipes': materials}, NOW), 'materials')
            self.assertEqual(cells[1], held)

    def test_a_stray_letter_does_not_split_a_material(self):
        jars = [
            recipe('银石', owned=4),
            recipe('罐子', costs=[self.ore], ready=False),
            recipe('瓶子', costs=[{**self.ore, 'name': '银石·'}]),
        ]
        self.assertEqual([c[0] for _, c in self.materials(*jars)], ['银石', '罐子', '瓶子'])

    def test_materials_one_character_or_numeral_apart_stay_apart(self):
        costs = [{**self.ore, 'name': name} for name in ('旧枪管', '书Ⅰ')]
        found = self.materials(recipe('旧枪身', 5), recipe('书II', 6), recipe('罐子', costs=costs))
        self.assertEqual([c[0] for _, c in found], ['旧枪身', '书II', '罐子', '旧枪管', '书Ⅰ'])


class PageTest(unittest.TestCase):
    def test_nothing_was_read(self):
        text = page({'version': 1}, NOW)
        self.assertIn('魔之楔 尚未读取', notes(text))
        self.assertEqual([rows(text, k) for k in ('people', 'weapons', 'wedges', 'materials', 'recipes')], [[]] * 5)

    def test_old_and_empty_sections(self):
        for age, late in ((24 * 3600, False), (24 * 3600 + 1, True)):
            text = page({'material_recipes': section([], age=age)}, NOW)
            self.assertEqual(any(n.startswith('材料铸造') and n.endswith('已超过一天') for n in notes(text)), late)
            self.assertFalse(any(n.startswith('材料铸造') and n.endswith('尚未读取') for n in notes(text)))

    def test_everything_from_outside_is_escaped(self):
        bad = '</script><img src=x onerror="a">\'&'
        data = {
            'roster': section([{'kind': bad, 'name': bad, 'owned': True, 'level': 3}], totals={'角色': [bad, bad]}),
            'wedges': section(
                [wedge(bad, tab=bad, color=bad, kind=bad, stat=bad, craft=bad, letters=bad, **{'from': [bad]})], totals={bad: [1, 2]}
            ),
            'material_recipes': section([recipe(bad)]),
            'weapon_recipes': section([recipe(bad, costs=[{'have': 0, 'need': 2, 'name': bad, 'from': [bad]}], ready=False)]),
        }
        text = page(data, NOW, goals=[(bad, [bad])])
        self.assertNotIn('<img', text)
        self.assertEqual(text.count('</script>'), 1)
        self.assertIn(bad, [c[0] for _, c in rows(text, 'wedges')])

    def test_the_page_asks_for_nothing_from_outside(self):
        text = page({'wedges': section([wedge()])}, NOW)
        self.assertIsNone(re.search(r'https?:|\bsrc=|<link|@import|url\(', text))

    def test_goals_come_before_the_overview_and_only_when_given(self):
        text = page({}, NOW, goals=[('可以铸造', ['长夜之刃'])])
        self.assertLess(text.index('<summary>建议</summary>'), text.index('class="overview"'))
        self.assertIn('<h3>可以铸造</h3><ul><li>长夜之刃</li></ul>', text)
        self.assertNotIn('<summary>建议', page({}, NOW))

    def test_the_app_can_tell_when_the_list_was_read(self):
        read = page({'version': 1, 'roster': {'read_at': 5, 'items': []}, 'wedges': {'read_at': 9, 'items': []}}, NOW)
        self.assertIn('data-read="9"', read)
        self.assertIn('data-read=""', page({}, NOW))

    def test_levels_are_drawn_and_an_unread_one_is_not(self):
        items = [wedge(color='金', rank=2), wedge(color='金', rank=None)]
        self.assertEqual(re.findall(r'class="dots" style="([^"]*)"', page({'wedges': section(items)}, NOW)), ['--n:2;--of:5'])

    def test_the_newest_reading_that_worked_counts(self):
        self.assertEqual(newest((5, 1), (9, None), (7, 0)), 0)
        self.assertEqual(newest((5, 1), (5, 2)), 1)
        self.assertIsNone(newest((5, None), (None, None)))


class PictureTest(unittest.TestCase):
    DATA = {
        'wedges': section(
            [wedge('契约者之炽灼·精炼', color='紫', kind=f'角色，{e}属性') for e in '火雷'] + [wedge('不死鸟之涅槃'), wedge('没有这种之楔')]
        )
    }

    def test_a_picture_is_embedded_once_and_only_when_used(self):
        text = page(self.DATA, NOW, picture=lambda name: name.encode())
        self.assertEqual(text.count('data:image/webp;base64,'), 3)
        self.assertEqual(text.count('class="pic q1 T_Mod_Mephisto01_Red"'), 1)
        self.assertEqual(text.count('class="pic q1 T_Mod_Mephisto01_Purple"'), 1)

    def test_without_a_picture_the_first_character_stands_in(self):
        text = page(self.DATA, NOW)
        self.assertNotIn('data:image/webp', text)
        self.assertIn('class="pic q0" data-t="没"', text)

    def test_a_name_cannot_break_out_of_the_page(self):
        self.assertNotIn('<b>x', page({'wedges': section([wedge('"><b>x')])}, NOW))


if __name__ == '__main__':
    unittest.main()
