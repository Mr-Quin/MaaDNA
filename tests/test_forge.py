import itertools
import os
import sys
import tempfile
import unittest
import zlib

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.device.base import Screen  # noqa: E402
from src.inventory import craft  # noqa: E402
from src.inventory import forge as F  # noqa: E402
from src.inventory import survey as V  # noqa: E402
from src.inventory.needs import Limits, plan  # noqa: E402
from src.inventory.store import RECIPES, Store  # noqa: E402
from src.inventory.survey import Survey  # noqa: E402
from tests.test_inventory import Clock, item  # noqa: E402

PITCH, FIRST = F.PITCH, F.FIRST
# 滚到底时最后一行上面还有这么多行
ABOVE = (F.LAST - F.FIRST) / F.PITCH


class Forge:
    """假的铸造页。recipes 是 {分类: [(名称, 设计稿, 已拥有, [(持有, 需要, 材料名称)])]}。"""

    def __init__(self, recipes, jump=3.5):
        self.recipes, self.jump = recipes, jump
        self.tab, self.at, self.tip, self.opens_at = '全部', 0, None, 0
        self.log, self.crafted, self.deaf = [], 0, 0
        # 往上一次滚几行，滚到第几行以后就滚不动了，读不到哪一行
        self.up, self.stuck, self.unseen = 99, None, None

    def rows(self):
        return [(FIRST + PITCH * (n - self.at), r) for n, r in enumerate(self.recipes.get(self.tab, []))]

    def screen(self):
        img = np.full((720, 1280, 3), 6, np.uint8)
        items = [item('铸造', 0.071, 0.026), item(self.tab, 0.184, 0.074), item('类型', 0.08, 0.81), item('全部领取', 0.52, 0.815)]
        for y, (name, plans, owned, costs) in self.rows():
            if not 0.2 < y < 0.81 or name == self.unseen:
                continue
            count = '30' if plans is None else str(plans)
            edge = 0.1345 + 0.007 * len(count) + 0.004
            self.box(img, 0.125, edge, y, 34)
            self.box(img, edge + 0.004, edge + 0.055, y, 34)
            self.ink(img, 0.137, y, plans)
            items += [
                item(name, 0.15, y - 0.031),
                item(count, (0.1345 + edge) / 2, y),
                item(f'已拥有：{owned}', edge + 0.03, y),
                item('280,000', 0.522, y - 0.036),
            ]
            ready = plans != 0 and all(have >= need for have, need, _ in costs)
            items.append(item('开始铸造' if ready else '铸造路径', 0.542, y))
            for n, (have, need, _) in enumerate(costs):
                items.append(item(f'{have}/{need}', F.SLOTS[n], y + 0.011))
                x, z = round(F.SLOTS[n] * 1280), round((y + 0.011) * 720)
                img[z - 4 : z + 4, x - 8 : x + 8] = 230
        if self.tip:
            name, have = self.tip
            items = [i for i in items if i['x'] < 0.33 or i['y'] < 0.1]
            items += [item(name, 0.45, 0.383), item(f'持有数：{have}', 0.434, 0.443), item('获取途径', 0.43, 0.607)]
            items += [item('密函：甲甲 持有数：0', 0.47, 0.648), item('铸造（可铸造：7）', 0.45, 0.85)]
        # 文字不画出来，但读过的画面按像素认，文字变了像素也要变
        img[-1, :4] = np.frombuffer(zlib.crc32(repr(items).encode()).to_bytes(4, 'little') * 3, np.uint8).reshape(4, 3)
        return Screen(img, [i for i in items if i['y'] < 0.1 or i['y'] > 0.8 or 0.22 < i['y'] < 0.78 or self.tip])

    def box(self, img, x0, x1, y, level):
        img[round((y - 0.014) * 720) : round((y + 0.016) * 720), round(x0 * 1280) : round(x1 * 1280)] = level

    def ink(self, img, x0, y, plans):
        """无限的符号又矮又宽，不够的数是红的。"""
        z, a = round(y * 720), round(x0 * 1280)
        if plans is None:
            img[z - 4 : z + 4, a : a + 24] = 200
        elif plans == 0:
            img[z - 5 : z + 5, a : a + 5] = 30, 30, 200

    def click(self, x, y):
        if x > 0.48 and 0.22 < y < 0.83:
            self.crafted += 1
        elif tab := next((t for t, tx in F.TABS.items() if abs(tx - x) < 0.01 and y < 0.05), None):
            self.tab, self.at = tab, self.opens_at
        elif abs(y - F.BLANK[1]) < 0.02:
            self.tip = None
        elif not self.tip:
            for z, (_, _, _, costs) in self.rows():
                for n, (have, _, name) in enumerate(costs):
                    if abs(F.SLOTS[n] - x) < 0.01 and abs(z - F.ICON_UP - y) < 0.02:
                        self.deaf -= 1
                        if self.deaf < 0:
                            self.tip = (name, have)

    def scroll(self, down):
        self.tip = None
        end = max(0, len(self.recipes.get(self.tab, [])) - 1 - ABOVE)
        if self.stuck is None or self.at < self.stuck:
            self.at = min(self.at + self.jump, end) if down else max(0, self.at - self.up)

    def do(self, step, spot):
        self.log.append(step)
        if step in ('top', 'scroll'):
            self.scroll(step == 'scroll')
        elif step not in ('next', 'finish', 'stop'):
            self.click(*spot)


