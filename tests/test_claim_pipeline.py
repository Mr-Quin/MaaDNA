# 用真正的 MaaFramework 跑领奖流水线，界面是假的
import json
import os
import sys
import tempfile
import unittest
import zlib
from types import SimpleNamespace as NS
from unittest.mock import patch

import cv2
import numpy as np
from maa.resource import Resource
from maa.tasker import Tasker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402
import custom  # noqa: E402
from custom import claim, screen  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.device.base import Screen  # noqa: E402
from src.run.marks import nearest_text  # noqa: E402
from tests.test_inventory_pipeline import Counter, Words, reading  # noqa: E402

TOP, BOTTOM, ROW, TALLER, NOTCH, BACK = 70, 590, 55.6, 16, 21, 48
TABS = {211: '角色', 269: '近战武器', 327: '远程武器', 385: '近战同律武器', 442: '远程同律武器'}
FAST = {'pre_delay': 0, 'post_delay': 0, 'rate_limit': 0, 'post_wait_freezes': 0}
NEVER = {'recognition': {'type': 'Custom', 'param': {'custom_recognition': 'Never'}}}


def mark(img, x, y):
    cv2.circle(img, (x, y), 6, (30, 30, 230), -1)
    cv2.rectangle(img, (x, y - 3), (x, y + 3), (255, 255, 255), -1)


class Events:
    """左边的活动列表。打开的那一个更高，打开时列表还会往回滚一点。"""

    def __init__(self, count, waiting):
        self.names = [f'活动{chr(0x4E10 + n * 7)}{chr(0x5E10 + n)}' for n in range(count)]
        self.waiting, self.opened, self.missed = waiting, [], 0
        self.at, self.now = 0, 0

    def rows(self):
        y = TOP - self.at
        for n in range(len(self.names)):
            high = ROW + (TALLER if n == self.now else 0)
            yield n, y, high
            y += high

    def screen(self):
        img, items = np.zeros((720, 1280, 3), np.uint8), []
        for n, y, high in self.rows():
            if n in self.waiting and TOP <= y + 6 <= BOTTOM:
                mark(img, 208 if n == self.now else 166, int(y + 6))
            if TOP <= y + high - 14 <= BOTTOM:
                items.append({'t': self.names[n], 'x': 100 / 1280, 'y': (y + high - 14) / 720})
        if self.at:
            # 上面还有带「!」的活动时，箭头也是红底的「!」
            mark(img, 100, 78)
        items.append({'t': '限时', 'x': 95 / 1280, 'y': 629 / 720})
        return Screen(img, items)

    def click(self, x, y):
        hit = [n for n, top, high in self.rows() if top <= y < top + high and TOP <= y <= BOTTOM and 32 <= x <= 210]
        if hit:
            self.now, self.at = hit[0], max(0, self.at - BACK)
            self.opened.append(hit[0])
        else:
            self.missed += 1

    def scroll(self, dy):
        most = max(0, ROW * len(self.names) + TALLER - (BOTTOM - TOP))
        self.at = min(most, max(0, self.at - dy / 120 * NOTCH))


class Collections:
    """先是陈列室，再是魔之匣，两处的收集进度是同一个窗口。"""

    def __init__(self, gallery, wedges):
        self.left = {'陈列室': set(gallery), '魔之匣': set(wedges)}
        self.page, self.panel, self.popup, self.tab = '陈列室', False, False, '角色'
        self.claimed, self.missed = [], []

    def screen(self):
        img, words = np.zeros((720, 1280, 3), np.uint8), []
        if self.popup:
            words = [('获得物品', 640, 150), ('点击空白区域关闭', 640, 641)]
        elif self.panel:
            words = [('收集进度', 220, 153), ('全部领取', 997, 552)] + [(t, 210, y) for y, t in TABS.items()]
            for y, tab in TABS.items():
                if tab in self.left[self.page]:
                    mark(img, 344, y - 18)
        elif self.page == '陈列室':
            words = [('陈列室', 120, 19)]
            if self.left[self.page]:
                mark(img, 120, 610)
        else:
            words = [('魔之楔图鉴', 573, 95), ('收集奖励', 213, 563), ('铸造（可铸造：18）', 966, 364)]
            if self.left[self.page]:
                mark(img, 143, 551)
        # 画面不同才会重新识别
        img[700:, : 20 * len(words)] = 255
        return Screen(img, [{'t': t, 'x': x / 1280, 'y': y / 720} for t, x, y in words])

    def click(self, x, y):
        near = lambda a, b, dx, dy: abs(x - a) <= dx and abs(y - b) <= dy
        if self.popup:
            self.popup = False
        elif self.panel and near(1080, 154, 20, 16):
            self.panel, self.page = False, '魔之匣'
        elif self.panel and near(973, 552, 120, 20):
            if self.tab in self.left[self.page]:
                self.left[self.page].remove(self.tab)
                self.claimed.append((self.page, self.tab))
                self.popup = True
        elif self.panel and (hit := next((t for at, t in TABS.items() if near(275, at, 108, 24)), None)):
            self.tab = hit
        elif not self.panel and near(*((105, 625) if self.page == '陈列室' else (195, 563)), 65, 20):
            self.panel, self.tab = True, '角色'
        else:
            self.missed.append((x, y))


