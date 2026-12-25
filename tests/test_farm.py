import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.inventory.farm import ROWS, Farm, filled  # noqa: E402
from tests.test_goals import held, wedge  # noqa: E402


def lists(*wedges):
    return held('wedges', list(wedges))


def gain(data, name, count=1):
    for item in data['wedges']['items']:
        if item['name'] == name:
            item['held'], item['seen'] = item['held'] + count, True


class FarmTest(unittest.TestCase):
    def setUp(self):
        self.data = lists(
            wedge('甲之一', sources=['浴血精锐士官 Lv.70']),
            wedge('甲之二', seen=True, sources=['浴血精锐士官 Lv.70']),
            wedge('甲之三', tab='近战武器', sources=['残火帝皇之仁 Lv.70']),
            wedge('甲之四', held=1, sources=['残火帝皇之仁 Lv.70']),
        )

    def go(self, farm, *drops):
        """drops 是每一局刷到的名称。返回做过的事。"""
        did, drops = [], list(drops)
        for _ in range(60):
            step = farm.step(self.data)
            self.assertEqual(farm.step(self.data), step)
            did.append(step if step != 'play' else farm.stage['enemy'] or farm.row)
            if step == 'check':
                farm.checked()
            elif step == 'play':
                farm.start(self.data)
                farm.played()
                if drops and (name := drops.pop(0)):
                    gain(self.data, name)
            else:
                return did
        self.fail('没有结束')

    def test_it_stays_on_a_stage_until_it_has_everything_there(self):
        farm = Farm(9)
        did = self.go(farm, None, '甲之一', '甲之二', '甲之三')
        one, two = '浴血精锐士官', '残火帝皇之仁'
        self.assertEqual(did, ['check', one, 'check', one, 'check', one, 'check', 'check', two, 'check', 'finish'])
        self.assertEqual([name for name, *_ in farm.gained(self.data)], ['甲之一', '甲之二', '甲之三'])
        self.assertEqual(farm.left(self.data), ([], []))

    def test_the_last_run_is_checked_too(self):
        farm = Farm(2)
        self.assertEqual(self.go(farm), ['check', '浴血精锐士官', 'check', '浴血精锐士官', 'check', 'finish'])
        self.assertEqual((farm.runs, farm.gained(self.data)), (2, []))
        left, blocked = farm.left(self.data)
        self.assertEqual((sorted(w['name'] for w in left), blocked), (['甲之一', '甲之三', '甲之二'], []))

    def test_only_the_named_ones(self):
        self.assertEqual(self.go(Farm(9, names=['甲之三']), '甲之三'), ['check', '残火帝皇之仁', 'check', 'finish'])
        self.assertEqual(self.go(Farm(9, names=['甲之四'])), ['finish'])

    def test_what_was_found_out_before_the_first_run_was_not_farmed(self):
        farm = Farm(9, names=['甲之一', '甲之二'])
        self.assertEqual(farm.step(self.data), 'check')
        gain(self.data, '甲之一')
        farm.checked()
        self.assertEqual((farm.step(self.data), farm.news(self.data)), ('play', []))
        farm.start(self.data)
        farm.played()
        gain(self.data, '甲之二', 2)
        self.assertEqual((farm.news(self.data), farm.news(self.data)), ([('甲之二', '金', 2)], []))

    def test_only_those_collected_before_are_opened(self):
        farm = Farm(9)
        farm.step(self.data)
        self.assertEqual(farm.visits(self.data), {'角色': [1]})
        farm = Farm(9, names=['甲之三'])
        farm.step(self.data)
        self.assertEqual(farm.visits(self.data), {'近战武器': []})

    def test_a_stage_that_cannot_be_played_gives_way_to_the_next(self):
        self.data = lists(wedge('甲之一', sources=['夜航手册 Lv.30']), wedge('甲之二', sources=['浴血精锐士官 Lv.70']))
        farm, tried = Farm(9), []
        while (step := farm.step(self.data)) != 'finish':
            if step == 'check':
                farm.checked()
            else:
                tried.append(farm.stage['enemy'] or farm.row)
                farm.refuse()
        self.assertEqual(tried, [*range(1, ROWS + 1), '浴血精锐士官'])
        self.assertEqual((farm.runs, len(farm.refused)), (0, 2))
        left, blocked = farm.left(self.data)
        self.assertEqual((left, sorted(w['name'] for w in blocked)), ([], ['甲之一', '甲之二']))

    def test_the_next_stage_is_checked_even_in_the_same_category(self):
        self.data = lists(
            wedge('甲之一', seen=True, sources=['浴血精锐士官 Lv.70']),
            wedge('甲之二', seen=True, sources=['浴血精锐士官 Lv.70']),
            wedge('甲之三', seen=True, sources=['残火帝皇之仁 Lv.70']),
        )
        farm = Farm(9)
        self.assertEqual((farm.step(self.data), farm.visits(self.data)), ('check', {'角色': [0, 1]}))
        farm.checked()
        self.assertEqual(farm.step(self.data), 'play')
        farm.start(self.data)
        farm.refuse()
        self.assertEqual((farm.step(self.data), farm.visits(self.data)), ('check', {'角色': [2]}))
        # 清单是旧的，其实早就有了，不是刷到的
        gain(self.data, '甲之三')
        farm.checked()
        self.assertEqual((farm.step(self.data), farm.news(self.data), farm.gained(self.data)), ('finish', [], []))

    def test_drops_of_a_whole_level_are_tried_elsewhere(self):
        self.data = lists(wedge('甲之一', sources=['浴血精锐士官 Lv.70']), wedge('甲之二', sources=['夜航手册 Lv.70']))
        farm, tried = Farm(1), []
        while (step := farm.step(self.data)) != 'finish':
            if step == 'check':
                farm.checked()
                continue
            tried.append((farm.stage['enemy'], farm.row, [w['name'] for w in farm.stage['wedges']]))
            farm.start(self.data)
            farm.refuse() if len(tried) < 3 else farm.played()
        self.assertEqual(tried, [('浴血精锐士官', 1, ['甲之一', '甲之二']), (None, 1, ['甲之二']), (None, 2, ['甲之二'])])

    def test_materials_for_crafting_may_drop_instead(self):
        farm = Farm(9, names=['甲之一'])
        self.assertEqual(farm.step(self.data), 'check')
        farm.checked()
        farm.start(self.data)
        farm.played()
        self.data['wedges']['items'][0]['craft'] = 1
        farm.checked()
        self.assertEqual((farm.step(self.data), farm.gained(self.data), farm.left(self.data)), ('finish', [], ([], [])))
        self.assertEqual([w['name'] for w in farm.ready(self.data)], ['甲之一'])

    def test_levels_above_the_limit_are_left_alone(self):
        self.data = lists(wedge('甲之一', sources=['浴血精锐士官 Lv.70']), wedge('甲之二', sources=['夜航手册 Lv.65']))
        farm = Farm(1, top='Lv.65')
        self.assertEqual(self.go(farm), ['check', 1, 'check', 'finish'])
        self.assertEqual([w['name'] for w in farm.beyond(self.data)], ['甲之一'])
        self.assertEqual(Farm(1).beyond(self.data), [])

    def test_after_a_loss_only_lower_levels_are_tried(self):
        sources = ('夜航手册 Lv.70', '浴血精锐士官 Lv.70', '夜航手册 Lv.75', '夜航手册 Lv.50')
        self.data = lists(*(wedge(f'甲之{n}', sources=[s]) for n, s in zip('一二三四', sources)))
        farm, tried = Farm(9), []
        while (step := farm.step(self.data)) != 'finish':
            if step == 'check':
                farm.checked()
                continue
            tried.append(farm.stage['level'])
            farm.start(self.data)
            self.assertEqual(farm.lost(), {'Lv.70': 65, 'Lv.50': 40}[tried[-1]])
        self.assertEqual((tried, farm.runs, farm.losses), (['Lv.70', 'Lv.50'], 0, 2))
        self.assertEqual(sorted(w['name'] for w in farm.beyond(self.data)), ['甲之一', '甲之三', '甲之二', '甲之四'])

    def test_what_drops_above_the_limit_is_told_when_the_stages_below_cannot_be_played(self):
        self.data = lists(
            wedge('甲之一', sources=['浴血精锐士官 Lv.70', '残火帝皇之仁 Lv.60']), wedge('甲之二', sources=['残火帝皇之仁 Lv.60'])
        )
        farm = Farm(1, top='Lv.65')
        farm.step(self.data)
        farm.refuse()
        self.assertEqual([w['name'] for w in farm.beyond(self.data)], ['甲之一'])
        self.assertEqual([[w['name'] for w in part] for part in farm.left(self.data)], [[], ['甲之二']])

    def test_the_lowest_level_lost_leaves_nothing(self):
        self.data = lists(wedge('甲之一', sources=['夜航手册 Lv.20']))
        farm = Farm(9)
        farm.step(self.data)
        farm.start(self.data)
        self.assertIsNone(farm.lost())
        self.assertEqual(self.go(farm)[-1], 'finish')

    def test_the_effect_may_be_read_differently(self):
        farm = Farm(1, names=['甲之一'])
        self.assertEqual(farm.step(self.data), 'check')
        farm.checked()
        farm.start(self.data)
        farm.played()
        gain(self.data, '甲之一')
        self.data['wedges']['items'][0]['stat'] += '，'
        self.assertEqual(farm.news(self.data), [('甲之一', '金', 1)])

    def test_an_unread_count_keeps_the_old_one(self):
        old = self.data['wedges']['items']
        new = [{**old[3], 'held': None}, {**old[0], 'held': None}, {**old[1], 'held': 2}, {**old[2], 'name': '乙之九', 'held': None}]
        self.assertEqual([i['held'] for i in filled(new, old)], [1, 0, 2, None])
        self.assertEqual(filled([{**old[1], 'kind': None, 'held': 3}], old), [{**old[1], 'held': 3}])
        twins = [wedge('甲之一', kind='火属性'), wedge('甲之一', kind='雷属性', held=4)]
        self.assertIsNone(filled([{**twins[1], 'kind': None, 'held': None}], twins)[0]['held'])
        self.assertEqual(filled([{**twins[1], 'held': None}], twins)[0]['held'], 4)


if __name__ == '__main__':
    unittest.main()