def seen(page):
    scr = page.screen()
    return F.read_page(scr, lambda region: F.text(scr, region))


def go(page, survey, most=600):
    survey.now = Clock()
    waits = 0
    for _ in range(most):
        survey.now.t += 0.3
        now = seen(page)
        found = survey.step(now)
        if not found:
            waits += 1
            if waits > 40:
                return 'waiting'
            continue
        waits = 0
        survey.take(*found, now)
        page.do(*found)
        if found[0] in ('finish', 'stop'):
            return found[0]
    return 'endless'


COMMON = (2, 2, '高级武器部件')


def weapons(count=17):
    """每种的持有数都不同，和真的一样；第三把有设计稿但缺部件。"""
    made = [(chr(0x5E10 + 7 * n) + chr(0x7E10 + n) + chr(0x8E10 + n), n % 3, n % 2, [COMMON, (n % 9, 1, '部件')]) for n in range(count)]
    return [*made, ('棘刺绝响', 1, 0, [(0, 50, '织羽的残响'), (3, 5, '绝响之证')])]


def materials():
    parts = [
        (f'中级武器部件·{p}', None, 10 + n, [(40 + n, 3, '初级部件')])
        for n, p in enumerate(('枪身', '枪机', '枪管', '饰物', '刀刃', '握柄'))
    ]
    return [*parts, ('启迪冠冕', None, 0, [(0, 3, '花叶金冕')]), ('嗅盐·二x10', None, 0, [(21342, 6, '草'), (1, 10, '露水')])]


def forge(**k):
    return Forge({F.WEAPONS: weapons(), F.MATERIALS: materials()}, **k)


def restless(page, after=0):
    """名称每看一次都读得不一样，认不出列表已经停住。往下滚过 after 次以后才这样。"""
    shown, scroll, looks, page.rolls = page.screen, page.scroll, itertools.count(), []
    page.scroll = lambda down: (page.rolls.append(down), scroll(down))

    def screen():
        scr, n = shown(), next(looks)
        if sum(page.rolls) < after:
            return scr
        img = scr.img.copy()
        img[0, 0] = n // 256, n % 256, 0
        return Screen(img, [{**i, 't': i['t'] + chr(0x4E00 + n)} if i['x'] == 0.15 else i for i in scr.items])

    page.screen = screen
    return page


def astray(page):
    """点分类时总是点开了材料说明，所以一直到不了要去的分类。"""
    click, page.tabs = page.click, []

    def clicked(x, y):
        if page.tip:
            click(x, y)
        else:
            page.tabs.append((x, y))
            page.tip = ('别的材料', 1)

    page.click = clicked
    return page