class Menu:
    """主菜单和点进去的界面。opens 是 {界面名: 点第几次才打开}，0 是一直打不开。"""

    def __init__(self, opens):
        self.opens, self.taps, self.page = opens, dict.fromkeys(opens, 0), None
        self.spots = {name: (150 + 90 * n, 400) for n, name in enumerate(opens)}
        self.waiting = set(opens)

    def screen(self):
        img, words = np.zeros((720, 1280, 3), np.uint8), [('UID', 100, 60), ('商店', 900, 300)]
        if self.page:
            words = [(self.page, 110, 20)]
        else:
            words += [(name, *spot) for name, spot in self.spots.items()]
            for name in self.waiting:
                x, y = self.spots[name]
                mark(img, x + 34, y - 25)
        img[700:, : 20 * len(words)] = 255
        return Screen(img, [{'t': t, 'x': x / 1280, 'y': y / 720} for t, x, y in words])

    def click(self, x, y):
        if self.page:
            self.page = None if x < 40 and y < 40 else self.page
            return
        name = next((n for n, (a, b) in self.spots.items() if abs(x - a) < 20 and abs(y - b) < 20), None)
        if name:
            self.taps[name] += 1
            if self.taps[name] == self.opens[name]:
                self.page = name
                self.waiting.remove(name)


class Renown:
    """「声名」的地区界面和其中的「惠赠」。regions 是 {地区: [(名称, 按钮上的字, 有没有红点)]}，一屏只放得下三张半。"""

    CARD, GAP, BUTTON = 230, 340, 518

    def __init__(self, regions, stubborn=False):
        # stubborn 是点了提交没有反应
        self.regions, self.stubborn = regions, stubborn
        self.page, self.region, self.at, self.popup = '主菜单', next(iter(regions)), 0, False
        self.given, self.missed, self.entered = [], [], 0

    @staticmethod
    def ready(cards):
        return any(dot and button == '提交物品' for _, button, dot in cards)

    def cards(self):
        for n, card in enumerate(self.regions[self.region][self.at :]):
            yield self.CARD + self.GAP * n, card

    def screen(self):
        img, words = np.zeros((720, 1280, 3), np.uint8), []
        if self.popup:
            words = [('获得物品', 640, 150), ('确认', 544, 586), ('使用消耗品', 740, 586)]
        elif self.page == '主菜单':
            words = [('UID', 100, 60), ('商店', 900, 300), ('声名', 150, 400)]
            if any(map(self.ready, self.regions.values())):
                mark(img, 184, 375)
        elif self.page == '声名':
            words = [('声名', 95, 19), ('惠赠', 900, 380), ('扬名', 900, 200)]
            if self.ready(self.regions[self.region]):
                mark(img, 940, 350)
            for n, (region, cards) in enumerate(self.regions.items()):
                words.append((region, 205 + 90 * n, 23))
                if region != self.region and self.ready(cards):
                    mark(img, 215 + 90 * n, 14)
        else:
            words = [('刷新', 1110, 590)]
            mark(img, 1150, 572)
            for x, (name, button, dot) in self.cards():
                words += [(name, x, 200), (button, x, self.BUTTON)] if x < 1200 else []
                if dot and x + 77 < 1200:
                    mark(img, x + 77, self.BUTTON - 18)
        img[-1, :4] = np.frombuffer(zlib.crc32(repr(words).encode()).to_bytes(4, 'little') * 3, np.uint8).reshape(4, 3)
        return Screen(img, [{'t': t, 'x': x / 1280, 'y': y / 720} for t, x, y in words])

    def click(self, x, y):
        near = lambda a, b, dx=60, dy=16: abs(x - a) <= dx and abs(y - b) <= dy
        back = near(24, 14, 8, 6)
        if self.popup and near(544, 586):
            self.popup = False
        elif self.page == '主菜单' and near(150, 400, 20, 20):
            self.page, self.entered = '声名', self.entered + 1
        elif self.page == '声名' and back:
            self.page = '主菜单'
        elif self.page == '声名' and near(900, 370, 60, 40):
            self.page, self.at = '惠赠', 0
        elif self.page == '声名' and (hit := next((r for n, r in enumerate(self.regions) if near(205 + 90 * n, 23, 40)), None)):
            self.region = hit
        elif self.page == '惠赠' and back:
            self.page = '声名'
        elif self.page == '惠赠' and (card := next((c for at, c in self.cards() if near(at, self.BUTTON) and c[1] == '提交物品'), None)):
            self.given.append((self.region, card[0]))
            if not self.stubborn:
                self.regions[self.region].remove(card)
                self.at, self.popup = max(0, min(self.at, len(self.regions[self.region]) - 3)), True
        else:
            self.missed.append((self.page, x, y))

    def scroll(self, dy):
        if self.page == '惠赠':
            self.at = max(0, min(self.at + (2 if dy < 0 else -2), len(self.regions[self.region]) - 3))


