import os
import sys
import unittest
import zlib

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.device.base import Screen  # noqa: E402
from src.inventory import unlock as U  # noqa: E402
from tests.test_inventory import Clock, item  # noqa: E402

PITCH, FIRST, SHOWN = 0.1, 0.169, 6


class Person:
    def __init__(self, name, pieces, level=0, owned=True):
        self.name, self.pieces, self.level, self.owned = name, pieces, level, owned

    @property
    def marked(self):
        return self.pieces >= 30 and (not self.owned or self.level < 6)


class Loadout:
    """假的「整备」角色页。每个根源和追忆都要 30 个思绪片段。"""

    def __init__(self, *people, tab=U.STATS):
        self.people, self.tab = list(people), tab
        self.at, self.chosen, self.panel = min(3, max(0, len(people) - SHOWN)), 0, None
        # 获得角色后的立绘
        self.portrait = False
        self.log, self.dead, self.read_level, self.late = [], False, True, 0
        # 鼠标停在这一屏的第几个头像上，它后面也有一块亮的底
        self.hover = 2
        # 右边的内容这么多帧以后才显示；滚轮没有反应
        self.blank, self.stuck = 0, False

    @property
    def person(self):
        return self.people[self.chosen]

    def screen(self):
        img, items, p = np.full((720, 1280, 3), 60, np.uint8), [], self.person
        if self.portrait:
            items = [item(p.name[:1], 0.142, 0.412), item('试新羽', 0.148, 0.471), item('派回', 0.977, 0.969), item('ESC', 0.953, 0.972)]
        elif self.panel:
            title, open_ = f'第{U.NUMERALS[self.panel - 1]}根源', self.panel <= p.level
            items = [
                item(title, 0.866, 0.122),
                item('已解锁' if open_ else '解锁' if self.panel == p.level + 1 else '前置未解锁', 0.866, 0.952),
            ]
            if self.panel == 7:
                items += [item('1/1', 0.762, 0.834), item(f'{p.pieces}/30', 0.815, 0.835), item('0/5', 0.918, 0.835)]
            elif not open_:
                items += [item(f'{p.pieces}/30', 0.866, 0.835)]
        else:
            items = [item('整备', 0.071, 0.026), item(p.name, 0.145, 0.147), item('★', 0.191, 0.147)]
            for tab, y in U.TABS.items():
                items.append(item(tab, 0.142, y))
                self.fill(img, 0.101, 0.267, y, 0.027, 240 if tab == self.tab else 70)
            if self.read_level:
                self.numeral(img, p.level)
            if p.owned and p.marked:
                self.mark(img, 0.265, 0.333)
            self.blank -= 1
            if self.tab == U.STATS and self.blank < 0:
                items += [item('出战', 0.852, 0.839)] if p.owned else [item('G追忆', 0.927, 0.839), item(f'{p.pieces}/30', 0.776, 0.841)]
            for n, person in enumerate(self.people[self.at : self.at + SHOWN]):
                y = FIRST + PITCH * n
                if n == self.hover:
                    self.fill(img, 0, 0.084, y + 0.006, 0.049, 150)
                shade = zlib.crc32(person.name.encode())
                self.fill(img, 0.03, 0.053, y, 0.033, 60 + shade % 130)
                self.fill(img, 0.036, 0.046, y, 0.015, 40 + shade // 150 % 180)
                if self.at + n == self.chosen:
                    cv2.circle(img, (54, round(y * 720)), 26, (250, 250, 250), 2)
                if person.marked:
                    self.mark(img, 0.0565, y - 0.028)
        img[-1, :2] = np.frombuffer(zlib.crc32(repr(items).encode()).to_bytes(4, 'little') + b'\0\0', np.uint8).reshape(2, 3)
        return Screen(img, items)

    @staticmethod
    def fill(img, x0, x1, y, high, level):
        img[round((y - high) * 720) : round((y + high) * 720), round(x0 * 1280) : round(x1 * 1280)] = level

    @staticmethod
    def mark(img, x, y):
        cx, cy = round(x * 1280), round(y * 720)
        cv2.circle(img, (cx, cy), 6, (45, 45, 225), -1)
        img[cy - 3 : cy + 2, cx - 1 : cx + 1] = 245
        img[cy + 3, cx - 1 : cx + 1] = 245

    @staticmethod
    def numeral(img, level):
        """菱形里的等级，只画出 0、1 和满级，其余读不出来。"""
        cx, cy = round(U.LEVEL[0] * 1280), round(U.LEVEL[1] * 720)
        img[cy - 13 : cy + 13, cx - 11 : cx + 11] = 200 if level == U.TOP else 30
        if level == 1:
            img[cy - 6 : cy + 7, cx - 1 : cx + 1] = 230

    def click(self, x, y):
        p = self.person
        if self.portrait:
            return
        if self.panel:
            if y > 0.92 and 0.76 < x < 0.98 and self.panel == p.level + 1 and p.pieces >= 30 and not self.dead:
                assert self.panel < 7, '解锁了第七根源'
                p.pieces, p.level = p.pieces - 30, p.level + 1
                self.log.append((p.name, self.panel))
            self.node(x - U.SHIFT, y)
        elif x < 0.06:
            for n in range(len(self.people[self.at : self.at + SHOWN])):
                if abs(FIRST + PITCH * n - y) < 0.04:
                    self.chosen, self.blank = self.at + n, self.late
        elif 0.1 < x < 0.267:
            self.tab = next((tab for tab, ty in U.TABS.items() if abs(ty - y) < 0.03), self.tab)
        elif self.tab == U.STATS and 0.74 < x < 0.98 and 0.81 < y < 0.87:
            assert not p.owned, '点了「出战」'
            if p.pieces >= 30 and not self.dead:
                p.pieces, p.owned = p.pieces - 30, True
                self.portrait = True
                self.log.append((p.name, 'recall'))
        elif self.tab == U.SOURCE:
            self.node(x, y)

    def node(self, x, y):
        places = [*U.NODES, (0.486, 0.527)]
        self.panel = next((n for n, (a, b) in enumerate(places, 1) if abs(a - x) < 0.03 and abs(b - y) < 0.04), self.panel)

    def scroll(self, down):
        if self.stuck:
            return
        self.at = min(self.at + 4, max(0, len(self.people) - SHOWN)) if down else 0

    def back(self):
        assert self.panel or self.portrait, '在角色页按了 Esc'
        self.panel, self.portrait = None, False

    def do(self, step, spot):
        if step in ('top', 'scroll'):
            self.scroll(step == 'scroll')
        elif step in ('back', 'portrait'):
            self.back()
        elif step in ('stats', 'source', 'pick', 'node', 'recall', 'unlock'):
            self.click(*spot)


def go(page, job, most=2000):
    job.now, waits, steps = Clock(), 0, []
    for _ in range(most):
        job.now.t += 0.3
        now = U.read_page(page.screen())
        found = job.step(now)
        if not found:
            waits += 1
            if waits > 150:
                return 'waiting', steps
            continue
        waits = 0
        job.take(found[0], now)
        steps.append(found[0])
        if found[0] in ('finish', 'stop'):
            return found[0], steps
        page.do(*found)
    return 'endless', steps


def people():
    quiet = [Person(f'角色{c}', 12, 3) for c in '甲乙丙丁戊己庚辛']
    return [
        *quiet[:3],
        Person('海尔法', 82, 5),
        *quiet[3:],
        Person('玛尔洁', 65, 1),
        Person('苏乙', 30, owned=False),
        Person('卡嘉', 24, owned=False),
    ]


class UnlockTest(unittest.TestCase):
    def test_everything_that_is_ready(self):
        page, job = Loadout(*people(), tab=U.SOURCE), U.Unlock(rehearse=False)
        self.assertEqual(go(page, job)[0], 'finish', job.problem)
        self.assertEqual(sorted(page.log, key=str), sorted([('海尔法', 6), ('玛尔洁', 2), ('玛尔洁', 3), ('苏乙', 'recall')], key=str))
        self.assertEqual((job.recalled, sorted(job.grown)), ([('苏乙', None)], sorted([('海尔法', 6), ('玛尔洁', 2), ('玛尔洁', 3)])))

    def test_rehearsing_unlocks_nothing(self):
        page, job = Loadout(*people()), U.Unlock()
        end, steps = go(page, job)
        self.assertEqual((end, page.log), ('finish', []), job.problem)
        self.assertFalse({'recall', 'unlock'} & set(steps))
        self.assertEqual(job.recalled, [('苏乙', (30, 30))])
        self.assertEqual(sorted(job.grown), sorted([('海尔法', 6), ('玛尔洁', 2), ('玛尔洁', 3)]))

    def test_only_one_kind(self):
        for kinds, wanted in (((U.STATS,), {'苏乙'}), ((U.SOURCE,), {'海尔法', '玛尔洁'})):
            page, job = Loadout(*people()), U.Unlock(kinds, rehearse=False)
            self.assertEqual(go(page, job)[0], 'finish', job.problem)
            self.assertEqual({name for name, _ in page.log}, wanted)

    def test_a_new_character_goes_on_to_the_first_source(self):
        page, job = Loadout(Person('苏乙', 70, owned=False)), U.Unlock(rehearse=False)
        self.assertEqual(go(page, job)[0], 'finish', job.problem)
        self.assertEqual(page.log, [('苏乙', 'recall'), ('苏乙', 1)])

    def test_an_unread_level_starts_from_the_first_source(self):
        page, job = Loadout(Person('莉兹贝尔', 40, 4)), U.Unlock(rehearse=False)
        page.read_level = False
        self.assertEqual(go(page, job)[0], 'finish', job.problem)
        self.assertEqual(page.log, [('莉兹贝尔', 5)])

    def test_a_dead_button_is_pressed_once_and_reported(self):
        for person in (Person('苏乙', 30, owned=False), Person('海尔法', 82, 5)):
            page, job = Loadout(person), U.Unlock(rehearse=False)
            page.dead = True
            end, steps = go(page, job)
            self.assertEqual(end, 'stop')
            self.assertEqual(steps.count('recall') + steps.count('unlock'), 1)
            self.assertIn(person.name, job.problem)
            self.assertEqual((job.recalled, job.grown), ([], []))

    def test_a_dead_list_ends_in_a_message(self):
        page, job = Loadout(*people()), U.Unlock(rehearse=False)
        page.click = lambda x, y: None
        self.assertEqual(go(page, job)[0], 'stop')
        self.assertIn('未能选中', job.problem)

    def test_a_dead_tab_ends_in_a_message(self):
        page, job = Loadout(*people(), tab=U.SOURCE), U.Unlock(rehearse=False)
        page.click = lambda x, y: None
        end, steps = go(page, job)
        self.assertEqual((end, job.problem), ('stop', '多次点击后画面没有变化'))
        self.assertLess(len(steps), 15)

    def test_any_one_click_may_be_lost(self):
        """点了解锁没有反应时要停下，不能再点一次；别的点了没有反应就再点。"""
        whole = [('苏乙', 'recall'), ('苏乙', 1)]
        lost, stopped = 0, 0
        while True:
            page, job = Loadout(Person('苏乙', 70, owned=False)), U.Unlock(rehearse=False)
            click, clicks = page.click, []

            def once(x, y):
                clicks.append((x, y))
                if len(clicks) != lost + 1:
                    click(x, y)

            page.click = once
            end, steps = go(page, job)
            with self.subTest(lost=lost):
                if end == 'stop':
                    stopped += 1
                    self.assertIn('点击解锁「苏乙」后没有看到结果', job.problem)
                    self.assertEqual(page.log, whole[: len(page.log)])
                else:
                    self.assertEqual((end, page.log), ('finish', whole), job.problem)
            if len(clicks) <= lost:
                break
            lost += 1
        self.assertEqual(stopped, 2)

    def test_another_character_on_the_screen_ends_the_job(self):
        page, job = Loadout(Person('苏乙', 30, owned=False), Person('海尔法', 82, 5)), U.Unlock(rehearse=False)
        do = page.do

        def swapped(step, spot):
            do(step, spot)
            if step == 'look':
                page.chosen = 1

        page.do = swapped
        self.assertEqual((go(page, job)[0], page.log), ('stop', []))
        self.assertIn('查看「苏乙」时显示的角色变了', job.problem)

    def test_the_portrait_of_another_character_is_not_the_result(self):
        page, job = Loadout(Person('苏乙', 30, owned=False)), U.Unlock(rehearse=False)
        screen = page.screen
        page.screen = lambda: Screen((scr := screen()).img, [{**i, 't': '黎瑟' if i['t'] == '苏' else i['t']} for i in scr.items])
        end, steps = go(page, job)
        self.assertEqual((end, steps.count('recall'), job.recalled), ('stop', 1, []))
        self.assertNotIn('portrait', steps)

    def test_nothing_to_unlock(self):
        page, job = Loadout(*(Person(f'角色{c}', 3, 2) for c in '甲乙丙丁戊己庚辛')), U.Unlock(rehearse=False)
        end, steps = go(page, job)
        self.assertEqual((end, page.log), ('finish', []))
        self.assertNotIn('pick', steps)

    def test_details_that_appear_late(self):
        page, job = Loadout(*people()), U.Unlock(rehearse=False)
        page.late = 5
        self.assertEqual(go(page, job)[0], 'finish', job.problem)
        self.assertEqual(len(page.log), 4)
        self.assertEqual(job.unread, [])

    def test_a_count_that_is_never_read_is_reported(self):
        page, job = Loadout(*people()), U.Unlock(rehearse=False)
        page.late = 9999
        self.assertEqual(go(page, job)[0], 'finish', job.problem)
        self.assertIn('苏乙', job.unread)

    def test_the_cost_of_a_source_that_is_never_read_is_reported(self):
        page, job = Loadout(Person('海尔法', 82, 5)), U.Unlock(rehearse=False)
        screen = page.screen
        page.screen = lambda: Screen((scr := screen()).img, [i for i in scr.items if i['t'] != '82/30'])
        self.assertEqual(go(page, job)[0], 'finish', job.problem)
        self.assertEqual((page.log, job.unread), ([], ['海尔法']))

    def test_a_list_that_does_not_scroll(self):
        page, job = Loadout(*people()), U.Unlock(rehearse=False)
        page.stuck, page.at = True, 0
        self.assertEqual(go(page, job)[0], 'stop')
        self.assertIn('未能滚动', job.problem)

    def test_a_list_that_is_sorted_again_after_an_unlock(self):
        many = [Person(f'角色{c}', 30, 5) for c in '甲乙丙丁戊己庚辛壬癸'] + [Person(f'角色{c}', 3, 2) for c in '子丑寅卯辰巳']
        page, job = Loadout(*many), U.Unlock(rehearse=False)
        click = page.click

        def sorted_click(x, y):
            before = len(page.log)
            click(x, y)
            if len(page.log) > before:
                person = page.person
                page.people.sort(key=lambda p: not p.marked)
                page.chosen = page.people.index(person)

        page.click = sorted_click
        self.assertEqual(go(page, job)[0], 'finish', job.problem)
        self.assertEqual(len(page.log), 10)


class ReadTest(unittest.TestCase):
    def test_the_texts_of_the_game(self):
        texts = [
            ('第六根源', 0.866, 0.122),
            ('消耗材料', 0.867, 0.748),
            ('82/30', 0.866, 0.835),
            ('O', 0.775, 0.952),
            ('解锁', 0.866, 0.952),
        ]
        scr = Screen(np.zeros((720, 1280, 3), np.uint8), [item(*t) for t in texts])
        self.assertEqual(U.read_page(scr).panel, U.Panel(6, '解锁', ((82, 30),)))
        texts = [('整备', 0.071, 0.025), ('苏乙', 0.139, 0.147), ('属性', 0.141, 0.208), ('包溯源', 0.13, 0.355), ('6追忆', 0.928, 0.839)]
        img = np.zeros((720, 1280, 3), np.uint8)
        page = U.read_page(Screen(img, [item(*t) for t in [*texts, ('福30/30', 0.776, 0.842)]]))
        self.assertEqual((page.name, page.recall, page.owned), ('苏乙', (30, 30), False))

    def test_the_portrait_of_a_new_character(self):
        texts = [('苏', 0.142, 0.412), ('试新羽', 0.148, 0.471), ('派回', 0.977, 0.969), ('ESC', 0.953, 0.972)]
        page = U.read_page(Screen(np.zeros((720, 1280, 3), np.uint8), [item(*t) for t in texts]))
        self.assertEqual(page.portrait, '苏')
        # 没有解锁过角色时出现的，不去点它
        clock = Clock()
        clock.t = 60
        self.assertIsNone(U.Unlock(rehearse=False, now=clock).step(page))

    def test_other_pages_are_none(self):
        self.assertIsNone(U.read_page(Screen(np.zeros((720, 1280, 3), np.uint8), [item('铸造', 0.071, 0.026)])))


if __name__ == '__main__':
    unittest.main()
