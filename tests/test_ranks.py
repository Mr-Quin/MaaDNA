import os
import sys
import tempfile
import unittest
import zlib
from dataclasses import replace
from unittest.mock import patch

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.device.base import Screen  # noqa: E402
from src.inventory import ranks as R  # noqa: E402
from src.inventory.goals import wedge_goals  # noqa: E402
from src.inventory.store import Store  # noqa: E402
from tests.test_collection import INKS  # noqa: E402
from tests.test_inventory import Clock, item  # noqa: E402

THUNDER, WIND = '角色，雷属性', '角色，风属性'


def gem(name, kind='角色', rank=0, level=None, color='金'):
    """一张卡片。"""
    return {'name': name, 'kind': kind, 'rank': rank, 'level': 5 + rank if level is None else level, 'color': color}


def held(name, kind='角色', count=1, color='金'):
    base = {'tab': kind.split('，')[0], 'name': name, 'kind': kind, 'color': color, 'held': count, 'stat': '攻击+1%'}
    return {**base, 'cap': 5, 'seen': True, 'craft': None, 'letters': None, 'from': []}


def close(a, b):
    return abs(a[0] - b[0]) < 0.008 and abs(a[1] - b[1]) < 0.008


class Loadout:
    """假的「整备」。people 是 {属性: [(名称, 装备着的, 列表里的), 武器…]}，第一种属性的角色在队伍里，只有它左边有武器。"""

    def __init__(self, people):
        self.people, self.team = people, next(iter(people))
        self.kind, self.who, self.picked, self.face = '整备', self.team, None, 0
        self.shown, self.at, self.hiding, self.jump = None, 0, False, 6
        self.log, self.harm, self.deaf = [], 0, 0

    def now(self):
        return self.people[self.who][self.face]

    def screen(self):
        img, items = np.full((720, 1280, 3), 20, np.uint8), []
        if self.kind == '魔之楔':
            self.wedges(img, items)
        else:
            title = '整备' if self.kind == '整备' else f'替换角色/{self.now()[0]}'
            items += [item(title, 0.071, 0.025), item(f'{self.who}属性攻击', 0.779, 0.258), item('魔之楔', 0.772, 0.753)]
            items += [item('耐受值78/80', 0.78, 0.783), item('出战', 0.851, 0.84)]
            items += (
                [item('角色', 0.142, 0.074)]
                if self.kind == '整备'
                else [item(f'{self.picked}属性' if self.picked else '全部', 0.178, 0.07)]
            )
        img[-1, :4] = np.frombuffer(zlib.crc32(repr(items).encode()).to_bytes(4, 'little') * 3, np.uint8).reshape(4, 3)
        return Screen(img, items)

    def wedges(self, img, items):
        name, slots, cards = self.now()
        items.append(item(f'魔之楔/{name}', 0.1, 0.025))
        items += [item('LV.80', 0.042, y) for y in self.faces()]
        for (x, y), card in zip(R.SLOTS, slots):
            if card and card['color'] != '金':
                img[round(y * 720) - 7 : round(y * 720) + 8, round(x * 1280) - 7 : round(x * 1280) + 8] = 225
            elif card:
                dot(img, x, y, 255 if card['rank'] else 90)
        if self.hiding:
            img[543:555, 1248:1260] = 240
        if not self.shown:
            items.append(item('武器类型' if self.face else f'{self.who}属性攻击', 0.785, 0.195))
            return
        c = self.shown
        if c['color'] == '金':
            for n, x in enumerate(R.PIPS_X):
                dot(img, x, R.PIPS_Y, 255 if n < c['rank'] else 90)
        ink = img[92:112, 990:1090]
        ink[np.random.default_rng(zlib.crc32(repr(c).encode())).random(ink.shape[:2]) < 0.4] = INKS[c['color']]
        items += [item(c['name'], 0.82, 0.141), item('持有数：1', 0.796, 0.2), item('耐受值/趋向', 0.802, 0.235)]
        items += [item(f'+{c["level"]}/5', 0.943, 0.237), item(f'适用类型：{c["kind"]}', 0.82, 0.33), item('雷属性攻击', 0.809, 0.457)]
        items += [item('卸下', 0.817, 0.678), item('增幅', 0.911, 0.68)]

    def faces(self):
        return (0.243, 0.365, 0.487, 0.61)[: len(self.people[self.who])] if len(self.people[self.who]) > 1 else (0.44,)

    def click(self, x, y):
        if x > 0.765 and (0.63 < y < 0.75 if self.kind == '魔之楔' else y > 0.78):
            self.harm += 1
        elif self.deaf:
            self.deaf -= 1
        elif self.kind != '魔之楔':
            if x > 0.7:
                self.kind, self.back, self.face, self.shown, self.at = '魔之楔', self.kind, 0, None, 0
            elif close((x, y), R.CAST_BUTTON):
                self.kind = '替换角色'
            elif close((x, y), R.FIRST):
                self.who = self.picked if self.picked in self.people else self.who
            else:
                self.picked = next(e for e, at in R.ELEMENTS.items() if close((0, at), (0, y)))
        elif x < 0.07 and y < 0.7:
            self.face, self.shown, self.at = next(n for n, at in enumerate(self.faces()) if close((0, at + R.TO_FACE), (0, y))), None, 0
        elif y > 0.8:
            n = round((x - R.CARD_X) / R.CARD_STEP) + self.at
            self.shown = self.now()[2][n] if n < len(self.now()[2]) else self.shown
        else:
            n = next(n for n, (sx, sy) in enumerate(R.SLOTS) if close((sx + R.TO_CARD[0], sy + R.TO_CARD[1]), (x, y)))
            self.shown = self.now()[1][n]

    def scroll(self, down):
        self.at = max(0, min(self.at + (self.jump if down else -self.jump), len(self.now()[2]) - 16))

    def back_out(self):
        self.kind = self.back if self.kind == '魔之楔' else '整备'
        self.face = 0
        self.who = self.team if self.kind == '整备' else self.who