class PageTest(unittest.TestCase):
    def test_numbers_the_game_showed(self):
        cost = lambda t: F.cost_in(t)
        self.assertEqual(cost('6/1'), F.Cost(6, 1))
        self.assertEqual(cost('161.9k/50'), F.Cost(161900, 50, True))
        self.assertEqual(cost('78704/75'), F.Cost(78704, 75))
        for misread in ('B/1', 'n/1', '/1', '47', '', '6/0', '1.2.3k/5'):
            self.assertIsNone(cost(misread), misread)
        self.assertEqual([F.owned_in(t) for t in ('已拥有：7', '1已拥有：0', '已押有:10', '已拥有')], [7, 0, 10, None])

    def test_the_clock_after_the_coins_is_not_a_digit(self):
        self.assertEqual((F.whole('5000①'), F.whole('280,000'), F.whole('①')), (5000, 280000, None))

    def test_the_window_for_a_batch(self):
        texts = [('铸造确认', 0.275, 0.28), ('爆弹x3', 0.33, 0.362), ('设计稿：OO', 0.337, 0.389), ('已拥有：0', 0.388, 0.389)]
        texts += [('铸造数量：3/7', 0.498, 0.441), ('54/12', 0.432, 0.576), ('150,000', 0.463, 0.629), ('①45分0秒', 0.54, 0.629)]
        texts += [('开始铸造', 0.6, 0.694), ('取消', 0.398, 0.697), ('X', 0.319, 0.698), ('O', 0.523, 0.698)]
        ask = F.read_page(Screen(np.zeros((720, 1280, 3), np.uint8), [item(*t) for t in texts])).ask
        self.assertEqual(ask, F.Ask('爆弹', 3, (0.6, 0.694), (0.398, 0.697), True, 3, 7))

    def test_a_batch_in_production(self):
        self.assertEqual((F.due_in('29分55秒(0/2)'), F.due_in('28分11秒（0/2)'), F.due_in('1天15小时')), (2, 2, None))

    def test_names_keep_one_kind_of_dot(self):
        for read in ('圣血·手枪', '圣血.手枪', '圣血・手枪', '圣血：手枪'):
            self.assertEqual(F.tidy(read), '圣血·手枪')

    def test_a_row(self):
        rows = seen(
            Forge({'全部': [('薄暮契约', 1, 0, [COMMON, (6, 1, '')]), ('嗅盐·二x10', None, 3, [(1, 10, '')]), ('焦渴', 0, 1, [COMMON])]})
        ).rows
        self.assertEqual([(r.name, r.batch, r.plans, r.owned, r.ready) for r in rows],
                         [('薄暮契约', 1, 1, 0, True), ('嗅盐·二', 10, F.ENDLESS, 3, False), ('焦渴', 1, 0, 1, False)])  # fmt: skip
        self.assertEqual(rows[0].costs, (F.Cost(2, 2), F.Cost(6, 1)))
        self.assertTrue(all(r.sound for r in rows))

    def test_a_name_with_the_word_owned_in_it(self):
        self.assertEqual([r.name for r in seen(Forge({'全部': [('乌有之刃', 1, 0, [COMMON])]})).rows], ['乌有之刃'])

    def test_a_red_zero_is_known_by_its_colour(self):
        img = np.zeros((720, 1280, 3), np.uint8)
        img[300:310, 200:205] = 30, 30, 200
        scr = Screen(img, [])
        self.assertTrue(F.red(scr, (0.15, 0.4, 0.17, 0.45)))
        # 旁边的红色不算
        self.assertFalse(F.red(scr, (0.17, 0.4, 0.19, 0.45)))
        self.assertFalse(F.red(scr, (0.15, 0.45, 0.17, 0.5)))
        img[300:310, 200:205] = 200
        self.assertFalse(F.red(scr, (0.15, 0.4, 0.17, 0.45)))

    def test_a_lone_digit_in_a_note_is_read_again(self):
        texts = [
            ('铸造', 0.071, 0.026),
            ('材料', 0.268, 0.074),
            ('莲草', 0.49, 0.53),
            ('持有数：', 0.50, 0.587),
            ('途径获取', 0.5, 0.65),
            ('获取途径', 0.5, 0.8),
        ]
        scr = Screen(np.zeros((720, 1280, 3), np.uint8), [item(*t) for t in texts])
        self.assertEqual(F.read_page(scr, lambda region: '持有数：1').tip, F.Tip('莲草', 1, ()))

    def test_a_tab_name_lost_in_the_background_is_read_again(self):
        scr = Screen(np.zeros((720, 1280, 3), np.uint8), [item('铸造', 0.071, 0.026)])
        for tab, x in F.TABS.items():
            enlarged = lambda region: tab if region[0] < x < region[2] and region[1] < 0.075 < region[3] else ''
            self.assertEqual(F.read_page(scr, enlarged).tab, tab)
        self.assertIsNone(F.read_page(scr, lambda region: '').tab)

    def test_one_reading_is_not_enough(self):
        def reading(*reads):
            reads = iter(reads)
            return F.agreed(F.cost_in, lambda r: next(reads), lambda r: next(reads), (0, 0, 1, 1))

        self.assertEqual(reading('6/1', '8/1', '8/1'), F.Cost(8, 1))
        self.assertIsNone(reading('6/1', '8/1', 'B/1', '5/1'))

    def test_a_row_that_contradicts_its_button_is_not_trusted(self):
        row = F.Row('甲', 0.3, 1, 1, 0, (F.Cost(0, 1),), 100, True)
        self.assertFalse(row.sound)

    def test_a_tip_as_the_game_showed_it(self):
        texts = [
            ('铸造', 0.071, 0.026), ('全部', 0.142, 0.073), ('6/1', 0.358, 0.318), ('薄暮契约的枪机', 0.432, 0.383), ('持有数：6', 0.414, 0.443),
            ('武器部件，可用于铸造武器', 0.453, 0.476), ('获取途径', 0.412, 0.607), ('密函：薄暮契约持有数：0', 0.459, 0.648), ('重铸', 0.406, 0.703),
        ]  # fmt: skip
        page = F.read_page(Screen(np.zeros((720, 1280, 3), np.uint8), [item(*t) for t in texts]))
        self.assertEqual((page.rows, page.tip), ((), F.Tip('薄暮契约的枪机', 6, ('密函：薄暮契约', '重铸'))))