def on_the_fake(nodes, prefixes):
    """不等待，文字在假的画面上找。"""
    more = {name: dict(FAST) for name in nodes if name.startswith(prefixes)}
    for name in more:
        if (nodes[name].get('recognition') or {}).get('type') == 'OCR':
            more[name] |= reading(nodes[name])
    return more


class Hands(Counter):
    def screencap(self):
        self.shown = self.shop.screen()
        return self.shown.img

    def click(self, x, y):
        self.shop.click(x, y)
        return True

    def scroll(self, dx, dy):
        self.shop.scroll(dy)
        return True


class ClaimPipelineTest(unittest.TestCase):
    def run_from(self, entry, page, more):
        anticheat.tripped.clear()
        screen.look.key = claim.current[0] = None
        game, resource, tasker = Hands(page), Resource(), Tasker()
        resource.post_bundle(str(check.BASE)).wait()

        def beside(context, image, *spots):
            return [nearest_text(game.shown, x, y) for x, y in zip(spots[::2], spots[1::2])]

        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', lambda context: NS(read=lambda img, *_: list(game.shown.items))),
            patch.object(claim.RedDot, 'words', staticmethod(beside)),
        ):
            custom.register(resource, data)
            resource.register_custom_recognition('Words', Words(game))
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            self.game = game
            return tasker.post_task(entry, more).wait().succeeded


class ClaimEventsTest(ClaimPipelineTest):
    def claim(self, page):
        nodes = check.load([])[0]
        kind = lambda node: (node.get('recognition') or {}).get('type')
        more = {
            n: FAST | (NEVER if kind(v) in {'OCR', 'And'} or n == 'ClaimEventSubPage' else {})
            for n, v in nodes.items()
            if n.startswith(('Claim', 'Popup'))
        }
        for name in ('ClaimEventsPage', 'ClaimEventScroll'):
            more[name] = FAST | {'recognition': {'type': 'DirectHit'}}
        more['ClaimBackToMenu'] = FAST | {'next': []}
        return self.run_from('ClaimEventsPage', page, more)

    def test_every_marked_event_is_opened_once(self):
        """打开一个以后，下面那个可能就看不见了；再往下滚还有更多。"""
        for count, waiting in ((15, [1, 2, 9, 10]), (15, [14]), (24, [0, 8, 9, 13, 23]), (5, [4]), (9, [])):
            with self.subTest(count=count, waiting=waiting):
                page = Events(count, waiting)
                self.assertTrue(self.claim(page))
                self.assertEqual((page.opened, page.missed), (waiting, 0))


class ClaimCollectionsTest(ClaimPipelineTest):
    def claim(self, page):
        nodes = check.load([])[0]
        more = on_the_fake(nodes, ('Claim', 'Popup'))
        more['PopupGotItems'] = FAST | NEVER
        more['ClaimWedgesPage'] |= reading({'recognition': {'param': {'expected': ['魔之楔图鉴'], 'roi': [500, 78, 150, 36]}}})
        more['ClaimGalleryPage']['next'] = nodes['ClaimGalleryPage']['next'][:-1] + ['ClaimWedgesPage']
        more['ClaimBackToMenu']['next'] = []
        return self.run_from('ClaimGalleryPage', page, more)

    def test_every_marked_category_is_claimed_in_both_places(self):
        for gallery, wedges in ((['角色'], ['角色']), (['角色', '远程武器'], ['近战武器', '远程武器', '远程同律武器'])):
            with self.subTest(gallery=gallery, wedges=wedges):
                page = Collections(gallery, wedges)
                self.assertTrue(self.claim(page))
                self.assertEqual(page.claimed, [('陈列室', t) for t in gallery] + [('魔之匣', t) for t in wedges])
                self.assertEqual((page.missed, page.panel), ([], False))