def dot(img, x, y, light):
    x, y = round(x * 1280), round(y * 720)
    img[y - 7 : y + 8, x - 7 : x + 8] = 0
    img[y - 1 : y + 2, x - 1 : x + 2] = light


def go(page, items, most=3000, pace=0.15, clock=None):
    clock = clock or Clock()
    job, waits = R.Ranks(items, clock), 0
    for _ in range(most):
        clock.t += pace
        now = R.read_page(page.screen())
        found = job.step(now)
        if not found:
            waits += 1
            assert waits < 80, '一直在等'
            continue
        waits = 0
        job.take(found[0], now)
        page.log.append(found[0])
        if found[0] in ('finish', 'stop'):
            return job
        if found[0] == 'back':
            page.back_out()
        elif found[0] == 'roll':
            page.scroll(True)
        else:
            page.click(*found[1])
    raise AssertionError('没有结束')


def ranks(job):
    return {(i['name'], i['kind']): i['rank'] for _, items in job.found() for i in items if i['rank']}


def example():
    """(假的整备, 清单里持有的, 应该读出来的)。"""
    a, b = gem('契约者之炽灼·昂扬', THUNDER, 5), gem('契约者之炽灼·昂扬', THUNDER, 1)
    page = Loadout(
        {
            '风': [
                (
                    '赛琪',
                    [None, gem('海妖之羽翼·鼓舞', rank=5), gem('不死鸟之炽灼', color='紫')],
                    [gem('人面狮之决斗', rank=1), gem('人面狮之进击', level=0)],
                ),
                ('长枪', [], [gem('囚狼之缠缚', '近战武器', 2), gem('冥犬之锋锐', '近战武器'), gem('冥犬之攻势', '近战武器', level=0)]),
                ('长弓', [], [gem('夜魔之迅捷', '远程武器', level=0)]),
                ('同律', [gem('异化夜魔之攻势', '远程同律武器', 2)], [gem('异化夜魔之攻势', '远程同律武器', color='紫')]),
            ],
            '雷': [('止流', [a, b], [gem('海妖之羽翼·鼓舞', rank=5), gem('契约者之炽灼·昂扬', THUNDER, level=0)])],
        }
    )
    items = [
        *(held(n) for n in ('海妖之羽翼·鼓舞', '人面狮之决斗', '人面狮之进击')),
        *(held(n, '近战武器') for n in ('囚狼之缠缚', '冥犬之锋锐', '冥犬之攻势')),
        held('夜魔之迅捷', '远程武器'),
        held('异化夜魔之攻势', '远程同律武器'),
        held('契约者之炽灼·昂扬', THUNDER, 3),
        held('不死鸟之炽灼', color='紫'),
    ]
    right = {
        ('海妖之羽翼·鼓舞', '角色'): 5,
        ('人面狮之决斗', '角色'): 1,
        ('囚狼之缠缚', '近战武器'): 2,
        ('异化夜魔之攻势', '远程同律武器'): 2,
        ('契约者之炽灼·昂扬', THUNDER): 5,
    }
    return page, items, right


