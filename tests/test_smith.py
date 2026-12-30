import os
import sys
import unittest
import zlib

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.device.base import Screen  # noqa: E402
from src.inventory import craft  # noqa: E402
from src.inventory import forge as F  # noqa: E402
from src.inventory.smith import Smith, matches  # noqa: E402
from tests.test_forge import Forge, seen  # noqa: E402
from tests.test_inventory import Clock, item  # noqa: E402

SHARED = '爆弹'


class Smithy(Forge):
    """能真的开始铸造的假铸造页。每把武器都要两个共用的「爆弹」，bombs 是持有数。"""

    def __init__(self, weapons, bombs=2, jump=3.5):
        super().__init__({F.WEAPONS: weapons}, jump)
        self.bombs, self.asking, self.making, self.cancelled = bombs, None, [], 0
        # 确认窗口显示的名称；点「开始铸造」没有反应；点「确定」没有反应
        self.wrong, self.dead, self.ignored = None, False, False
        # 点「取消」以后窗口还显示几帧；这些武器的设计稿数量读不出来；这些已经铸造完成
        self.linger, self.fading, self.blurred, self.finished = 0, None, (), ()

    def rows(self):
        shared = lambda costs: [(self.bombs, 2, SHARED), *costs[1:]]
        return [(y, (name, plans, owned, shared(costs))) for y, (name, plans, owned, costs) in super().rows()]

    def screen(self):
        if self.fading:
            asking, left = self.fading
            self.fading = (asking, left - 1) if left > 1 else None
        else:
            asking = self.asking
        if asking:
            said = f'确定要铸造{self.wrong or asking}×1吗？'
            items = [item('铸造确认', 0.275, 0.397), item(said, 0.497, 0.474), item('确定', 0.601, 0.578), item('取消', 0.397, 0.579)]
            img = np.full((720, 1280, 3), 9, np.uint8)
            img[-1, :2] = np.frombuffer(zlib.crc32(said.encode()).to_bytes(4, 'little') + b'\0\0', np.uint8).reshape(2, 3)
            return Screen(img, items)
        shown = super().screen()
        count = lambda i, y: abs(i['y'] - y) < 0.02 and i['x'] < 0.16
        blurred = [y for y, r in self.rows() if r[0] in self.blurred]
        shown = Screen(shown.img, [i for i in shown.items if not any(count(i, y) for y in blurred)])
        busy = [y for y, r in self.rows() if r[0] in self.making]
        near = lambda i: any(abs(i['y'] - y) < 0.02 for y in busy)
        items = [i for i in shown.items if not (near(i) and i['x'] > 0.3)]
        img = shown.img.copy()
        for y in busy:
            img[round((y - 0.02) * 720) : round((y + 0.04) * 720), round(0.29 * 1280) : round(0.48 * 1280)] = 6
            # 剩余时间显示在后面几格材料的位置
            for x in F.SLOTS[2:]:
                img[round((y + 0.011) * 720) - 4 : round((y + 0.011) * 720) + 4, round(x * 1280) - 8 : round(x * 1280) + 8] = 230
            if 0.2 < y < 0.81:
                done = any(r[0] in self.finished for z, r in self.rows() if z == y)
                items += (
                    [item('领取', 0.541, y), item('铸造完成', 0.386, y)]
                    if done
                    else [item('加速铸造', 0.541, y), item('2小时59分(0/1)', 0.386, y - 0.011)]
                )
        if {*self.making} & {*self.finished}:
            items.append(item('全部领取', 0.883, 0.972))
        img[-1, 8:10] = len(self.making)
        return Screen(img, items)

    def click(self, x, y):
        if self.asking:
            if 0.55 < y < 0.61 and 0.305 < x < 0.492:
                self.fading = (self.asking, self.linger) if self.linger else None
                self.asking, self.cancelled = None, self.cancelled + 1
            elif 0.55 < y < 0.61 and 0.509 < x < 0.695 and not self.ignored:
                self.making.append(self.asking)
                self.asking, self.bombs = None, self.bombs - 2
            return
        for z, (name, plans, _, costs) in self.rows():
            if 0.483 < x < 0.602 and abs(z - y) < 0.02:
                if name in self.making:
                    raise AssertionError('点了「加速铸造」')
                if plans != 0 and all(have >= need for have, need, _ in costs) and not self.dead:
                    self.asking = name
                return
        super().click(x, y)


def weapon(name, plans=1, owned=0, parts=1):
    return name, plans, owned, [(0, 2, SHARED), (parts, 1, '部件'), (3, 1, '部件')]