class ClaimMissedTest(ClaimPipelineTest):
    def claim(self, **opens):
        more, said = on_the_fake(check.load([])[0], ('Claim', 'Popup', '__Claim')), []
        for name in opens:
            more[name] |= {'enabled': True, 'timeout': 200}
        more['PopupGotItems'] = FAST | NEVER
        more['SceneAnyEnterMainMenu'] = FAST | {'action': {'type': 'Click', 'param': {'target': [24, 14]}}, 'next': []}
        more['__ClaimFinish']['next'] = []
        pages = {'ClaimTraining': '历练', 'ClaimGuild': '协会', 'ClaimForge': '铸造'}
        with patch.object(claim, 'say', lambda context, text: said.append(text)):
            self.assertTrue(self.run_from('ClaimMain', Menu({pages[name]: when for name, when in opens.items()}), more))
        return said

    def test_pages_that_never_open_are_named(self):
        self.assertEqual(
            self.claim(ClaimTraining=1, ClaimGuild=0, ClaimForge=0),
            ['以下界面未能打开，请手动领取：协会、铸造。其他所选界面可领取的奖励均已领取'],
        )

    def test_a_page_that_opens_at_the_second_try_is_not_named(self):
        for when in (1, 2):
            with self.subTest(when):
                self.assertEqual(self.claim(ClaimTraining=1, ClaimForge=when), ['已检查所选界面，可领取的奖励均已领取'])


class ClaimRenownTest(ClaimPipelineTest):
    """提交惠赠会交出物品，默认开着。"""

    def claim(self, page, picked=None):
        """picked 是「范围」里勾选的，不写时用默认的。"""
        nodes = check.load([])[0]
        more = on_the_fake(nodes, ('Claim', 'Popup', '__Claim'))
        with open(check.ASSETS / 'tasks' / 'Claim.json', encoding='utf-8') as f:
            option = json.load(f)['option']['ClaimPages']
        for case in option['cases']:
            if case['name'] in (option['default_case'] if picked is None else picked):
                for name, what in case['pipeline_override'].items():
                    more[name] |= what
        parts = nodes['PopupGotItems']['recognition']['param']['all_of']
        words = [{'recognition': 'Custom', **reading({'recognition': {'param': part}})['recognition']['param']} for part in parts]
        more['PopupGotItems']['recognition'] = {'type': 'And', 'param': {'all_of': words, 'box_index': 1}}
        more['SceneAnyEnterMainMenu'] = FAST | {'action': {'type': 'Click', 'param': {'target': [24, 14]}}, 'next': []}
        more['__ClaimFinish']['next'] = []
        with patch.object(claim, 'say', lambda *_: None):
            return self.run_from('ClaimMain', page, more)

    def test_only_the_submit_buttons_are_clicked(self):
        gift = lambda *names: [(name, '提交物品', True) for name in names]
        first = [*gift('甲'), ('乙', '提交物品', False), ('丙', '追踪', True), *gift('丁', '戊', '己')]
        page = Renown({'冰湖城': first, '净界岛': gift('庚'), '龙莎要塞': [('辛', '提交物品', False)]})
        self.assertTrue(self.claim(page))
        want = {'冰湖城': ['乙', '丙'], '净界岛': [], '龙莎要塞': ['辛']}
        self.assertEqual({region: [c[0] for c in cards] for region, cards in page.regions.items()}, want)
        self.assertEqual(sorted(page.given), sorted([('冰湖城', name) for name in '甲丁戊己'] + [('净界岛', '庚')]))
        self.assertEqual((page.missed, self.game.keys, page.page, page.entered), ([], [], '主菜单', 1))

    def test_nothing_is_given_without_the_option(self):
        page = Renown({'冰湖城': [('甲', '提交物品', True)]})
        self.assertTrue(self.claim(page, picked=['ClaimTraining', 'ClaimGuild']))
        self.assertEqual((page.given, page.entered), ([], 0))

    def test_a_button_that_never_answers_does_not_go_on_forever(self):
        page = Renown({'冰湖城': [(name, '提交物品', True) for name in '甲乙丙丁戊']}, stubborn=True)
        self.assertTrue(self.claim(page))
        self.assertEqual((page.missed, page.page), ([], '主菜单'))
        # 三个位置各点 8 次，滚动 6 次，每滚动一次重新数
        self.assertLessEqual(len(page.given), 3 * 8 * 7)


if __name__ == '__main__':
    unittest.main()