class RanksTest(unittest.TestCase):
    def setUp(self):
        self.page, self.items, self.right = example()

    def test_the_best_copy_of_each_is_read(self):
        job = go(self.page, self.items)
        self.assertEqual((job.problem, job.doubts, self.page.harm), (None, [], 0))
        self.assertEqual(ranks(job), self.right)
        self.assertEqual(job.done, {'角色', '雷', '近战武器', '远程武器', '远程同律武器'})

    def deafened(self, deaf, after):
        """第 after 次点击以后，有 deaf 次点了没有反应。"""
        self.setUp()
        click, count = self.page.click, [0]

        def late(x, y):
            count[0] += 1
            if not after < count[0] <= after + deaf:
                click(x, y)

        self.page.click = late
        return go(self.page, self.items)

    def never_wrong(self, job):
        """没有读到的可以没有，但是读到的都要对。"""
        for i in (i for _, items in job.found() for i in items):
            self.assertEqual(i['rank'], self.right.get((i['name'], i['kind']), 0), i['name'])

    def test_clicks_that_do_nothing_are_repeated(self):
        go(self.page, self.items)
        clicks = sum(step in ('card', 'open', 'turn') for step in self.page.log)
        for deaf in range(1, 6):
            for after in range(clicks):
                with self.subTest(deaf=deaf, after=after):
                    job = self.deafened(deaf, after)
                    self.never_wrong(job)
                    if deaf < 3:
                        self.assertEqual((ranks(job), job.wanted - job.done), (self.right, set()))
                    elif deaf < 5 or not job.problem:
                        # 一张卡片打不开，只少读它那一类
                        self.assertIsNone(job.problem)
                        self.assertLessEqual(len(job.wanted - job.done), 1)
                    else:
                        self.assertIn('画面未发生变化', job.problem)

    def test_a_description_that_was_not_read_is_never_a_zero(self):
        """右边的说明、名称的颜色、适用类型或等级读不出来，每一个都试一遍。"""
        faces = {'赛琪': '角色', '长枪': '近战武器', '长弓': '远程武器', '同律': '远程同律武器', '止流': '雷'}
        # 每张卡片在哪几类里看得到
        cards = {}
        for name, *rows in (face for group in self.page.people.values() for face in group):
            for c in (c for row in rows for c in row if c):
                cards.setdefault((c['name'], c['rank'], c['color']), set()).add(faces[name])
        real = R.read_panel
        breaks = (
            lambda p: None,
            lambda p: replace(p, color=None),
            lambda p: replace(p, kind='角色'),
            lambda p: replace(p, level=None, rank=None),
        )
        for (name, rank, color), spoiled in cards.items():
            for n, broken in enumerate(breaks):
                with self.subTest(name=name, rank=rank, n=n):
                    self.setUp()

                    def read(scr, broken=broken, this=(name, rank, color)):
                        panel = real(scr)
                        c = self.page.shown
                        return broken(panel) if panel and (c['name'], c['rank'], c['color']) == this else panel

                    with patch.object(R, 'read_panel', read):
                        job = go(self.page, self.items)
                    self.never_wrong(job)
                    self.assertIsNone(job.problem)
                    # 其他类型照样读完
                    self.assertLessEqual({*faces.values()} - spoiled, job.done)

    def test_a_lit_slot_that_reads_as_zero_is_not_trusted(self):
        real = R.read_panel
        dim = lambda panel: replace(panel, rank=0, level=5) if panel and panel.rank and panel.name.endswith('昂扬') else panel
        with patch.object(R, 'read_panel', lambda scr: dim(real(scr))):
            job = go(self.page, self.items)
        self.assertEqual(job.wanted - job.done, {'雷'})

    def test_diamonds_that_light_up_late_are_not_a_zero(self):
        """说明淡入的时候菱形还没有亮。"""
        plain, seen = self.page.wedges, [None, 0]

        def fading(img, items):
            card = self.page.shown
            seen[:] = [card, seen[1] + 1 if card is seen[0] else 0]
            if card and seen[1] < 4:
                self.page.shown = {**card, 'rank': 0, 'level': 5, 'fade': seen[1]}
            plain(img, items)
            self.page.shown = card

        self.page.wedges = fading
        job = go(self.page, self.items)
        self.assertEqual((ranks(job), job.wanted - job.done), (self.right, set()))

    def test_slots_drawn_late_are_still_seen(self):
        """界面打开以后，装备过一会儿才画出来。"""
        plain, frames = self.page.wedges, [0]
        self.page.people['雷'][0][2].pop(0)

        def late(img, items):
            name, slots, cards = self.page.now()
            frames[0] = frames[0] + 1 if self.page.shown is None else 99
            with patch.object(self.page, 'now', lambda: (name, slots if frames[0] > 6 else [], cards)):
                plain(img, items)

        self.page.wedges = late
        self.assertEqual(ranks(go(self.page, self.items)), self.right)

    def test_a_spark_in_the_background_is_not_a_slot(self):
        plain, count = self.page.wedges, [0]

        def spark(img, items):
            plain(img, items)
            count[0] += 1
            if count[0] == 5:
                dot(img, *R.SLOTS[9], 255)

        self.page.wedges = spark
        job = go(self.page, self.items)
        self.assertEqual((ranks(job), job.wanted - job.done), (self.right, set()))

    def test_a_frozen_game_gets_no_click_on_the_page_that_opens(self):
        """画面卡住时点的几次，卡完以后一起生效。"""
        for freeze in (1, 3, 5):
            with self.subTest(freeze=freeze):
                self.setUp()
                clock, queue, click, screen, stray = Clock(), [], self.page.click, self.page.screen, []

                def slow(x, y, click=click, clock=clock, queue=queue, freeze=freeze):
                    if x > 0.765 and 0.75 < y < 0.76:
                        queue.append((clock.t + freeze if not queue else queue[0][0], x, y))
                    else:
                        click(x, y)

                def shown(click=click, clock=clock, queue=queue, screen=screen, stray=stray):
                    if queue and clock.t >= queue[0][0]:
                        stray.append(len(queue) - 1)
                        click(*queue[0][1:])
                        queue.clear()
                    return screen()

                self.page.click, self.page.screen = slow, shown
                job = go(self.page, self.items, clock=clock)
                self.assertEqual((ranks(job), sum(stray)), (self.right, 0))

    def test_a_new_one_is_not_taken_for_its_lookalike(self):
        """清单是旧的，新得到的「双刀」和持有的「太刀」只差一个字。"""
        self.page.people['风'][0] = ('赛琪', [], [gem('中庭蛇之锋芒双刀', rank=5), gem('中庭蛇之锋芒太刀', level=0)])
        job = go(self.page, [held('中庭蛇之锋芒双刀', count=0), held('中庭蛇之锋芒太刀')])
        self.assertEqual(ranks(job), {('中庭蛇之锋芒双刀', '角色'): 5})

    def test_two_equal_ones_worn_side_by_side(self):
        top = gem('契约者之炽灼·昂扬', THUNDER, 5)
        self.page.people['雷'] = [('止流', [top, top, None, top], self.page.people['雷'][0][2])]
        job = go(self.page, self.items)
        self.assertEqual((ranks(job), job.wanted - job.done), (self.right, set()))

    def test_a_slow_computer_does_not_click_twice(self):
        """读一帧要一秒多，说明早就出来了，但是只看过一帧。"""
        go(self.page, self.items, pace=1.7)
        clicks = self.page.log.count('card')
        self.setUp()
        go(self.page, self.items)
        self.assertEqual(clicks, self.page.log.count('card'))

    def test_two_that_look_the_same(self):
        same = gem('人面狮之决斗')
        self.page.people['风'][0] = ('赛琪', [], [same, same, gem('海妖之羽翼·鼓舞'), gem('人面狮之进击', level=0)])
        self.assertEqual(go(self.page, self.items[:3]).done, {'角色'})

    def test_nothing_to_look_at(self):
        job = go(self.page, [held('不死鸟之炽灼', color='紫'), held('海妖之羽翼·鼓舞', count=0)])
        self.assertEqual((job.found(), self.page.log), ([], ['finish']))

    def test_only_what_is_held_is_visited(self):
        job = go(self.page, [held('囚狼之缠缚', '近战武器')])
        self.assertEqual(ranks(job), {('囚狼之缠缚', '近战武器'): 2})
        self.assertEqual([self.page.log.count(s) for s in ('open', 'turn', 'back')], [1, 1, 1])

    def test_an_element_without_a_character_stays_unread(self):
        job = go(self.page, [*self.items, held('契约者之涅槃', '角色，火属性')])
        self.assertEqual((ranks(job), job.wanted - job.done), (self.right, {'火'}))

    def test_a_weapon_nobody_carries_stays_unread(self):
        del self.page.people['风'][3]
        job = go(self.page, self.items)
        self.assertEqual((job.problem, job.wanted - job.done), (None, {'远程同律武器'}))

    def test_more_than_fit_on_the_screen(self):
        many = [gem(f'人面狮之{chr(0x4E10 + n * 7)}{chr(0x5E10 + n)}', rank=1 + n % 5) for n in range(40)]
        self.page.people['风'][0] = ('赛琪', [], [*many, *(gem('人面狮之进击', level=0) for _ in range(20))])
        items = [*(held(g['name']) for g in many), held('人面狮之进击')]
        job = go(self.page, items)
        self.assertEqual((ranks(job), self.page.harm), ({(g['name'], '角色'): g['rank'] for g in many}, 0))
        for jump in (0, 25):
            self.page.jump, self.page.kind = jump, '整备'
            job = go(self.page, items)
            self.assertEqual((job.problem, job.done), (None, set()))

    def test_a_list_without_an_end_ends_with_a_message(self):
        many = [gem(f'人面狮之{chr(0x4E10 + n * 7)}{chr(0x5E10 + n)}', rank=5) for n in range(110)]
        self.page.people['风'][0] = ('赛琪', [], many)
        self.assertIn('列表过长', go(self.page, [held(g['name']) for g in many]).problem)

    def test_starting_from_the_list_of_characters(self):
        self.page.kind = '替换角色'
        self.assertEqual(ranks(go(self.page, self.items)), self.right)
        self.assertEqual(self.page.log[0], 'back')

    def test_one_that_is_not_in_the_list_leaves_its_type_unread(self):
        job = go(self.page, [i for i in self.items if i['name'] != '囚狼之缠缚'])
        self.assertEqual((len(job.doubts), job.wanted - job.done), (1, {'近战武器'}))

    def test_an_icon_read_as_a_character(self):
        self.page.people['风'][0] = ('赛琪', [], [gem('永羽蛇之决断', rank=1), gem('人面狮之进击', level=0)])
        job = go(self.page, [held('羽蛇之决断'), held('人面狮之进击')])
        self.assertEqual((ranks(job), job.doubts), ({('羽蛇之决断', '角色'): 1}, []))

    def test_hidden_cards_stop_the_scan(self):
        self.page.hiding = True
        self.assertIn('隐藏冲突魔之楔', go(self.page, self.items).problem)

    def test_a_dead_screen_ends_with_a_message(self):
        self.page.click = lambda x, y: None
        self.assertIn('画面未发生变化', go(self.page, self.items).problem)

    def test_diamonds_that_contradict_the_level_are_not_trusted(self):
        self.page.shown, self.page.kind = gem('人面狮之决斗', rank=1, level=8), '魔之楔'
        self.assertIsNone(R.read_page(self.page.screen()).panel.rank)


