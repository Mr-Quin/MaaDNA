import os
import sys
import tempfile
import unittest
import zlib

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.device.base import Screen  # noqa: E402
from src.inventory import roster as R  # noqa: E402
from src.inventory import wedges as W  # noqa: E402
from src.inventory.collection import Collection  # noqa: E402
from src.inventory.gallery import Gallery  # noqa: E402
from src.inventory.grid import Walk, alike, read_lines  # noqa: E402
from src.inventory.store import Store  # noqa: E402
from tests.test_inventory import Clock, item  # noqa: E402

# BGR
INKS = {'金': (183, 210, 218), '紫': (194, 159, 197), '蓝': (205, 195, 180), '绿': (199, 207, 183), '白': (189, 187, 186)}


class List:
    """假的格子列表：滚动、滚到底时停住，都和游戏里一样。"""

    grid = None

    def __init__(self, jump=None):
        self.at, self.jump, self.log, self.dead_rolls = 0, jump or self.grid.jump, [], 0

    def names(self):
        raise NotImplementedError

    def cells(self):
        """[(第几个, x, y)]，只有画面上看得到的。"""
        g, top = self.grid, self.at
        spots = [(n, g.at(n % g.columns), g.first + (n // g.columns - top) * g.pitch) for n in range(len(self.names()))]
        return [(n, x, y) for n, x, y in spots if g.names[0] + 0.001 < y < g.names[1] - 0.001]

    def scroll(self, down):
        if self.dead_rolls:
            self.dead_rolls -= 1
            return
        self.at = min(self.at + self.jump, self.grid.end(len(self.names()))) if down else max(0, self.at - 40)

    def sealed(self, img, items):
        # 文字不画出来，但读过的画面按像素认，文字变了像素也要变
        img[-1, :4] = np.frombuffer(zlib.crc32(repr(items).encode()).to_bytes(4, 'little') * 3, np.uint8).reshape(4, 3)
        return Screen(img, items)


def wedge(n, color='金', held=2, name=None, ways=('夜航手册 Lv.70',), kind='角色，雷属性'):
    name = name or f'{chr(0x4E10 + n * 3)}之{chr(0x5E10 + 7 * n)}{chr(0x7E10 + n)}·{chr(0x6E10 + 5 * n)}'
    return {'name': name, 'color': color, 'held': held, 'kind': kind, 'stat': f'攻击+{n}%', 'ways': list(ways)}


class Book(List):
    """假的「魔之楔图鉴」。tabs 是 {分类: (已收集, [魔之楔])}。"""

    grid = W.GRID

    def __init__(self, tabs, **k):
        super().__init__(**k)
        self.tabs, self.tab, self.shown = tabs, next(iter(tabs)), 0
        # 点了没反应的次数；labels 是列表里读错的名称
        self.deaf, self.labels, self.off, self.bought = 0, {}, 0, 0
        # 再放大也读不出持有数的有哪些
        self.unread = ()

    def names(self):
        return [w['name'].split('之', 1)[1] for w in self.tabs[self.tab][1]]

    def screen(self):
        img = np.full((720, 1280, 3), 20, np.uint8)
        collected, wedges = self.tabs[self.tab]
        items = [item('魔之楔图鉴', 0.448, 0.133), item('魔之楔任务', 0.57, 0.133), item('近战同律武器', 0.646, W.TAB_Y)]
        for tab, (x, dark) in W.TABS.items():
            level = dark * (2 if tab == self.tab else 1)
            img[round(0.19 * 720) : round(0.222 * 720), round((x - 0.055) * 1280) : round((x + 0.055) * 1280)] = round(level)
        for n, x, y in self.cells():
            items.append(item(self.labels.get(n, self.names()[n]), x, y))
        items.append(item(f'此分类已收集 {collected}/{len(wedges)}', 0.62, 0.78))
        self.detail(img, items, wedges[self.shown])
        return self.sealed(img, items)

    def detail(self, img, items, w):
        x0, y0, _, y1 = W.TITLE
        ink = img[round(y0 * 720) + 5 : round(y1 * 720) - 5, round(x0 * 1280) + 5 : round(x0 * 1280) + 105]
        # 每个字的笔画都不同
        ink[np.random.default_rng(zlib.crc32(repr(w).encode())).random(ink.shape[:2]) < 0.4] = INKS[w['color']]
        items += [
            item(w['name'], 0.752, 0.272),
            item(f'持有数：{"" if self.shown in self.unread else w["held"]}', 0.728, 0.308),
            item('+5/5', 0.872, 0.366),
        ]
        items += [item('耐受值/趋向40D', 0.745, 0.365), item(f'√{w["stat"]}', 0.735, 0.394)]
        items += [item(f'适用类型：{w["kind"]}', 0.761, 0.45), item('获取途径', 0.726, 0.49)]
        y = 0.49
        for way in w['ways']:
            y += 0.045
            for part in way.split('|'):
                items.append(item(part, 0.75, y))
                y += 0.024 if '|' in way else 0

    def click(self, x, y):
        if x > 0.69 and 0.25 < y < 0.76:
            self.bought += 1
        elif tab := next((t for t, (tx, _) in W.TABS.items() if abs(tx - x) < 0.01 and abs(y - W.TAB_Y) < 0.01), None):
            self.tab, self.at, self.shown = tab, 0, 0
        elif self.deaf:
            self.deaf -= 1
        else:
            hit = [n for n, cx, cy in self.cells() if abs(cx - x) < 0.02 and abs(cy - W.ICON_UP - y) < 0.03]
            self.shown = hit[0] + self.off if hit else self.shown
            self.off = 0


class Hall(List):
    """假的「陈列室」。kinds 是 {种类: (已拥有, [(名称, 等级)])}。"""

    grid = R.GRID

    def __init__(self, kinds, **k):
        super().__init__(**k)
        self.kinds, self.kind = kinds, None

    def names(self):
        return [name for name, _ in self.kinds[self.kind][1]]

    def screen(self):
        img = np.full((720, 1280, 3), 20, np.uint8)
        if not self.kind:
            spots = [(0.698, 0.78), (0.65, 0.33), (0.813, 0.36), *R.KINDS.values()]
            return self.sealed(img, [item(t, x, y) for t, (x, y) in zip(('物件', '敌人', '读物', *R.KINDS), spots)])
        owned, entries = self.kinds[self.kind]
        items = [item(f'{self.kind}Q', 0.086, 0.025), item(f'{owned}/{len(entries)}', 0.11, 0.923), item('New', 0.234, 0.456)]
        for n, x, y in self.cells():
            items.append(item(entries[n][0], x, y))
            numeral(img, round(x * 1280), round((y - R.BADGE_UP) * 720), entries[n][1], self.kind)
        return self.sealed(img, items)

    def click(self, x, y):
        self.kind = next(k for k, spot in R.KINDS.items() if abs(spot[0] - x) < 0.01 and abs(spot[1] - y) < 0.01)
        self.at = 0


def numeral(img, x, y, level, kind=R.CHARACTERS):
    """画一个和游戏里粗细、大小差不多的罗马数字。"""
    # 满级是金色的：角色到六，武器到五
    if level == (6 if kind == '角色' else 5):
        img[y - 10 : y + 10, x - 8 : x + 8] = 190, 230, 250
        return
    if y < 15:
        return
    thick, thin, top, bottom = 185, 115, y - 5, y + 7
    if level == 0:
        cv2.ellipse(img, (x + 1, y + 1), (3, 6), 0, 0, 360, (thick,) * 3, 1, cv2.LINE_AA)
    for dx in {1: (0,), 2: (-2, 2), 3: (-4, 0, 4), 4: (-5,)}.get(level, ()):
        img[top:bottom, x + dx] = thick
    if level in (4, 5):
        x += 3 if level == 4 else 0
        cv2.line(img, (x + 3, top), (x, bottom - 1), (thin,) * 3, 1, cv2.LINE_AA)
        cv2.line(img, (x - 3, top), (x, bottom - 1), (thick,) * 3, 1, cv2.LINE_AA)


def go(page, job, read, most=4000):
    job.now = Clock()
    if job.list:
        job.fresh()
    waits = 0
    for _ in range(most):
        job.now.t += 0.15
        now = read(page.screen())
        found = job.step(now)
        if not found:
            waits += 1
            if waits > 80:
                return 'waiting'
            continue
        waits = 0
        job.take(found[0], now)
        page.log.append(found[0])
        if found[0] in ('scroll', 'top'):
            page.scroll(found[0] == 'scroll')
        elif found[0] in ('cell', 'tab', 'enter'):
            page.click(*found[1])
        elif found[0] == 'back':
            page.kind = None
        elif found[0] in ('finish', 'stop'):
            return found[0]
    return 'endless'


def book(count=57, **k):
    colors = list(INKS)
    first = [wedge(n, colors[n % 5], held=n % 4) for n in range(count)]
    return Book({'角色': (count - 20, first), '近战武器': (3, [wedge(n + 400, held=0) for n in range(12)])}, **k)


class WedgesTest(unittest.TestCase):
    def scan(self, page):
        job = Collection(tuple(page.tabs))
        ended = go(page, job, W.read_page)
        self.assertEqual(page.bought, 0)
        return job, ended

    def check(self, page, job):
        for tab, (collected, wedges) in page.tabs.items():
            total, items = job.done[tab]
            self.assertEqual(total, (collected, len(wedges)))
            told = [(i['name'], i['color'], i['held'], i['stat'], i['seen']) for i in items]
            self.assertEqual(told, [(w['name'], w['color'], w['held'], w['stat'], n < collected) for n, w in enumerate(wedges)])

    def test_every_wedge_is_read_once_in_order(self):
        for count in (21, 30, 57, 100, 347):
            page = book(count)
            job, ended = self.scan(page)
            self.assertEqual((ended, job.problem), ('finish', None))
            self.check(page, job)
            self.assertEqual(page.log.count('cell'), count + 12)

    def test_a_list_left_scrolled_down_goes_back_to_the_top(self):
        # 停在整数行附近时，看上去和顶部一样
        for at in (2.6, 2, W.GRID.jump * 2):
            page = book()
            page.at = at
            job, ended = self.scan(page)
            self.assertEqual(ended, 'finish', job.problem)
            self.check(page, job)
            self.assertEqual(page.log[0], 'top')

    def test_a_dead_scroll_among_names_that_repeat(self):
        for count in range(41, 101, 3):
            for alike_names in (['决断'], ['羽翼·鼓舞·决断', '羽翼·鼓舞·昂扬', '羽翼·鼓舞·迅捷', '羽翼·鼓舞·坚毅']):
                for dead in range(1, 5):
                    wedges = [wedge(n, name=f'甲之{alike_names[n % len(alike_names)]}', held=n) for n in range(count)]
                    page = Book({'角色': (count, wedges)})
                    scroll, rolls = page.scroll, []

                    def fail_once(down, page=page, scroll=scroll, rolls=rolls, dead=dead):
                        rolls.append(down)
                        page.dead_rolls = int(len(rolls) == dead + 1)
                        scroll(down)

                    page.scroll = fail_once
                    job, ended = self.scan(page)
                    # 分不清时可以停下来，不能把看错的当成看完了
                    if ended == 'finish':
                        self.check(page, job)
                    else:
                        self.assertEqual(ended, 'stop')

    def test_dead_clicks_and_scrolls_are_repeated(self):
        page = book()
        page.deaf, page.dead_rolls = 2, 2
        job, ended = self.scan(page)
        self.assertEqual(ended, 'finish', job.problem)
        self.check(page, job)

    def test_nothing_is_clicked_while_the_list_moves(self):
        page, moving = book(), []
        scroll, screen, click, goal = page.scroll, page.screen, page.click, [0]

        def glide(down):
            before = page.at
            scroll(down)
            goal[0], page.at = page.at, before

        def shown():
            page.at += max(-0.12, min(0.12, goal[0] - page.at))
            return screen()

        def noted(x, y):
            before = page.at
            moving.append(abs(goal[0] - before) > 0.001)
            click(x, y)
            # 换分类时直接回到顶部
            goal[0] = goal[0] if page.at == before else page.at

        page.scroll, page.screen, page.click = glide, shown, noted
        job, ended = self.scan(page)
        self.assertEqual((ended, job.problem, any(moving)), ('finish', None, False))
        self.check(page, job)

    def test_a_total_that_changes_halfway_ends_the_scan(self):
        page = book()
        screen, frames = page.screen, []

        def shown():
            frames.append(1)
            scr = screen()
            return Screen(scr.img, [{**i, 't': i['t'].replace('/57', '/51')} for i in scr.items]) if len(frames) > 30 else scr

        page.screen = shown
        job, ended = self.scan(page)
        self.assertEqual((ended, job.problem, job.done), ('stop', '角色分类：总数读取前后不一致', {}))

    def test_a_click_that_lands_on_the_neighbour_is_repeated(self):
        page = book()
        page.off = 1
        job, ended = self.scan(page)
        self.assertEqual(ended, 'finish', job.problem)
        self.check(page, job)

    def test_a_misread_label_gives_way_to_the_title(self):
        page = book()
        page.labels = {5: '完全不同'}
        job, ended = self.scan(page)
        self.assertEqual(ended, 'finish', job.problem)
        self.check(page, job)
        self.assertEqual({label for label, _ in job.doubts}, {'完全不同'})

    def test_it_stops_when_nothing_answers(self):
        page = book()
        page.deaf = 99
        job, ended = self.scan(page)
        self.assertEqual((ended, job.problem), ('stop', '角色分类：点击第 2 个后，说明没有变化'))
        page = book(jump=0.0001)
        job, ended = self.scan(page)
        self.assertEqual((ended, job.problem), ('stop', '角色分类：列表未能滚动'))

    def test_it_stops_when_the_list_is_not_where_it_should_be(self):
        page = book(200, jump=3.4)
        job, ended = self.scan(page)
        self.assertEqual((ended, job.problem), ('stop', '角色分类：翻页后无法与前一页对应'))

    def test_two_scrolls_landing_together(self):
        # 滚动没有反应，再滚一次后两次一起生效
        for late in (0, 3, 9):
            for page in (book(), Book({'角色': (100, [wedge(n, name='甲之决断', held=n) for n in range(100)])})):
                scroll, rolls = page.scroll, []

                def held_back(down, page=page, scroll=scroll, rolls=rolls, late=late):
                    rolls.append(down)
                    if len(rolls) != late + 2:
                        scroll(down)
                    if len(rolls) == late + 3:
                        scroll(down)

                page.scroll = held_back
                job, ended = self.scan(page)
                self.assertEqual(ended, 'finish', job.problem)
                self.check(page, job)

    def test_ways_to_get_one(self):
        ways = ('铸造（可铸造：17）', '密函：海妖之羽翼·鼓舞·追|袭持有数：3', '侵蚀红衫铁卫Lv.75', '夜航手册 LV.70', '重铸回收器概率获取')
        page = Book({'角色': (1, [wedge(1, ways=ways[:4])])})
        found = W.read_page(page.screen()).detail
        self.assertEqual((found.craft, found.letters, found.sources), (17, 3, ('侵蚀红衫铁卫 Lv.75', '夜航手册 Lv.70')))

    def test_a_way_whose_number_was_not_read_is_kept_by_name(self):
        page = Book({'角色': (1, [wedge(1, ways=('铸造（可铸造：', '密函：海妖之羽翼·鼓舞·追|袭持有数：'))])})
        found = W.read_page(page.screen()).detail
        self.assertEqual((found.craft, found.letters, found.sources), (None, None, ('铸造', '密函')))

    def test_an_unread_count_is_read_again_enlarged(self):
        page = Book({'角色': (1, [wedge(1, held='', ways=('密函：甲|持有数：',))])})
        self.assertFalse(W.read_page(page.screen()).detail.whole)
        found = W.read_page(page.screen(), lambda *_: '持有数：19').detail
        self.assertEqual((found.held, found.letters, found.whole), (19, 19, True))

    def test_the_letter_count_is_never_taken_for_the_wedge_count(self):
        page = Book({'角色': (1, [wedge(1, held=0, ways=('密函：甲|持有数：37',))])})
        scr = page.screen()
        for text in ('', '特有数：0'):
            items = [{**i, 't': text} if i['t'] == '持有数：0' else i for i in scr.items]
            found = W.read_page(Screen(scr.img, items)).detail
            self.assertEqual((found.held, found.letters), (None, 37))

    def test_a_line_read_in_two_parts(self):
        scr = Book({'角色': (1, [wedge(1)])}).screen()
        items = [i for i in scr.items if '适用类型' not in i['t'] and '攻击+' not in i['t']]
        items += [
            item('角色，雷属性', 0.79, 0.451),
            item('适用类型：', 0.73, 0.45),
            item('80%', 0.8, 0.393),
            item('触发概率+', 0.74, 0.394),
        ]
        found = W.read_page(Screen(scr.img, items)).detail
        self.assertEqual((found.kind, found.stat), ('角色，雷属性', '触发概率+80%'))

    def test_a_letter_count_alone_on_the_second_line(self):
        page = Book({'角色': (1, [wedge(1, ways=('铸造（可铸造：0）', '密函：换生灵之盛怒 持有数：'))])})
        asked = []
        found = W.read_page(page.screen(), lambda *regions: asked.append(regions) or '有数：0').detail
        self.assertEqual((found.letters, [len(r) for r in asked]), (0, [2]))
        # 说明太长时第二行露不出来
        page = Book({'角色': (1, [wedge(1, ways=('甲乙', '甲乙', '甲乙', '甲乙', '甲乙', '密函：换生灵之盛怒 持有数：'))])})
        self.assertIsNone(W.read_page(page.screen(), lambda *_: '').detail.letters)

    def test_a_few_unread_counts_are_kept_as_unread(self):
        page = book()
        page.unread = (4, 30)
        job, ended = self.scan(page)
        self.assertEqual(ended, 'finish', job.problem)
        held = [i['held'] for i in job.done['角色'][1]]
        self.assertEqual([n for n, count in enumerate(held) if count is None], [4, 30])
        page = book()
        page.unread = range(20)
        self.assertEqual(self.scan(page)[1], 'stop')

    def recheck(self, page, places, old=None, total=None):
        """只看几个。old 是以前读到的内容，不写就和现在的一样。"""
        known = {}
        for tab, (collected, wedges) in page.tabs.items():
            known[tab] = total or (collected, len(wedges)), old or wedges, places.get(tab, ())
        job = Collection(tuple(page.tabs), known=known)
        ended = go(page, job, W.read_page)
        self.assertEqual(page.bought, 0)
        return job, ended

    def test_only_the_wanted_ones_are_opened(self):
        for places in ([0], [3, 36], [36], [1, 2, 25, 40]):
            page = book()
            page.tabs['近战武器'] = (3, page.tabs['近战武器'][1])
            job, ended = self.recheck(page, {'角色': places})
            self.assertEqual((ended, job.problem, job.done), ('finish', None, {}))
            told = {n: (i['name'], i['held']) for n, i in job.partly['角色'].items()}
            wedges = page.tabs['角色'][1]
            self.assertEqual(told, {n: (wedges[n]['name'], wedges[n]['held']) for n in places})
            self.assertEqual((page.log.count('cell'), job.partly['近战武器']), (len(places), {}))

    def test_the_total_of_the_category_before_is_not_a_change(self):
        """换分类以后，总数先是空的，再显示一会儿上一个分类的。"""
        page = book()
        screen, before = page.screen, ['角色', '', 0]

        def late():
            scr = screen()
            told = next(i['t'] for i in scr.items if '已收集' in i['t'])
            if page.tab != before[0]:
                before[2] += 1
                if before[2] <= 2:
                    return Screen(scr.img, [{**i, 't': ['', before[1]][before[2] - 1]} if i['t'] == told else i for i in scr.items])
                before[0] = page.tab
            before[1] = told
            return scr

        page.screen = late
        job, ended = self.recheck(page, {'角色': [3], '近战武器': [5]})
        self.assertEqual((ended, job.problem, job.done), ('finish', None, {}))
        self.assertEqual({tab: list(found) for tab, found in job.partly.items()}, {'角色': [3], '近战武器': [5]})

    def test_a_new_one_means_reading_the_whole_category(self):
        page = book()
        job, ended = self.recheck(page, {'角色': [3]}, total=(36, 57))
        self.assertEqual((ended, job.partly), ('finish', {}))
        self.check(page, job)

    def test_another_one_in_its_place_means_reading_the_whole_category(self):
        for n in (0, 3, 30):
            page = book()
            moved = page.tabs['角色'][1]
            job, ended = self.recheck(page, {'角色': [n]}, old=[*moved[1:], moved[0]])
            self.assertEqual((ended, job.problem, list(job.done)), ('finish', None, ['角色']))
            self.assertEqual([i['name'] for i in job.done['角色'][1]], [w['name'] for w in moved])

    def test_the_wanted_one_may_be_selected_already(self):
        page = book()
        page.shown = 9
        job, ended = self.recheck(page, {'角色': [9, 12]})
        self.assertEqual((ended, job.done, sorted(job.partly['角色'])), ('finish', {}, [9, 12]))

    def test_the_selected_one_may_have_been_read_differently(self):
        """已经选中的点了也不会变。"""
        for changed, whole in (
            ({'stat': None}, False),
            ({'stat': '效果：'}, False),
            ({'kind': None}, False),
            ({'name': '别的之名称'}, True),
        ):
            page = book()
            page.shown = 9
            wedges = page.tabs['角色'][1]
            job, ended = self.recheck(page, {'角色': [9]}, old=[{**w, **(changed if n == 9 else {})} for n, w in enumerate(wedges)])
            self.assertEqual((ended, job.problem, '角色' in job.done), ('finish', None, whole), changed)

    def test_a_neighbour_is_never_taken_for_the_wanted_one(self):
        swords = [
            wedge(n, name=f'蛇之锋芒{a}{b}', held=n + 1) for n, (a, b) in enumerate((a, b) for a in '双单长短重' for b in '刀枪剑弓斧')
        ]
        kinds = [{**wedge(40, name='首之全盛', held=50 + n), 'kind': f'角色，{k}属性'} for n, k in enumerate('火水风雷光暗')]
        for fault in ({'off': -1}, {'off': 1}, {'deaf': 1}, {'deaf': 2}, {'off': -1, 'deaf': 1}):
            for places in ([7, 12], [1, 6, 27], [28], [26, 29]):
                page = Book({'角色': (31, [*swords, *kinds])})
                vars(page).update(fault)
                job, ended = self.recheck(page, {'角色': places})
                self.assertEqual((ended, job.problem), ('finish', None))
                wedges = page.tabs['角色'][1]
                read = job.partly.get('角色') or dict(enumerate(job.done['角色'][1]))
                self.assertEqual({n: read[n]['held'] for n in places}, {n: wedges[n]['held'] for n in places}, fault)

    def test_what_was_not_read_stays_as_it_was(self):
        page = book()
        page.unread = (4,)
        old = [{**w, 'held': 0, 'cap': 5, 'craft': 3} for w in page.tabs['角色'][1]]
        job, ended = self.recheck(page, {'角色': [4, 6]}, old=old)
        self.assertEqual((ended, [job.partly['角色'][n]['held'] for n in (4, 6)]), ('finish', [0, page.tabs['角色'][1][6]['held']]))
        self.assertEqual((job.partly['角色'][4]['craft'], job.partly['角色'][6]['craft']), (3, None))

    def test_the_description_already_open_is_not_the_one_asked_for(self):
        """短名称都一样时，只有说明变了才知道点到了。"""
        wedges = [wedge(n, name=f'{chr(0x4E10 + n)}之决断', held=n + 1) for n in range(30)]
        page = Book({'角色': (30, wedges), '近战武器': (30, [{**w, 'held': w['held'] + 50} for w in wedges])})
        page.deaf = 1
        job, ended = self.recheck(page, {'角色': [7], '近战武器': [7]})
        self.assertEqual((ended, job.done), ('finish', {}))
        self.assertEqual([job.partly[tab][7]['held'] for tab in page.tabs], [8, 58])

    def test_a_description_without_a_name_or_a_kind_is_not_there_yet(self):
        scr = Book({'角色': (1, [wedge(1, name='甲之决断')])}).screen()
        for missing in ('甲之决断', '适用类型：角色，雷属性'):
            page = W.read_page(Screen(scr.img, [i for i in scr.items if i['t'] != missing]))
            self.assertEqual((page.total, page.detail), ((1, 1), None))

    def test_other_screens(self):
        self.assertIsNone(W.read_page(Screen(np.zeros((720, 1280, 3), np.uint8), [item('铸造', 0.07, 0.02)])))


def hall():
    levels = [0, 1, 2, 3, 4, 5, 6]
    people = [(f'{chr(0x4E10 + 9 * n)}{chr(0x5E10 + 3 * n)}', levels[n % 7] if n < 26 else 0) for n in range(31)]
    blades = [(f'{chr(0x6E10 + 9 * n)}的{chr(0x7E10 + 3 * n)}', levels[n % 6]) for n in range(32)]
    return Hall({'角色': (26, people), '近战武器': (19, blades), '远程武器': (2, blades[:7])})


class RosterTest(unittest.TestCase):
    def test_everyone_is_listed_with_their_level(self):
        page, job = hall(), Gallery()
        self.assertEqual(go(page, job, R.read_page), 'finish', job.problem)
        for kind, (owned, entries) in page.kinds.items():
            total, items = job.done[kind]
            self.assertEqual(total, (owned, len(entries)))
            self.assertEqual([(i['name'], i['level'], i['owned']) for i in items], [(*entry, n < owned) for n, entry in enumerate(entries)])

    def test_dead_scrolls(self):
        page, job = hall(), Gallery()
        page.dead_rolls = 2
        self.assertEqual(go(page, job, R.read_page), 'finish', job.problem)
        page, job = hall(), Gallery()
        page.jump = 0.0001
        self.assertEqual((go(page, job, R.read_page), job.problem), ('stop', '角色：列表未能滚动'))

    def test_a_name_that_is_never_read_ends_the_scan(self):
        page, job = hall(), Gallery()
        page.kinds['角色'][1][13] = ('', 3)
        self.assertEqual((go(page, job, R.read_page), job.problem, job.done), ('stop', '角色：1 个名称未能读取', {}))

    def test_two_scrolls_landing_together(self):
        page, job = hall(), Gallery()
        scroll, rolls = page.scroll, []

        def twice(down):
            rolls.append(down)
            scroll(down)
            if len(rolls) == 2:
                scroll(down)

        page.scroll = twice
        self.assertEqual(go(page, job, R.read_page), 'finish', job.problem)
        self.assertEqual(rolls.count(False), 2 + len(page.kinds) - 1)
        for kind, (_, entries) in page.kinds.items():
            self.assertEqual([(i['name'], i['level']) for i in job.done[kind][1]], entries)

    def test_a_misread_name_is_replaced_only_by_a_known_one(self):
        page = Hall({'角色': (4, [('红叶一一液', 0), ('苏乙', 0), ('刻舟', 0), ('希尔妲', 0)])})
        page.kind = '角色'
        again = iter(['红叶一滴', '苏', '希尔姐'])
        lines = R.read_page(page.screen(), lambda region: next(again), {'红叶一滴', '刻舟'}).lines
        self.assertEqual(lines[0].names[:4], ('红叶一滴', '苏乙', '刻舟', '希尔妲'))


class GridTest(unittest.TestCase):
    def test_labels_on_two_lines_belong_to_one_cell(self):
        y = W.GRID.first
        items = [item(f'字{n}', W.GRID.at(n), y) for n in range(1, 10)]
        items += [item('决断', W.GRID.at(0), y + 0.001), item('羽翼·鼓舞·', W.GRID.at(0), y - 0.019), item('D', 0.4, y + 0.08)]
        lines = read_lines(items, W.GRID)
        self.assertEqual((len(lines), lines[0].names[0], lines[0].names[9]), (1, '羽翼·鼓舞·决断', '字9'))

    def test_names_that_repeat_do_not_move_the_place(self):
        """整行都同名时只能靠滚动的距离来认。"""
        page = Book({'角色': (60, [wedge(n, name='不死鸟之决断') for n in range(60)])})
        walk = Walk(W.GRID, 60)
        for above in (0, W.GRID.jump, 2 * W.GRID.jump):
            page.at = min(above, W.GRID.end(60))
            self.assertIsNotNone(walk.locate(W.read_page(page.screen()).lines))
            self.assertAlmostEqual(walk.above, page.at, 1)
            walk.scrolled()

    def test_alike(self):
        self.assertTrue(alike('只灼·昂扬', '炽灼·昂扬'))
        self.assertFalse(alike('决断', '昂扬'))
        self.assertFalse(alike('', '昂扬'))


class StoreTest(unittest.TestCase):
    def test_one_tab_at_a_time(self):
        with tempfile.TemporaryDirectory() as folder:
            clock = Clock()
            clock.t = 100
            store = Store(os.path.join(folder, 'inventory.json'), clock)
            store.put_part('wedges', 'tab', '角色', (1, 2), [{'tab': '角色', 'name': '甲'}, {'tab': '角色', 'name': '乙'}])
            clock.t = 200
            store.put_part('wedges', 'tab', '近战武器', (0, 1), [{'tab': '近战武器', 'name': '丙'}])
            clock.t = 300
            store.put_part('wedges', 'tab', '近战武器', (1, 1), [{'tab': '近战武器', 'name': '丁'}])
            saved = Store(store.path).data['wedges']
        self.assertEqual([i['name'] for i in saved['items']], ['甲', '乙', '丁'])
        self.assertEqual(saved['totals'], {'角色': [1, 2], '近战武器': [1, 1]})
        self.assertEqual((saved['read_at'], saved['read']), (100, {'角色': 100, '近战武器': 300}))

    def test_a_few_items_of_a_tab(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(os.path.join(folder, 'inventory.json'), lambda: 100)
            for tab in ('角色', '近战武器'):
                store.put_part('wedges', 'tab', tab, (1, 2), [{'tab': tab, 'name': '甲', 'held': n} for n in (0, 1)])
            store.now = lambda: 900
            store.put_items('wedges', 'tab', '近战武器', {1: {'tab': '近战武器', 'name': '甲', 'held': 7}})
            saved = Store(store.path).data['wedges']
        self.assertEqual([i['held'] for i in saved['items']], [0, 1, 0, 7])
        self.assertEqual((saved['read_at'], saved['read']['近战武器']), (100, 100))


if __name__ == '__main__':
    unittest.main()
