import json
import os
import sys
import tempfile
import unittest
import zlib
from unittest.mock import patch

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent')]

from custom.report import PAGE, publish  # noqa: E402

from src.device.base import Screen  # noqa: E402
from src.inventory import letters as L  # noqa: E402
from src.inventory.errand import CENTER, Errand, Pass, extra  # noqa: E402
from src.inventory.needs import Limits, Order, plan, quantity, rank  # noqa: E402
from src.inventory.store import Store  # noqa: E402

ROWS = (0.42, 0.69)
# 游戏里的位置，不用 letters.py 里的，不然那边写错了这里也跟着错
TABS, TAB_Y = {L.CHARACTERS: 0.139, L.WEAPONS: 0.243, L.WEDGES: 0.347}, 0.19
UNFINISHED, NO_LETTERS = (0.806, 0.856), (0.910, 0.856)
STEPS = {(0.723, 0.602): 10, (0.673, 0.602): 1, (0.326, 0.602): -1, (0.277, 0.602): -10}


def item(t, x, y):
    return {'t': t, 'x': x, 'y': y}


class Shop:
    """假的密函商店：按画面上该有的字和亮块画出来，点哪里就怎么变。"""

    def __init__(self, stock, clues, unfinished=False, no_letters=False):
        # stock 是 {页签: [[名称, 等级, 持有数, 升满了没有]]}，等级是 None 的还没有拥有
        self.stock, self.clues = stock, clues
        self.tab, self.flags, self.row = L.WEDGES, {UNFINISHED: unfinished, NO_LETTERS: no_letters}, 0
        self.open, self.count, self.paid, self.log = None, 1, [], []
        self.misread, self.extra, self.stray = {}, [], []

    def shown(self):
        shown = [s for s in self.stock.get(self.tab, []) if not (self.flags[UNFINISHED] and s[3])]
        return [s for s in shown if not s[2]] if self.flags[NO_LETTERS] else shown

    def rows(self):
        shown = self.shown()
        return [shown[i : i + L.COLUMNS] for i in range(0, len(shown), L.COLUMNS)]

    def screen(self):
        img = np.full((720, 1280, 3), 40, np.uint8)
        if self.open:
            img[215:235, 440:560] = 255
            name, level, held, _ = self.open
            mark = '' if level is None else name + next(k for k, v in L.ROMAN.items() if v == level) + '？'
            items = [
                item(f'密函：{name}', 0.37, 0.319),
                item(f'持有数：{self.misread.get("held", held)}{mark}', 0.397, 0.357),
                item('可能获得的密函报酬', 0.388, 0.388),
                item(f'兑换数量{self.count}/{self.clues // 10}', 0.499, 0.545),
                item(str(self.misread.get('cost', self.count * 10)), 0.5, 0.66),
                item('取消', 0.397, 0.726),
                item('购买', 0.6, 0.726),
            ]
            # 数字变了画面就要不一样
            img[0, 0] = self.count % 256, held % 256, self.clues % 256
            return Screen(img, items + self.extra)
        items = [item('商店', 0.07, 0.025), item('委托密函', 0.452, 0.083), *(item(t, x, TAB_Y) for t, x in TABS.items())]
        x = round(TABS[self.tab] * 1280)
        img[130:145, x - 30 : x + 30] = 255
        for (bx, by), on in self.flags.items():
            if on:
                img[round(by * 720) - 3 : round(by * 720) + 3, round(bx * 1280) - 4 : round(bx * 1280) + 4] = 255
        for y, row in zip(ROWS, self.rows()[self.row :]):
            for n, s in enumerate(row):
                items += [item(f'密函：{s[0]}', L.FIRST + L.GAP * n, y), item('10', L.FIRST + L.GAP * n, y + 0.042)]
        # 文字没有画出来，但是读过的画面按像素认
        img[-1, :4] = np.frombuffer(zlib.crc32(repr(items).encode()).to_bytes(4, 'little') * 3, np.uint8).reshape(4, 3)
        return Screen(img, items)

    def do(self, step, spot):
        self.log.append(step)
        if step == 'tab':
            self.tab, self.row = next(t for t, x in TABS.items() if (x, TAB_Y) == spot), 0
        elif step == 'filter':
            self.flags[spot], self.row = not self.flags[spot], 0
        elif step == 'top':
            self.row = 0
        elif step == 'scroll':
            # 滚到底时最后两行都看得到。只有两行时游戏会补上空格子，也能滚动
            rows = len(self.rows())
            self.row = min(self.row + 1, max(rows - 2, min(rows - 1, 1), 0))
        elif step == 'card':
            if self.open:
                self.stray.append(spot)
                return
            column = round((spot[0] - L.FIRST) / L.GAP)
            row = next(n for n, y in enumerate(ROWS) if -0.02 < y - spot[1] < 0.15)
            self.open, self.count = self.rows()[self.row + row][column], 1
        elif step == 'count':
            self.count = min(max(1, self.count + STEPS[spot]), self.clues // 10)
        elif step == 'pay':
            self.paid.append((self.open[0], self.count))
            self.open[2] += self.count
            self.clues -= self.count * 10
            self.open = None
        elif step in ('close', 'rehearse'):
            self.open = None


class Clock:
    def __init__(self):
        self.t = 0

    def __call__(self):
        return self.t


def go(shop, errand, most=3000, late=0, frame=0.3):
    """late 是购买窗口的数字过几帧才变。"""
    shown, waits = [], 0
    errand.now = Clock()
    for _ in range(most):
        errand.now.t += frame
        # 窗口开着时画面慢 late 帧，刚打开的那几帧看到的还是列表
        shown = [*shown[-late - 1 :], shop.screen()] if shop.open else [shop.screen()]
        scr = shown[max(0, len(shown) - 1 - late)]
        page, offer = L.read_page(scr), L.read_offer(scr)
        found = errand.step(page, offer)
        if not found:
            waits += 1
            if waits > 40:
                return 'waiting'
            continue
        waits = 0
        errand.take(*found, page, offer)
        shop.do(*found)
        if found[0] == 'next' and not errand.passes and errand.limits and not errand.planned:
            errand.buy(plan(errand.found, errand.limits, errand.clues))
        if found[0] in ('finish', 'stop'):
            return found[0]
    return 'endless'


def stock(characters=20, weapons=30):
    return {
        L.CHARACTERS: [[chr(0x4E10 + n) + chr(0x6E10 + n), n % 7, n % 5, n % 4 == 0] for n in range(characters)],
        L.WEAPONS: [[chr(0x5E10 + n) + chr(0x7E10 + n), None if n % 5 == 1 and n % 3 else n % 6, 0, n % 3 == 0] for n in range(weapons)],
    }


BOTH = (L.CHARACTERS, L.WEAPONS)


class ReadTest(unittest.TestCase):
    def test_reads_everything_once(self):
        shop, errand = Shop(stock(), 12347), Errand(BOTH)
        self.assertEqual(go(shop, errand), 'finish')
        for tab, section in zip(BOTH, ('characters', 'weapons')):
            want = {
                n: {'finished': f, 'owned': f or lv is not None, 'level': None if f else lv, 'letters': None if f else held}
                for n, lv, held, f in shop.stock[tab]
            }
            self.assertEqual(errand.found[section], want)
        self.assertEqual(errand.progress(), [(50, None, '种')])
        self.assertEqual(errand.clues, 12340)
        self.assertEqual(shop.paid, [])
        self.assertNotIn('pay', shop.log)

    def test_starts_from_any_filter(self):
        shop, errand = Shop(stock(5, 0), 100, unfinished=True, no_letters=True), Errand((L.CHARACTERS,))
        self.assertEqual(go(shop, errand), 'finish')
        told = {n: f['finished'] for n, f in errand.found['characters'].items()}
        self.assertEqual(told, {n: finished for n, _, _, finished in shop.stock[L.CHARACTERS]})

    def test_long_list(self):
        shop, errand = Shop(stock(0, 120), 100), Errand((L.WEAPONS,))
        self.assertEqual(go(shop, errand), 'finish')
        self.assertEqual(len(errand.found['weapons']), 120)

    def test_a_name_missing_from_one_frame_shifts_nothing(self):
        for hidden in range(20):
            shop, errand = Shop(stock(20, 0), 100), Errand((L.CHARACTERS,))
            name, screen, left = shop.stock[L.CHARACTERS][hidden][0], shop.screen, [3]

            def flawed(screen=screen, name=name, left=left, shop=shop):
                scr = screen()
                # 轮到这一张之前的几帧里读不到它的名字
                if not shop.open and left[0] and len(errand.found['characters']) >= hidden * 0.7 - 1:
                    left[0] -= 1
                    return Screen(scr.img, [i for i in scr.items if name not in i['t']])
                return scr

            shop.screen = flawed
            self.assertEqual(go(shop, errand), 'finish', hidden)
            self.assertEqual(set(errand.found['characters']), {s[0] for s in shop.stock[L.CHARACTERS]}, hidden)

    def test_a_name_read_two_ways_does_not_hide_the_end(self):
        names = ['甲一', '乙二', '丙三', '丁四', '戊五']
        page = lambda n: [L.Card(name, 0, 0) for name in (*names, ('春玦戟', '春块戟')[n % 2])]
        todo, scrolls = Pass(L.WEAPONS, True), 0
        todo.scrolled([L.Card(name, 0, 0) for name in ('子', '丑', '寅', *names[:3])])
        while not todo.at_end(page(scrolls)) and scrolls < 20:
            todo.scrolled(page(scrolls))
            scrolls += 1
        self.assertEqual(scrolls, 2)

    def test_empty_list(self):
        shop, errand = Shop({}, 100), Errand((L.WEAPONS,))
        self.assertEqual(go(shop, errand), 'finish')
        self.assertEqual(errand.found, {'weapons': {}})

    def test_dead_scroll_is_not_a_complete_list(self):
        shop, errand = Shop(stock(20, 0), 100), Errand((L.CHARACTERS,))
        do = shop.do
        shop.do = lambda step, spot: None if step == 'scroll' else do(step, spot)
        self.assertEqual(go(shop, errand), 'stop')
        self.assertIn('滚动', errand.problem)

    def test_stops_when_clicks_do_nothing(self):
        for dead in ('filter', 'card', 'tab'):
            shop, errand = Shop(stock(5, 5), 100), Errand((L.CHARACTERS,))
            do = shop.do
            shop.do = lambda step, spot, do=do, dead=dead, shop=shop: shop.log.append(step) if step == dead else do(step, spot)
            self.assertEqual(go(shop, errand), 'stop')
            self.assertLess(shop.log.count(dead), 12)

    def test_text_as_the_game_shows_it(self):
        img = np.full((720, 1280, 3), 40, np.uint8)
        dim = img.copy()
        img[215:235, 440:560] = 255
        words = [item('购买', 0.262, 0.25), item('密函：煜明', 0.37, 0.319), item('持有数：0煜明VI？', 0.397, 0.357)]
        words += [item('兑换数量1/1234', 0.499, 0.545), item('+10', 0.723, 0.601), item('10', 0.5, 0.66), item('10', 0.362, 0.47)]
        words += [item('取消', 0.397, 0.726), item('购买', 0.6, 0.726)]
        offer = L.read_offer(Screen(img, words))
        self.assertEqual((offer.name, offer.held, offer.level, offer.count, offer.most, offer.cost), ('煜明', 0, 6, 1, 1234, 10))
        self.assertEqual(offer.buy, (0.6, 0.726))
        self.assertEqual(L.level_in('持有数：0辉珀刃0?'), 0)
        self.assertIsNone(L.level_in('持有数：0辉珀刃?'))
        self.assertIsNone(L.read_offer(Screen(dim, words)))

        def again(facts, amount):
            return L.read_offer(Screen(img, words), lambda region: {L.COUNT: amount}.get(region, facts))

        self.assertEqual((again('持有数：0煜明VI', '兑换数量1/1234').held, again('持有数：0煜明', '兑换数量1/1234').level), (0, 6))
        self.assertEqual(again('持有数：0煜明V？', '').level, 6)
        self.assertIsNone(again('持有数：8煜明VI', '').held)
        self.assertIsNone(again('', '').held)
        # 缝被读成 1 的只有连名称一起放大的那次
        texts = {L.FACTS: '持有数：01煜明VI', L.COUNT: '兑换数量1/1234'}
        self.assertEqual(L.read_offer(Screen(img, words), lambda region: texts.get(region, '持有数：0')).held, 0)
        for amount in ('', '兑换数量11/1234', '兑换数量1/234'):
            self.assertIsNone(again('持有数：0煜明VI', amount).count)
        for amount, want in (('兑换数量11/4', None), ('兑换数量0/4', None), ('兑换数量 4 / 4', (4, 4)), ('兑换数量A1/1234', (1, 1234))):
            self.assertEqual(L.amount_in(amount), want)

    def test_ownership(self):
        self.assertIs(L.owned_in('持有数：0', '持有数：0'), False)
        self.assertIs(L.owned_in('持有数：0', '持有数：0慧谋的攻守0'), True)
        self.assertIsNone(L.owned_in('持有数：0', ''))
        self.assertEqual([L.level_in(t) for t in ('持有数：0耶尔与奥利弗0？', '持有数：0希冀的丰稔II？', '持有数：0')], [0, 2, None])

    def test_held_needs_two_reads_and_no_contradiction(self):
        self.assertEqual([L.agreed(*r) for r in ((None, 0, 0), (3, 3, 3), (0, None, 0))], [0, 3, 0])
        self.assertEqual([L.agreed(*r) for r in ((1, 12, 12), (None, None, 4), (None, None, None))], [None] * 3)

    def test_the_icon_decides_the_level(self):
        words = [
            item('密函：甲乙', 0.37, 0.319),
            item('持有数：0甲乙I？', 0.4, 0.357),
            item('兑换数量1/9', 0.5, 0.545),
            item('取消', 0.397, 0.726),
        ]
        img = np.full((720, 1280, 3), 255, np.uint8)

        def read(text, icon):
            words[1] = item(text, 0.4, 0.357)
            offer = L.read_offer(Screen(img, words), icon=lambda: icon)
            return offer.owned, offer.level

        self.assertEqual(read('持有数：0甲乙I？', 2), (True, 2))
        self.assertEqual(read('持有数：0甲乙III？', None), (True, 3))
        self.assertEqual(read('持有数：0甲乙I？', None), (True, None))
        self.assertEqual(read('持有数：0', None), (False, None))
        # 有等级图标却没读到名称，不能当作未拥有
        self.assertEqual(read('持有数：0', 5), (None, 5))

    def test_names_read_differently_are_one_item(self):
        full = ['春玦载', '红叶一滴', '赤羽之长弓', '赤羽之长歌', '孤子的缚锁']
        self.assertEqual(extra(full, ['春玦戟', '红叶滴', '赤羽之长歌']), ['赤羽之长弓', '孤子的缚锁'])
        todo = Pass(L.WEAPONS, True, read=True)

        def page(*names):
            return [L.Card(n, 0.1 * i, 0.4) for i, n in enumerate(names)]

        first = page('幽鲨眼', '春玦戟', '红叶滴', '凋零')
        todo.opened.update({0, 1, 2, 3})
        todo.scrolled(first)
        moved = page('红叶一滴', '凋零', '剥离')
        self.assertEqual(todo.pick(moved).name, '剥离')
        todo.scrolled(moved)
        self.assertEqual(todo.names, ['幽鲨眼', '春玦戟', '红叶滴', '凋零', '剥离'])

    def test_name_in_pieces(self):
        img = np.zeros((720, 1280, 3), np.uint8)
        words = [item('密函：红叶', 0.434, 0.693), item('滴', 0.471, 0.694), item('10', 0.452, 0.735), item('密函：凋零', 0.552, 0.693)]
        self.assertEqual([c.name for c in L.cards(Screen(img, words))], ['', '', '', '红叶滴', '凋零'])
        self.assertTrue(L.same('红叶滴', '红叶一滴'))
        self.assertFalse(L.same('煜明', '黎明'))


class BuyTest(unittest.TestCase):
    def buy(self, shop, limits, late=0, names=(), rehearse=False):
        errand = Errand(BOTH, limits, names, rehearse)
        self.end = go(shop, errand, late=late)
        return errand

    def test_tops_up_within_the_budget(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 5, 3, False], ['乙乙', 2, 0, False], ['丙丙', 6, 9, False], ['丁丁', 6, 0, True]]}, 12347)
        errand = self.buy(shop, Limits(stock=20, spend=300))
        self.assertEqual(self.end, 'finish')
        # 等级高的先补，剩下的线索给下一个
        self.assertEqual(sorted(shop.paid), [('丙丙', 11), ('乙乙', 2), ('甲甲', 17)])
        self.assertEqual((errand.spent, shop.clues, errand.clues), (300, 12047, 12040))
        self.assertEqual({b[1]: b[3] for b in errand.bought}, {'丙丙': 20, '甲甲': 20, '乙乙': 2})
        self.assertEqual(errand.progress(), [(30, 30, '张')])

    def test_exact_count_when_the_screen_is_late(self):
        for late in range(7):
            for stock in (1, 5, 7, 11, 12, 20, 27, 40, 99):
                with self.subTest(late=late, stock=stock):
                    shop = Shop({L.CHARACTERS: [['甲甲', 1, 0, False]]}, 9990)
                    self.buy(shop, Limits(stock, 9999), late=late)
                    self.assertEqual((self.end, shop.paid), ('finish', [('甲甲', stock)]))

    def test_a_late_window_is_not_clicked_like_the_list(self):
        shop, errand = Shop(stock(20, 0), 999), Errand((L.CHARACTERS,))
        self.assertEqual(go(shop, errand, late=6), 'finish')
        self.assertEqual(shop.stray, [])
        # 再慢也只会多点到没有按钮的地方
        for y in range(235, 801):
            x, at = L.safe_spot(L.Card('甲', 0.6, y / 1000))
            self.assertTrue(y / 1000 - 0.141 < at <= y / 1000)
            self.assertFalse(any(a <= at <= b for a, b in L.DANGER), y)

    def test_an_order_does_not_outlive_its_window(self):
        shop = Shop({L.WEAPONS: [['甲乙丙丁戊', 1, 0, False], ['赤羽之长歌', 1, 0, False]]}, 999)
        errand = Errand(BOTH, Limits(5, 200), ('甲乙丙丁戊', '赤羽之长弓'), False)
        do = shop.do

        def closed(step, spot):
            do(step, spot)
            if step == 'read':
                shop.open = None

        shop.do = closed
        self.assertEqual((go(shop, errand), shop.paid), ('finish', []))
        self.assertEqual((errand.skipped, errand.unsure), ([('甲乙丙丁戊', '未购买：购买窗口意外关闭')], True))

    def test_a_window_left_open_is_closed_first(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 1, 0, False]]}, 999)
        shop.open = shop.stock[L.CHARACTERS][0]
        self.buy(shop, Limits(5, 200))
        self.assertEqual((self.end, shop.log[0], shop.paid), ('finish', 'close', [('甲甲', 5)]))

    def test_one_frame_without_the_window_changes_nothing(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 6, 0, False]], L.WEAPONS: [['乙乙', 1, 0, False]]}, 999)
        errand = Errand(BOTH, Limits(18, 360), rehearse=False)
        screen = shop.screen

        def flawed():
            if shop.open and shop.count == 11:
                opened, shop.open = shop.open, None
                scr, shop.open = screen(), opened
                shop.log.append('flaw')
                if shop.log.count('flaw') < 3:
                    return scr
            return screen()

        shop.screen = flawed
        self.assertEqual(go(shop, errand), 'finish')
        self.assertIn('flaw', shop.log)
        self.assertEqual(shop.paid, [('甲甲', 18), ('乙乙', 18)])
        self.assertEqual([b[:3] for b in errand.bought], [('characters', '甲甲', 18), ('weapons', '乙乙', 18)])
        self.assertEqual(shop.stray, [])

    def test_rehearsal_promises_no_more_than_buying_would(self):
        for clues, limits in ((100, Limits(10, 200)), (150, Limits(5, 200, 100)), (999, Limits(5, 70))):
            done = []
            for rehearse in (True, False):
                shop = Shop({L.CHARACTERS: [['甲甲', 6, 0, False], ['乙乙', 1, 0, False]]}, clues)
                errand = Errand((L.CHARACTERS,), limits, ('甲甲', '乙乙'), rehearse)
                self.assertEqual(go(shop, errand), 'finish')
                done.append([b[:3] for b in (errand.rehearsed if rehearse else errand.bought)])
            self.assertEqual(done[0], done[1])

    def test_a_lost_count_click_is_sent_again(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 1, 0, False]]}, 9990)
        do, lost = shop.do, []

        def once(step, spot):
            if step == 'count' and not lost:
                lost.append(spot)
            else:
                do(step, spot)

        shop.do = once
        self.buy(shop, Limits(12, 9999))
        self.assertEqual((self.end, shop.paid), ('finish', [('甲甲', 12)]))

    def test_plus_ten_refused_near_the_most(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 1, 0, False]]}, 185)
        do = shop.do

        def refuse(step, spot):
            if step != 'count' or spot != L.STEPS[10] or shop.count + 10 <= shop.clues // 10:
                do(step, spot)

        shop.do = refuse
        self.buy(shop, Limits(18, 9999))
        self.assertEqual((self.end, shop.paid), ('finish', [('甲甲', 18)]))

    def test_rehearsal_never_pays(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 5, 3, False], ['乙乙', 2, 0, False], ['丙丙', 6, 9, False]]}, 12347)
        errand = self.buy(shop, Limits(20, 300), rehearse=True)
        self.assertEqual((self.end, shop.paid, shop.clues), ('finish', [], 12347))
        self.assertNotIn('pay', shop.log)
        self.assertEqual({o[1]: o[2] for o in errand.rehearsed}, {'丙丙': 11, '甲甲': 17, '乙乙': 2})
        self.assertEqual(errand.progress(), [(30, 30, '张')])

    def test_other_currency_is_never_paid(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 1, 0, False]]}, 999)
        shop.extra = [item('月石晶胚', 0.45, 0.66)]
        self.buy(shop, Limits(5, 200))
        self.assertEqual((self.end, shop.paid), ('waiting', []))

    def test_similar_names_are_not_mixed_up(self):
        for order in (('赤羽之长歌', '赤羽之长弓'), ('赤羽之长弓', '赤羽之长歌')):
            shop = Shop({L.WEAPONS: [[n, 1, 0, False] for n in order]}, 999)
            errand = self.buy(shop, Limits(3, 200), names=('赤羽之长弓',))
            self.assertEqual((self.end, shop.paid, errand.unfound), ('finish', [('赤羽之长弓', 3)], []))

    def test_keeps_the_reserve(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 1, 0, False], ['乙乙', 1, 0, False]]}, 155)
        self.buy(shop, Limits(stock=20, spend=9999, reserve=100))
        self.assertEqual(shop.clues, 105)

    def test_no_clues(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 1, 0, False]]}, 5)
        self.buy(shop, Limits(20, 200))
        self.assertEqual((self.end, shop.paid), ('finish', []))

    def test_named_only_and_in_order(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 5, 0, False], ['乙乙', 2, 0, False]], L.WEAPONS: [['丙丙', 0, 0, False]]}, 999)
        errand = self.buy(shop, Limits(5, 70), names=('丙丙', '乙乙', '没有'))
        self.assertEqual((self.end, shop.paid, errand.unfound), ('finish', [('丙丙', 5), ('乙乙', 2)], ['没有']))
        self.assertLess(shop.log.count('card'), 6)

    def test_unreadable_count_is_never_bought(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 1, 0, False]]}, 999)
        shop.misread['held'] = ''
        self.buy(shop, Limits(20, 200))
        self.assertEqual((self.end, shop.paid), ('finish', []))
        # 指定名称时不读清单，直接打开购买窗口
        errand = self.buy(shop, Limits(20, 200), names=('甲甲',))
        self.assertEqual((self.end, shop.paid, errand.held, errand.unsure), ('finish', [], {'甲甲': None}, True))

    def test_wrong_price_is_not_paid(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 1, 0, False]]}, 999)
        shop.misread['cost'] = 30
        self.buy(shop, Limits(20, 200))
        self.assertEqual((self.end, shop.paid), ('waiting', []))

    def test_stops_when_the_numbers_do_not_add_up(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 1, 0, False], ['乙乙', 1, 0, False]]}, 9990)
        do = shop.do

        def short(step, spot):
            do(step, spot)
            if step == 'pay':
                shop.stock[L.CHARACTERS][0][2] -= 1

        shop.do = short
        errand = self.buy(shop, Limits(20, 9999))
        self.assertEqual((self.end, len(shop.paid)), ('stop', 1))
        self.assertIn('甲甲', errand.problem)

    def test_a_letter_that_is_gone_after_paying_ends_the_job(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 1, 0, False], ['乙乙', 1, 0, False]]}, 9990)
        do = shop.do

        def gone(step, spot):
            do(step, spot)
            if step == 'pay':
                shop.stock[L.CHARACTERS].pop(0)

        shop.do = gone
        errand = self.buy(shop, Limits(20, 9999))
        self.assertEqual((self.end, shop.paid, errand.bought), ('stop', [('甲甲', 20)], []))
        self.assertIn('「甲甲」后未能重新找到', errand.problem)

    def test_a_count_that_keeps_jumping_past_the_target_ends_the_job(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 1, 0, False]]}, 9990)
        do = shop.do

        def past(step, spot):
            before = shop.count
            do(step, spot)
            if step == 'count' and shop.count == 5:
                shop.count = 6 if before < 5 else 4

        shop.do = past
        errand = self.buy(shop, Limits(5, 9999))
        self.assertEqual((self.end, shop.paid), ('stop', []))
        self.assertIn('无法将「甲甲」的兑换数量调整为 5', errand.problem)
        self.assertLess(shop.log.count('count'), 60)

    def test_waits_for_a_purchase_that_does_not_show(self):
        shop = Shop({L.CHARACTERS: [['甲甲', 1, 0, False]]}, 9990)
        do = shop.do

        def lost(step, spot):
            if step == 'pay':
                shop.paid.append('点了')
                shop.open = None
            else:
                do(step, spot)

        shop.do = lost
        self.buy(shop, Limits(20, 9999))
        self.assertEqual((self.end, shop.paid), ('waiting', ['点了']))