class SurveyTest(unittest.TestCase):
    def run_through(self, page, **k):
        survey = Survey(**k)
        self.assertEqual(go(page, survey), 'finish', survey.problem)
        self.assertEqual(page.crafted, 0)
        return {tab: survey.result(tab) for tab in F.TABS}

    def test_reads_every_recipe_once(self):
        for jump in (1, 2.4, 3.5):
            page = forge(jump=jump)
            got = self.run_through(page)
            self.assertEqual([r['name'] for r in got[F.WEAPONS]], [w[0] for w in weapons()])
            self.assertEqual([r['name'] for r in got[F.MATERIALS]], [m[0].partition('x')[0] for m in materials()])
            self.assertEqual([[c['have'] for c in r['costs']] for r in got[F.WEAPONS]], [[c[0] for c in w[3]] for w in weapons()])
            self.assertNotIn(None, [r['ready'] for t in got.values() for r in t])
            self.assertEqual([r['plans'] for r in got[F.WEAPONS]], [w[1] for w in weapons()])
            self.assertEqual({r['plans'] for r in got[F.MATERIALS]}, {'unlimited'})

    def test_the_fuller_of_two_readings_is_kept(self):
        """同一行在两页里都看得到，第一种材料一直读不出来，已拥有的数量只有一页读得出来。"""
        name, _, owned, _ = weapons()[4]
        for first in (True, False):
            page = Forge({F.WEAPONS: weapons()})
            screen = page.screen

            def flawed():
                scr = screen()
                y = next((y for y, row in page.rows() if row[0] == name and page.tab == F.WEAPONS), 9)
                lost = ['2/2', *(['已拥有'] if (page.at == 0) == first else [])]
                here = lambda i: abs(i['y'] - y) < 0.02 and any(word in i['t'] for word in lost)
                return Screen(scr.img, [i for i in scr.items if not here(i)])

            page.screen = flawed
            survey = Survey((F.WEAPONS,))
            self.assertEqual(go(page, survey), 'finish', survey.problem)
            row = survey.result(F.WEAPONS)[4]
            self.assertEqual((row['name'], row['owned'], row['costs'][0]['have']), (name, owned, None))

    def test_only_missing_or_shared_materials_are_opened(self):
        page = forge()
        got = self.run_through(page)
        named = {c['name']: c['from'] for t in got.values() for r in t for c in r['costs'] if 'name' in c}
        self.assertEqual(set(named), {'高级武器部件', '织羽的残响', '绝响之证', '花叶金冕', '露水'})
        self.assertEqual(named['露水'], ['密函：甲甲', '铸造'])
        unowned = sum(owned == 0 for _, _, owned, _ in weapons()[:-1])
        self.assertEqual(page.log.count('icon'), unowned + 4)

    def test_known_materials_are_not_opened_again(self):
        page = forge()
        self.run_through(page, known=lambda *_: {'name': '已知', 'from': []})
        self.assertNotIn('icon', page.log)

    def test_a_dead_click_on_a_material(self):
        page = forge()
        page.deaf = 2
        self.assertEqual(self.run_through(page)[F.WEAPONS][-1]['costs'][0]['name'], '织羽的残响')
        page = forge()
        page.deaf = 10**9
        self.assertNotIn('name', self.run_through(page)[F.WEAPONS][-1]['costs'][0])

    def test_a_dead_scroll_ends_with_a_reason(self):
        survey = Survey()
        self.assertEqual(go(forge(jump=0), survey), 'stop')
        self.assertIn('未能滚动', survey.problem)

    def test_a_scroll_that_dies_halfway_is_not_the_end(self):
        page, survey = forge(jump=2.4), Survey()
        page.stuck = 7
        self.assertEqual(go(page, survey), 'stop')
        self.assertIn('未能滚动', survey.problem)

    def test_a_list_left_halfway_is_read_from_the_top(self):
        page = forge()
        page.opens_at, page.up = 3, 2
        self.assertEqual([r['name'] for r in self.run_through(page)[F.WEAPONS]], [w[0] for w in weapons()])

    def test_a_row_that_is_never_seen_ends_with_a_reason(self):
        page, survey = forge(), Survey()
        page.unseen = weapons()[6][0]
        self.assertEqual(go(page, survey), 'stop')
        self.assertIn('有一行无法读取', survey.problem)

    def test_a_jump_over_unseen_rows_ends_with_a_reason(self):
        survey = Survey()
        self.assertEqual(go(forge(jump=8), survey), 'stop')
        self.assertIn('没有重复的行', survey.problem)

    def test_look_alike_neighbours_do_not_hide_a_jump(self):
        parts = [
            (f'中级武器部件·{a}{b}', None, 10 + n, [(40 + n, 3, '')])
            for n, (a, b) in enumerate((a, b) for a in '枪刀剑弓' for b in '身机管柄')
        ]
        page, survey = Forge({F.MATERIALS: parts}, jump=6), Survey((F.MATERIALS,))
        self.assertEqual(go(page, survey), 'stop')
        page, survey = Forge({F.MATERIALS: parts}), Survey((F.MATERIALS,))
        self.assertEqual(go(page, survey), 'finish')
        self.assertEqual(len(survey.result(F.MATERIALS)), len(parts))

    def test_materials_are_not_clicked_while_the_list_moves(self):
        page, survey = Forge({F.MATERIALS: materials()}), Survey((F.MATERIALS,))
        survey.now = clock = Clock()
        page.tab, page.at = F.MATERIALS, 2.59
        survey.above, survey.found[F.MATERIALS] = V.view_of(seen(page).rows), [V.Entry(r) for r in seen(page).rows]
        survey.span = 5
        self.assertIsNone(survey.step(seen(page)))
        clock.t += 0.5
        self.assertEqual(survey.step(seen(page))[0], 'icon')
        page.at -= 0.3
        self.assertIsNone(survey.step(seen(page)))

    def test_an_empty_or_unknown_screen_waits(self):
        self.assertIsNone(Survey().step(None))