NAMES = [
    '裂魂',
    '茵布拉花序',
    '烈焰孤沙',
    '薄暮契约',
    '若华的飞光',
    '引浪小调',
    '雀舞云屏',
    '三角缪斯',
    '破晓赞美诗',
    '孤雏的羽迹',
    '未来之鸽',
]


def shelf(**changes):
    """默认都有设计稿和部件，但是都已经拥有。changes 是 {名称: 参数}。"""
    return [weapon(n, **{'owned': 1, **changes.get(n, {})}) for n in NAMES]


def go(page, smith, most=600):
    smith.now, waits = Clock(), 0
    for _ in range(most):
        smith.now.t += 0.3
        now = seen(page)
        found = smith.step(now)
        if not found:
            waits += 1
            if waits > 60:
                return 'waiting'
            continue
        waits = 0
        smith.take(*found, now)
        page.log.append(found[0])
        if found[0] in ('top', 'scroll'):
            page.scroll(found[0] == 'scroll')
        elif found[0] in ('finish', 'stop'):
            return found[0]
        elif found[0] not in ('next', 'made'):
            page.click(*found[1])
    return 'endless'


class SmithTest(unittest.TestCase):
    def made(self, smith):
        return [r.name for r in smith.made]

    def test_makes_only_what_the_player_does_not_own(self):
        page = Smithy(shelf(三角缪斯={'owned': 0}, 未来之鸽={'owned': 0}), bombs=9)
        smith = Smith(rehearse=False)
        self.assertEqual(go(page, smith), 'finish', smith.problem)
        self.assertEqual(page.making, ['三角缪斯', '未来之鸽'])
        self.assertEqual(self.made(smith), page.making)
        self.assertEqual(page.cancelled, 0)

    def test_stops_when_the_shared_material_is_used_up(self):
        page = Smithy(shelf(三角缪斯={'owned': 0}, 未来之鸽={'owned': 0}), bombs=2)
        smith = Smith(rehearse=False)
        self.assertEqual(go(page, smith), 'finish', smith.problem)
        self.assertEqual((page.making, page.bombs), (['三角缪斯'], 0))

    def test_rehearsing_cancels_every_time(self):
        page = Smithy(shelf(三角缪斯={'owned': 0}, 未来之鸽={'owned': 0}))
        smith = Smith()
        self.assertEqual(go(page, smith), 'finish', smith.problem)
        self.assertEqual((page.making, page.cancelled), ([], 2))
        self.assertEqual(self.made(smith), ['三角缪斯', '未来之鸽'])

    def test_named_weapons_may_be_owned(self):
        page = Smithy(shelf(引浪小调={'parts': 0}), bombs=9)
        smith = Smith(['孤雏的羽迹', '引浪小调', '不存在的剑'], rehearse=False)
        self.assertEqual(go(page, smith), 'finish', smith.problem)
        self.assertEqual(page.making, ['孤雏的羽迹'])
        self.assertEqual(list(smith.skipped()), [('引浪小调', '材料或铜币不足')])
        self.assertEqual(smith.unfound(), ['不存在的剑'])

    def test_the_limit(self):
        page = Smithy([weapon(n) for n in NAMES], bombs=99)
        smith = Smith(most=3, rehearse=False)
        self.assertEqual(go(page, smith), 'finish')
        self.assertEqual(len(page.making), 3)

    def test_a_weapon_already_in_production_is_left_alone(self):
        page = Smithy(shelf(三角缪斯={'owned': 0}), bombs=9)
        page.making.append('三角缪斯')
        smith = Smith(rehearse=False)
        self.assertEqual(go(page, smith), 'finish', smith.problem)
        self.assertEqual((smith.made, list(smith.skipped())), ([], [('三角缪斯', '正在铸造或待领取')]))

    def test_another_name_in_the_window_is_cancelled(self):
        page = Smithy(shelf(三角缪斯={'owned': 0}))
        page.wrong = '孤雏的羽迹'
        smith = Smith(rehearse=False)
        self.assertEqual(go(page, smith), 'stop')
        self.assertEqual((page.making, page.cancelled), ([], 1))
        self.assertIn('确认窗口显示的是「孤雏的羽迹」', smith.problem)

    def test_a_dead_button_ends_in_a_message(self):
        page = Smithy(shelf(三角缪斯={'owned': 0}))
        page.dead = True
        smith = Smith(rehearse=False)
        self.assertEqual(go(page, smith), 'stop')
        self.assertIn('没有出现确认窗口', smith.problem)
        self.assertEqual(page.log.count('open'), 3)

    def test_a_window_that_stays_open_is_confirmed_only_once(self):
        page = Smithy(shelf(三角缪斯={'owned': 0}))
        page.ignored = True
        smith = Smith(rehearse=False)
        self.assertEqual(go(page, smith), 'stop')
        self.assertEqual(page.log.count('pay'), 1)
        self.assertIn('没有关闭', smith.problem)

    def test_a_window_the_job_did_not_open_is_never_confirmed(self):
        page = Smithy(shelf(三角缪斯={'owned': 0}))
        page.asking = '三角缪斯'
        smith = Smith(rehearse=False)
        self.assertEqual((go(page, smith), page.making), ('stop', []))
        self.assertIn('没有点击「开始铸造」却出现了确认窗口', smith.problem)

    def test_a_window_that_cannot_be_read_ends_in_a_message(self):
        page = Smithy(shelf(三角缪斯={'owned': 0}))
        screen = page.screen
        page.screen = lambda: Screen((scr := screen()).img, [i for i in scr.items if '确定要铸造' not in i['t']])
        smith = Smith(rehearse=False)
        self.assertEqual((go(page, smith), page.making), ('stop', []))
        self.assertIn('无法读取铸造确认窗口', smith.problem)

    def test_a_weapon_that_does_not_start_after_confirming(self):
        page = Smithy(shelf(三角缪斯={'owned': 0}), bombs=9)
        click = page.click

        def refused(x, y):
            click(x, y)
            page.making.clear()

        page.click = refused
        smith = Smith(rehearse=False)
        self.assertEqual((go(page, smith), page.log.count('pay'), smith.made), ('stop', 1, []))
        self.assertIn('没有显示为正在铸造', smith.problem)

    def test_a_late_click_does_not_confirm(self):
        page = Smithy(shelf())
        page.asking = '三角缪斯'
        page.click(F.OPEN_X, 0.578)
        self.assertEqual((page.making, page.cancelled), ([], 0))

    def test_two_weapons_that_differ_by_one_character(self):
        for first in (['告谕圣音', '告谕圣言'], ['告谕圣言', '告谕圣音']):
            page = Smithy([weapon(n) for n in [*first, *NAMES]], bombs=99)
            smith = Smith(['告谕圣言'], rehearse=False)
            self.assertEqual(go(page, smith), 'finish', smith.problem)
            self.assertEqual(page.making, ['告谕圣言'])
        self.assertTrue(matches('孤雏的羽亦', '孤雏的羽迹'))
        self.assertTrue(matches('告谕圣音D', '告谕圣音'))
        self.assertFalse(matches('告谕圣音', '告谕圣言'))

    def test_a_window_that_fades_out_slowly(self):
        page = Smithy(shelf(三角缪斯={'owned': 0}, 未来之鸽={'owned': 0}))
        page.linger = 6
        smith = Smith()
        self.assertEqual(go(page, smith), 'finish', smith.problem)
        self.assertEqual(self.made(smith), ['三角缪斯', '未来之鸽'])

    def test_a_row_with_an_unread_number_is_reported(self):
        for names in ([], ['三角缪斯']):
            page = Smithy(shelf(三角缪斯={'owned': 0}), bombs=9)
            page.blurred = ['三角缪斯']
            smith = Smith(names, rehearse=False)
            self.assertEqual(go(page, smith), 'finish', smith.problem)
            self.assertEqual((page.making, list(smith.skipped())), ([], [('三角缪斯', '有数字未能读取')]))


class MakingTest(unittest.TestCase):
    def test_reads_a_row_in_production(self):
        page = Smithy([weapon('孤雏的羽迹', plans=0)])
        page.tab, page.making = F.WEAPONS, ['孤雏的羽迹']
        row = seen(page).rows[0]
        self.assertEqual((row.name, row.making, row.ready, row.costs, row.owned), ('孤雏的羽迹', True, None, (), 0))

    def test_a_finished_weapon_waits_to_be_claimed(self):
        page = Smithy([weapon('孤雏的羽迹', plans=0)])
        page.tab, page.making, page.finished = F.WEAPONS, ['孤雏的羽迹'], ['孤雏的羽迹']
        row = seen(page).rows[0]
        self.assertEqual((row.making, row.ready), (True, None))

    def test_no_letters_are_bought_for_it(self):
        recipe = {'name': '孤雏的羽迹', 'plans': 0, 'owned': 0, 'ready': None, 'costs': [], 'making': True}
        self.assertEqual(craft.letters_left('孤雏的羽迹', [recipe]), 0)


if __name__ == '__main__':
    unittest.main()
