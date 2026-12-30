import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.inventory.catalog import catalog, corrected, icon, letter_among, match  # noqa: E402


def wedge(name, color='金', kind='角色', tab='角色'):
    return {'tab': tab, 'name': name, 'color': color, 'kind': kind, 'held': 1}


def names(data, part):
    return [i['name'] for i in data[part]['items']]


def wedges(*items):
    return names(corrected({'version': 1, 'wedges': {'items': list(items)}}), 'wedges')


class TestCatalog(unittest.TestCase):
    def test_every_wedge_is_told_apart_by_what_a_scan_reads(self):
        keys = {(tab, name, color, element) for name, tab, color, element, _ in catalog()['wedges']}
        self.assertEqual(len(keys), len(catalog()['wedges']))

    def test_the_picture_follows_the_element(self):
        self.assertEqual(icon('wedges', '契约者之炽灼·精炼', '角色，火属性'), 'T_Mod_Mephisto01_Red')
        self.assertEqual(icon('wedges', '契约者之炽灼·精炼', '角色，雷属性'), 'T_Mod_Mephisto01_Purple')
        self.assertIsNone(icon('wedges', '没有这种之楔', '角色'))


class TestCorrected(unittest.TestCase):
    def test_a_misread_wedge_gets_its_name_back(self):
        read = [wedge('狮莺之雷鸣·燎原', kind='角色，雷属性'), wedge('狮之陷阵'), wedge('榛子大冲击')]
        self.assertEqual(wedges(*read), ['狮鹫之雷鸣·燎原', '人面狮之陷阵', '榛子之大冲击'])

    def test_a_wedge_is_not_renamed_to_one_that_was_read_too(self):
        read = [wedge('狮鹫之雷鸣·燎原', kind='角色，雷属性'), wedge('狮莺之雷鸣·极昼', kind='角色，雷属性')]
        self.assertEqual(wedges(*read), ['狮鹫之雷鸣·燎原', '狮鹫之雷鸣·极昼'])

    def test_a_name_the_catalogue_lacks_stays(self):
        self.assertEqual(wedges(wedge('全新系列之未知'), wedge(None)), ['全新系列之未知', None])

    def test_roster_letters_and_recipes_agree_on_the_name(self):
        recipe = {'name': '析请净火', 'costs': [{'have': 1, 'need': 2, 'name': '金砂D'}, {'have': 1, 'need': 1}]}
        data = corrected(
            {
                'roster': {'items': [{'kind': '远程武器', 'name': '银白救令'}, {'kind': '角色', 'name': 'Someone'}]},
                'characters': {'items': {'耶尔': {'letters': 2}, '黎琴': {'letters': 1}}},
                'weapons': {'items': {'银白救令': {'letters': 1}}},
                'weapon_recipes': {'items': [recipe]},
            }
        )
        self.assertEqual(names(data, 'roster'), ['银白敕令', 'Someone'])
        self.assertEqual(list(data['characters']['items']), ['耶尔', '黎琴'])
        self.assertEqual(data['weapons']['items'], {'银白敕令': {'letters': 1}})
        self.assertEqual(names(data, 'weapon_recipes'), ['祈请净火'])
        self.assertEqual([c.get('name') for c in data['weapon_recipes']['items'][0]['costs']], ['金砂', None])
        self.assertEqual(recipe['name'], '析请净火')

    def test_a_dropped_stroke_is_put_back(self):
        self.assertEqual(match(['嗅盐', '凝神嗅盐'], ['嗅盐·一', '嗅盐·二', '凝神嗅盐·一', '凝神嗅盐·二'])['嗅盐'], '嗅盐·一')

    def test_a_new_item_is_not_taken_for_one_that_looks_like_it(self):
        books = ['委托手册·一', '委托手册·二', '委托手册·三', '委托手册·四']
        for new in ('委托手册·五', '委托手册·'):
            self.assertEqual(match([new, *books[1:]], books), {b: b for b in books[1:]})
        self.assertEqual(match(['流光箭袋', '流光箭匣'], ['流光箭匣', '流光箭矢']), {'流光箭匣': '流光箭匣'})
        self.assertEqual(match(['黎瑟'], ['黎瑟·浴火']), {})

    def test_a_letter_that_fits_two_is_not_taken_for_the_wanted_one(self):
        self.assertEqual(letter_among('羽蛇之遮断D', ['羽蛇之决断', '羽蛇之遮断']), 1)
        self.assertEqual(letter_among('羽蛇之决断', ['羽蛇之遮断']), -1)
        self.assertIsNone(letter_among('羽蛇之口断', ['羽蛇之遮断']))
        # 图鉴里还没有的，只能看像不像
        self.assertEqual(letter_among('全新系列之未知D', ['全新系列之未知']), 0)

    def test_shop_names_can_be_kept_as_the_shop_writes_them(self):
        data = {'weapons': {'items': {'银白救令': {}}}}
        self.assertEqual(list(corrected(data)['weapons']['items']), ['银白敕令'])
        self.assertEqual(corrected(data, shop=False), data)

    def test_parts_without_items_are_left_alone(self):
        data = {'version': 1, 'wedges': {}, 'roster': {'read_at': 1}, 'weapon_recipes': {'items': None}, 'material_recipes': None}
        self.assertEqual(corrected(data), data)

    def test_two_that_fit_equally_well_are_left_alone(self):
        self.assertEqual(match(['高级部件·某柄'], ['高级部件·握柄', '高级部件·剑柄']), {})


if __name__ == '__main__':
    unittest.main()