def recipe(name, plans=1, owned=0, costs=((2, 2), (1, 1)), ready=None):
    enough = plans != 0 and all(None not in (a, b) and a >= b for a, b in costs)
    return {
        'name': name, 'batch': 1, 'plans': plans, 'owned': owned, 'coins': 280000, 'ready': enough if ready is None else ready,
        'costs': [{'have': a, 'need': b} for a, b in costs],
    }  # fmt: skip


class CraftTest(unittest.TestCase):
    def test_what_is_missing(self):
        self.assertEqual(craft.lacking(recipe('甲', 0, costs=((2, 2), (0, 1), (0, 1)))), [('设计稿', 1), ('专用部件', 2)])
        self.assertIsNone(craft.lacking(recipe('甲', None)))
        self.assertIsNone(craft.lacking(recipe('甲', costs=((None, None),))))

    def test_nearest_first_and_owned_ones_left_out(self):
        far, near = recipe('远', 0, costs=((0, 1), (0, 1))), recipe('近', 0)
        can, rest = craft.unowned([far, near, recipe('可'), recipe('有', owned=1)])
        self.assertEqual(([r['name'] for r in can], [r['name'] for r in rest]), (['可'], ['近', '远']))

    def test_names_that_differ_by_one_character(self):
        recipes = [recipe('春玦载'), recipe('圣血·手枪'), recipe('圣血·太刀')]
        self.assertEqual(craft.recipe_for('春玦戟', recipes)['name'], '春玦载')
        self.assertEqual(craft.recipe_for('圣血·太刀', recipes)['name'], '圣血·太刀')
        self.assertIsNone(craft.recipe_for('圣血·鞭刃', recipes))
        # 多读出一个字母的比差一个字的更像
        recipes = [{'name': n} for n in ('告谕圣言', '告谕圣音D')]
        self.assertEqual(craft.recipe_for('告谕圣音', recipes)['name'], '告谕圣音D')

    def test_letters_are_not_bought_for_weapons_that_only_lack_shared_materials(self):
        facts = lambda: {'finished': False, 'owned': False, 'level': None, 'letters': 0}
        recipes = [recipe('可以'), recipe('共用', costs=((0, 2), (1, 1))), recipe('远远', 0, costs=((0, 1), (0, 1))), recipe('近近', 0)]
        found = {'weapons': {n: facts() for n in ('可以', '共用', '不明', '远远', '近近')}}
        missing = {n: craft.letters_left(n, recipes) for n in found['weapons']}
        self.assertEqual(missing, {'可以': 0, '共用': 0, '不明': None, '远远': 3, '近近': 1})
        del missing['不明']
        orders = plan(found, Limits(2, 100), 100, missing=missing)
        self.assertEqual([o.name for o in orders], ['近近', '远远', '不明'])

    def test_weapons_do_not_pass_characters(self):
        facts = lambda: {'finished': False, 'owned': False, 'level': None, 'letters': 0}
        orders = plan({'characters': {'人': facts()}, 'weapons': {'近近': facts()}}, Limits(2, 100), 100, missing={'近近': 1})
        self.assertEqual([o.name for o in orders], ['人', '近近'])

    def test_a_contradicting_recipe_decides_nothing(self):
        self.assertIsNone(craft.letters_left('甲', [recipe('甲', ready=False)]))
        self.assertIsNone(craft.letters_left('甲', [recipe('甲', 0) | {'ready': None}]))

    def test_an_unknown_shared_material_leaves_the_count_open(self):
        self.assertEqual(craft.together([recipe('甲')]), (None, []))

    def test_shared_materials_are_counted_once(self):
        tube = lambda have, name='试管': recipe('甲', costs=((have, 2), (1, 1))) | {'costs': [{'have': have, 'need': 2, 'name': name}]}
        self.assertEqual(craft.together([tube(2), tube(2), tube(2)]), (1, [('试管', 2, 2)]))
        self.assertEqual(craft.together([tube(5), tube(5)]), (2, []))
        self.assertEqual(craft.together([tube(2), tube(2, '别的')]), (2, []))


class StoreTest(unittest.TestCase):
    def test_material_names_are_kept_until_the_recipe_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(os.path.join(folder, 'inventory.json'))
            section = RECIPES[F.MATERIALS]
            self.assertEqual(store.items(section), [])
            row = recipe('启迪冠冕', costs=((0, 3),))
            row['costs'][0].update(name='花叶金冕', **{'from': ['重铸']})
            store.put(section, items=[row])
            store = Store(store.path)
            self.assertEqual(store.told(section, '启迪冠冕', 0, 3), {'name': '花叶金冕', 'from': ['重铸']})
            self.assertEqual(len(store.recent(section)), 1)
            store.data[section]['read_at'] -= 25 * 3600
            self.assertEqual(store.recent(section), [])
            for other in (('启迪冠冕', 0, 5), ('启迪冠冕', 1, 3), ('别的', 0, 3)):
                self.assertIsNone(store.told(section, *other))


if __name__ == '__main__':
    unittest.main()