class RankedTest(unittest.TestCase):
    def store(self, items, found):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        store = Store(os.path.join(folder.name, 'inventory.json'))
        store.put('wedges', items=items)
        for group, rows in found:
            store.put_part('wedge_ranks', 'group', group, None, rows)
        return store

    def test_ranks_join_the_list(self):
        items = [
            held('甲之决断', THUNDER),
            held('乙之昂扬', THUNDER),
            held('丙之背水', WIND),
            held('丁之坚守', color='紫'),
            held('戊之唤醒', count=0),
        ]
        row = {'group': '雷', 'name': '甲之决断', 'color': '金', 'kind': THUNDER, 'rank': 3}
        zero = {**row, 'name': '乙之昂扬', 'rank': 0}
        # 分解以前读到过增幅，现在没有了
        gone = {**row, 'group': '角色', 'name': '戊之唤醒', 'kind': '角色'}
        got = R.ranked(self.store(items, [('雷', [row, zero]), ('角色', [gone])]).data)['wedges']['items']
        self.assertEqual([i.get('rank', '无') for i in got], [3, 0, None, '无', '无'])

    def test_what_a_group_is_called(self):
        self.assertEqual([R.title(g) for g in ('雷', '角色', '近战武器', '')], ['雷属性角色', '角色', '近战武器', '未知类型'])

    def test_one_that_came_after_the_scan_is_unread(self):
        got = R.ranked(self.store([held('甲之决断', THUNDER)], [('雷', [])]).data)['wedges']['items']
        self.assertIsNone(got[0]['rank'])

    def test_a_renamed_one_is_not_reported_as_zero(self):
        row = {'group': '雷', 'name': '完全不同的名称', 'color': '金', 'kind': THUNDER, 'rank': 3}
        got = R.ranked(self.store([held('甲之决断', THUNDER)], [('雷', [row])]).data)['wedges']['items']
        self.assertIsNone(got[0]['rank'])

    def test_copies_still_needed(self):
        def short(rank, count, copies=10):
            item = held('甲之决断', THUNDER, count)
            goals = wedge_goals({'wedges': {'items': [item if rank is None else {**item, 'rank': rank}]}}, copies)
            return goals[0]['short'] if goals else 0

        self.assertEqual([short(None, 1), short(0, 1), short(1, 1), short(4, 2), short(5, 1)], [9, 9, 8, 2, 0])
        self.assertEqual([short(1, 1, 3), short(3, 1, 3)], [1, 0])


if __name__ == '__main__':
    unittest.main()