class PlanTest(unittest.TestCase):
    def test_quantity(self):
        limits = Limits(stock=20, spend=200, reserve=50)
        self.assertEqual(quantity(3, 1000, 0, limits), 17)
        self.assertEqual(quantity(3, 1000, 150, limits), 5)
        self.assertEqual(quantity(3, 8, 0, limits), 3)
        self.assertEqual(quantity(25, 1000, 0, limits), 0)
        self.assertEqual(quantity(None, 1000, 0, limits), 0)
        self.assertEqual(quantity(3, None, 0, limits), 0)

    def test_finished_ones_are_not_bought(self):
        def item(finished, owned, level):
            return {'finished': finished, 'owned': owned, 'level': level, 'letters': 0}

        found = {
            'characters': {
                '煜明': item(True, True, None),
                '止流': item(False, True, 2),
                '幻景': item(False, True, 6),
                '苏乙': item(False, False, None),
                # 有没有拥有没读出来的，不能当成没有
                '卡嘉': item(False, None, None),
            }
        }
        orders = [Order('characters', name, 2) for name in ('苏乙', '幻景', '止流', '卡嘉')]
        self.assertEqual(plan(found, Limits(2, 100), 500), orders)
        self.assertEqual(plan(found, Limits(2, 100), 500, ['characters']), orders[:1])

    def test_letters_of_the_unfinished_are_used_first(self):
        items = {'煜明': {'finished': True}, '止流': {'finished': False}}
        used = sorted(['煜明', '', '止流', '苏乙'], key=lambda n: rank(n, items))
        self.assertEqual(used, ['止流', '', '苏乙', '煜明'])

    def test_center_is_in_the_list(self):
        self.assertTrue(L.LIST[0] < CENTER[1] < L.LIST[1])


class StoreTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, 'config', 'inventory.json')

    def test_keeps_other_parts(self):
        Store(self.path, lambda: 100).put('characters', items={'煜明': {'letters': 0}})
        store = Store(self.path, lambda: 200)
        store.put('clues', at_least=80)
        store.bought('characters', '煜明', 5, 50, 5, 30)
        again = Store(self.path)
        self.assertEqual(again.data['characters'], {'read_at': 100, 'items': {'煜明': {'letters': 5}}})
        self.assertEqual(again.data['bought'][0]['count'], 5)
        self.assertEqual(again.data['clues']['at_least'], 30)

    def test_a_started_weapon_uses_up_the_shared_material(self):
        def recipe(name, *costs):
            return {'name': name, 'plans': 1, 'owned': 0, 'ready': True, 'costs': [dict(zip(('have', 'need', 'name'), c)) for c in costs]}

        store = Store(self.path)
        both = [recipe('三角缪斯', (2, 2, '爆弹'), (1, 1, '枪管')), recipe('未来之鸽', (2, 2, '爆弹'), (1, 1, '枪管'))]
        store.put('weapon_recipes', items=[*both, recipe('孤雏的羽迹', (None, None, '爆弹'), (2, 2, None))])
        store.making('weapon_recipes', '三角缪斯')
        made, other, unread = Store(self.path).items('weapon_recipes')
        self.assertEqual((made['making'], made['ready'], made['plans']), (True, None, 0))
        self.assertEqual((other['ready'], [c['have'] for c in other['costs']]), (False, [0, 1]))
        self.assertEqual((unread['ready'], unread['costs'][0]['have']), (True, None))

    def test_several_batches_use_up_the_material_several_times(self):
        def recipe(name, owned, *costs):
            costs = [dict(zip(('have', 'need', 'name'), c)) for c in costs]
            return {'name': name, 'plans': 'unlimited', 'owned': owned, 'ready': True, 'costs': costs}

        store, section = Store(self.path), 'material_recipes'
        store.put(section, items=[recipe('爆弹', 0, (50, 4, '金砂')), recipe('利刃药剂', 0, (50, 4, '金砂')), recipe('金砂', 50)])
        store.making(section, '爆弹', 3)
        made, other, sand = Store(self.path).items(section)
        self.assertEqual((made['making'], made['ready'], made['plans']), (True, None, 'unlimited'))
        self.assertEqual((other['costs'][0]['have'], other['ready'], sand['owned']), (38, True, 38))

    def test_the_sixth_source_is_not_always_the_last(self):
        store = Store(self.path)
        store.put('characters', items={'煜明': {'owned': True, 'level': 5, 'finished': False, 'letters': 0}})
        store.grown('煜明', 6)
        offer = Store(self.path).items('characters')['煜明']
        self.assertEqual((offer['level'], offer['finished']), (6, False))

    def test_a_file_in_use_is_written_a_moment_later(self):
        real, failures = os.replace, [PermissionError(), PermissionError()]

        def replace(*paths):
            if failures:
                raise failures.pop()
            real(*paths)

        with patch('os.replace', replace):
            Store(self.path).put('clues', at_least=80)
            self.assertEqual(Store(self.path).data['clues']['at_least'], 80)
            failures += [PermissionError(), PermissionError()]
            publish(Store(self.path))
        self.assertTrue(os.path.exists(os.path.join(os.path.dirname(self.path), PAGE)))

    def test_unreadable_file_is_set_aside(self):
        os.makedirs(os.path.dirname(self.path))
        for text in ('{', json.dumps({'version': 99, 'bought': [1]})):
            with open(self.path, 'w') as f:
                f.write(text)
            store = Store(self.path)
            self.assertEqual(store.items('characters'), {})
            store.put('clues', at_least=80)
            with open(self.path + '.old') as f:
                self.assertEqual(f.read(), text)
            os.remove(self.path + '.old')


if __name__ == '__main__':
    unittest.main()
