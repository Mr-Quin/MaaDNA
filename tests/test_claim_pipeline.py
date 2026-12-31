# 用真正的 MaaFramework 跑领奖流水线，界面是假的
import collections
import json
import os
import sys
import tempfile
import unittest
import zlib
from functools import partial
from types import SimpleNamespace as NS
from typing import NamedTuple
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
from tests.test_inventory_pipeline import Counter, Words, reading  # noqa: E402

FAST = {'pre_delay': 0, 'post_delay': 0, 'rate_limit': 0, 'post_wait_freezes': 0}
NEVER = {'recognition': {'type': 'Custom', 'param': {'custom_recognition': 'Never'}}}
ESC, SPACE = 27, 32
# 点击、按键和滚动加起来超过这么多次，就是停不下来了
ENDLESS = 400


class Thing(NamedTuple):
    """画面上的一样东西：字和它的位置，点了会怎样，红点在字的哪个方向，离字多远以内算点到。没有字的另外起名。"""

    text: str
    x: float
    y: float
    do: object = None
    dot: tuple = None
    reach: tuple = (50, 16)
    name: str = ''


class Page:
    """主菜单里的一个界面。left 是还没领的，under 是打开了的下一层，take 是按空格会做的事。"""

    def __init__(self, title, left=()):
        self.title, self.todo, self.under, self.game = title, set(left), None, None

    @property
    def left(self):
        return self.todo

    @property
    def heading(self):
        return self.under or self.title

    @property
    def take(self):
        return None

    @property
    def marked(self):
        """主菜单上有没有红点。"""
        return bool(self.left)

    def gain(self, what):
        """已经领过的，字还在，点了没有反应。"""
        if what in self.todo:
            self.todo.remove(what)
            self.game.got_items()

    def open(self, under):
        self.under = under

    def back(self):
        """从下一层退回来。已经在最外层时返回 False。"""
        inside, self.under = self.under, None
        return bool(inside)

    def scroll(self, dy):
        pass


class Tabs(Page):
    """一排页签和几个直接点的奖励。rows 是 {名称: (位置, 怎么领, 哪一项领过以后才有)}，一打开是第一项。"""

    def __init__(self, title, rows, dot=(40, -12)):
        super().__init__(title, rows)
        self.rows, self.dot, self.at = rows, dot, next(iter(rows))

    def ready(self, name):
        return name in self.left and self.rows[name][2] not in self.left

    def things(self):
        for name, (spot, _, _) in self.rows.items():
            if spot:
                yield Thing(name, *spot, partial(self.tap, name), self.dot if self.ready(name) else None)

    def tap(self, name):
        how = self.rows[name][1]
        if how == '空格':
            self.at = name
        elif how == '打开':
            self.todo.discard(name)
        elif self.ready(name):
            self.gain(name)

    @property
    def take(self):
        return partial(self.gain, self.at) if self.ready(self.at) else None


class Poems(Tabs):
    """领完见闻点数会升级，升级提示盖着画面，看不到红点，退出去才消失。"""

    levelled = False

    def ready(self, name):
        return super().ready(name) and not self.levelled

    def gain(self, what):
        super().gain(what)
        self.levelled = what == '转述见闻'

    def back(self):
        self.levelled = False
        return super().back()


class Collected(Page):
    """陈列室和魔之匣。两处的收集进度是同一个窗口，盖住了标题，Esc 关不掉。"""

    KINDS = {211: '角色', 269: '近战武器', 327: '远程武器', 385: '近战同律武器', 442: '远程同律武器'}

    def __init__(self, title, left):
        super().__init__(title, left)
        self.kind = '角色'

    @property
    def heading(self):
        return '' if self.under else self.title

    def things(self):
        look = lambda x, y, text, dot, reach: Thing(text, x, y, partial(self.open, '收集进度'), dot if self.left else None, reach)
        if self.under:
            yield Thing('收集进度', 220, 153)
            yield Thing('', 1079, 151, partial(self.open, None), reach=(12, 12))
            yield Thing('全部领取', 997, 552, partial(self.gain, self.kind))
            for y, kind in self.KINDS.items():
                yield Thing(kind, 210, y, partial(setattr, self, 'kind', kind), (134, -18) if kind in self.left else None, (170, 24))
        elif self.title == '陈列室':
            yield from (Thing('物件', 895, 566), look(160, 634, '收集进度', (-40, -24), (65, 20)))
        else:
            yield from (Thing('魔之楔任务', 283, 95), Thing('魔之楔图鉴', 573, 95), Thing('近战同律武器', 828, 148))
            yield from (Thing('铸造（可铸造：18）', 966, 364), look(213, 563, '收集奖励', (-70, -12), (40, 20)))

    def back(self):
        return bool(self.under)


class Renown(Page):
    """声名。regions 是 {地区: [惠赠里的 (名称, 按钮上的字, 有没有红点)]}，一屏只放得下三张半；left 是有等级奖励的地区。"""

    CARD, GAP, BUTTON = 230, 340, 518

    def __init__(self, regions, levels=()):
        super().__init__('声名', levels)
        self.regions, self.region, self.first, self.given = regions, next(iter(regions)), 0, []

    @property
    def left(self):
        return self.todo | {(region, name) for region in self.regions for name in self.ready(region)}

    def ready(self, region):
        return [name for name, button, dot in self.regions[region] if dot and button == '提交物品']

    def things(self):
        if self.under == '回馈':
            yield Thing('全部领取', 1050, 600, partial(self.gain, self.region))
        elif self.under == '惠赠':
            yield Thing('刷新', 1110, 590, dot=(40, -18))
            for n, (name, button, dot) in enumerate(self.regions[self.region][self.first :][:4]):
                x = self.CARD + self.GAP * n
                if x < 1200:
                    yield Thing(name, x, 200)
                    submit = partial(self.submit, (name, button, dot)) if button == '提交物品' else None
                    yield Thing(button, x, self.BUTTON, submit, (77, -18) if dot and x + 77 < 1200 else None, (60, 16))
        else:
            yield from (Thing('庶务', 909, 191), Thing('扬名', 907, 523, partial(self.open, '扬名')))
            yield Thing('惠赠', 988, 358, self.gifts, (40, -30) if self.ready(self.region) else None, (60, 40))
            yield Thing('', 410, 572, partial(self.open, '回馈'), (10, -12) if self.region in self.todo else None)
            for n, region in enumerate(self.regions):
                there = region != self.region and (self.ready(region) or region in self.todo)
                yield Thing(region, 160 + 55 * n, 23, partial(setattr, self, 'region', region), (10, -9) if there else None, (25, 16))

    def gifts(self):
        self.first = 0
        self.open('惠赠')

    def submit(self, card):
        self.given.append((self.region, card[0]))
        self.regions[self.region].remove(card)
        self.first = max(0, min(self.first, len(self.regions[self.region]) - 3))
        self.game.got_items('确认')

    def scroll(self, dy):
        if self.under == '惠赠':
            self.first = max(0, min(self.first + (2 if dy < 0 else -2), len(self.regions[self.region]) - 3))


class Event(Page):
    """一个活动右边的内容。words 是固定的字，stays 是红点一直都在，看过也不消失。"""

    def __init__(self, title, *words, left=(), stays=False):
        super().__init__(title, left)
        self.words, self.stays = words, stays

    def things(self):
        yield from self.words


class Login(Event):
    """七日签到。领过的点了会弹出物品说明，要点空白处关掉。"""

    CARDS = {day: (790 + 111 * ((day - 1) % 3), 317 + 142 * ((day - 1) // 3)) for day in range(1, 7)} | {7: (1116, 390)}

    def things(self):
        yield Thing('活动期间签到7日', 950, 200)
        if self.under:
            yield from (Thing('获取途径', 560, 300), Thing('', 1088, 216, self.back, None, (30, 30), '空白处'))
        for day, (x, y) in self.CARDS.items():
            yield Thing('', x, y, partial(self.tap, day), None, (45, 60))

    def tap(self, day):
        if day in self.left and not self.under:
            self.gain(day)
        else:
            self.open('物品说明')


class Offer(Event):
    """只有一个领奖的按钮。领完字还在。"""

    def things(self):
        [(text, x, y, dot)] = self.words
        yield from (Thing('累计签到7日', 700, 120), Thing(text, x, y, partial(self.gain, text), dot if self.left else None))


class Goals(Event):
    """文明博弈。两种博弈各有一个界面，按空格领取，前一天的积分在常规博弈的左下角领，领完字还在。"""

    def things(self):
        if self.under == '常规博弈':
            yield Thing('领取奖励', 218, 625, partial(self.gain, '积分'))
        elif not self.under:
            usual = (64, -10) if self.left & {'常规博弈', '积分'} else None
            yield from (Thing('常规博弈', 1089, 402), Thing('190/100', 1178, 402, partial(self.open, '常规博弈'), usual))
            yield Thing('挑战博弈', 1130, 470, partial(self.open, '挑战博弈'), (112, -10) if '挑战博弈' in self.left else None, (70, 16))

    @property
    def take(self):
        return partial(self.gain, self.under) if self.under in self.left else None


class Events(Page):
    """左边的活动列表。打开的那一个更高，打开时列表还会往回滚一点。"""

    TOP, BOTTOM, ROW, TALLER, NOTCH, BACK = 70, 590, 55.6, 16, 21, 48

    def __init__(self, *events):
        self.events, self.now, self.at, self.opened = events, events[0], 0, []
        super().__init__('活动')

    @property
    def left(self):
        return {(e.title, what) for e in self.events for what in e.left}

    @property
    def marked(self):
        return any(e.left or e.stays for e in self.events)

    @property
    def heading(self):
        return self.now.under if self.inside else self.title

    @property
    def inside(self):
        """文明博弈会离开活动列表，物品说明只是盖在上面。"""
        return isinstance(self.now, Goals) and self.now.under

    @property
    def take(self):
        return self.now.take

    def things(self):
        yield from self.now.things()
        if self.inside:
            return
        y = self.TOP - self.at
        for event in self.events:
            high = self.ROW + (self.TALLER if event is self.now else 0)
            if self.TOP <= y + high - 14 <= self.BOTTOM:
                yield Thing(event.title, 100, y + high - 14)
            if self.TOP <= y + 6 <= self.BOTTOM:
                dot = (88 if event is self.now else 46, 6 - high / 2) if event.left or event.stays else None
                yield Thing('', 120, y + high / 2, partial(self.show, event), dot, (90, high / 2))
            y += high
        yield Thing('限时', 95, 629)
        if self.at:
            # 上面还有带「!」的活动时，箭头也是红底的「!」
            yield Thing('', 100, 78, dot=(0, 0))

    def show(self, event):
        self.now, self.at = event, max(0, self.at - self.BACK)
        self.opened.append(event.title)

    def back(self):
        return self.now.back()

    def scroll(self, dy):
        most = max(0, self.ROW * len(self.events) + self.TALLER - (self.BOTTOM - self.TOP))
        self.at = min(most, max(0, self.at - dy / 120 * self.NOTCH))


class Game:
    """大世界、主菜单和 pages 里的界面。

    popups 是获得物品的弹窗轮流用的两种，late 是领取以后过几张图才弹出来。opens 是 {界面: 点第几次才打开}。
    dead 是点了没有反应的，unread 是认不出来的字，refresh 是主菜单出现几张图以后密函刷新。
    """

    TILES = {
        name: (120 + 110 * (n % 3), 300 + 95 * (n // 3))
        for n, name in enumerate(('历练', '协会', '吟游诗集', '声名', '铸造', '成就', '陈列室', '整备', '背包', '魔之匣'))
    }

    def __init__(self, *pages, popups=('空白', '确认'), late=0, opens=None, dead=(), unread=(), refresh=None):
        self.pages = {page.title: page for page in pages}
        self.popups, self.late, self.opens, self.refresh = list(popups), late, opens or {}, refresh
        self.dead, self.unread = dead, unread
        self.at, self.queue, self.taps, self.wrong = '大世界', [], collections.Counter(), []
        for page in pages:
            for each in (page, *getattr(page, 'events', ())):
                each.game = self

    def got_items(self, kind=None):
        if not kind:
            kind = self.popups[0]
            self.popups.append(self.popups.pop(0))
        self.queue.append([kind, self.late])

    def left(self):
        return {title: page.left for title, page in self.pages.items() if page.left}

    @property
    def popup(self):
        return self.queue[0][0] if self.queue and self.queue[0][1] <= 0 else None

    @property
    def page(self):
        return self.pages.get(self.at)

    def things(self):
        close = partial(self.queue.pop, 0) if self.queue else None
        if self.popup == '空白':
            return [Thing('获得物品', 640, 150), Thing('点击空白区域关闭', 640, 641, close)]
        if self.popup == '确认':
            return [Thing('获得物品', 640, 150), Thing('确认', 544, 586, close), Thing('使用消耗品', 740, 586)]
        if self.popup == '密函':
            return [Thing('密函委托已刷新', 640, 300), Thing('确定', 640, 430, close)]
        if self.at == '大世界':
            return [Thing('Lv.80', 80, 691)]
        if self.at == '主菜单':
            tiles = [Thing('UID', 100, 60), Thing('商店', 150, 231)]
            for name, page in self.pages.items():
                x, y = self.TILES.get(name, (326, 231))
                dot = (44, -26) if name == '活动' else (34, -25)
                tiles.append(Thing(name, x, y, partial(self.enter, name), dot if page.marked else None, (30, 30)))
            return tiles
        inside = [Thing(self.page.heading, 110, 20), Thing('', 24, 14, self.leave, None, (8, 6), '返回'), Thing('ESC', 1221, 698)]
        if self.page.take:
            inside.append(Thing('全部领取', 1120, 698))
        return [thing._replace(text='' if thing.text in self.unread else thing.text) for thing in (*inside, *self.page.things())]

    def screen(self):
        for waiting in self.queue[:1]:
            waiting[1] -= 1
        if self.refresh is not None and self.at == '主菜单':
            self.refresh -= 1
            if self.refresh < 0:
                self.queue.append(['密函', 0])
                self.refresh = None
        img, things = np.zeros((720, 1280, 3), np.uint8), self.things()
        for thing in things:
            if thing.dot:
                x, y = round(thing.x + thing.dot[0]), round(thing.y + thing.dot[1])
                cv2.circle(img, (x, y), 6, (30, 30, 230), -1)
                cv2.rectangle(img, (x, y - 3), (x, y + 3), (255, 255, 255), -1)
        words = [(thing.text, thing.x, thing.y) for thing in things if thing.text]
        # 画面不同才会重新识别
        img[-1, :4] = np.frombuffer(zlib.crc32(repr(words).encode()).to_bytes(4, 'little') * 3, np.uint8).reshape(4, 3)
        return Screen(img, [{'t': t, 'x': x / 1280, 'y': y / 720} for t, x, y in words])

    def enter(self, name):
        if self.taps[name] >= self.opens.get(name, 1):
            self.at = name

    def leave(self):
        if not self.page.back():
            self.at = '主菜单'

    def click(self, x, y):
        near = lambda t: abs(x - t.x) <= t.reach[0] and abs(y - t.y) <= t.reach[1]
        if hit := next((t for t in self.things() if t.do and near(t)), None):
            what = hit.text or hit.name
            self.taps[what] += 1
            if what not in self.dead:
                hit.do()
        elif not self.popup or any(t.text == '使用消耗品' and near(t) for t in self.things()):
            self.wrong.append((self.at, x, y))

    def key(self, code):
        if self.popup:
            return
        if code == SPACE and self.page and self.page.take:
            self.taps['空格'] += 1
            if '空格' not in self.dead:
                self.page.take()
        elif code == ESC and self.page:
            self.leave()
        elif code == ESC:
            self.at = '大世界' if self.at == '主菜单' else '主菜单'

    def scroll(self, dy):
        if self.page and not self.popup:
            self.page.scroll(dy)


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


class Player(Hands):
    """按键也交给假的游戏。停不下来的任务要能结束，测试才会失败而不是卡住。"""

    inputs = 0

    def count(self):
        self.inputs += 1
        if self.inputs == ENDLESS:
            self.tasker.post_stop()
        return True

    def click(self, x, y):
        return self.count() and super().click(x, y)

    def scroll(self, dx, dy):
        return self.count() and super().scroll(dx, dy)

    def click_key(self, keycode):
        self.shop.key(keycode)
        return self.count()


def on_the_fake(nodes, prefixes):
    """不等待，文字在假的画面上找，范围和要找的字还是节点自己的。"""

    def part(each):
        if isinstance(each, str) or each['recognition'] != 'OCR':
            return each
        return {'recognition': 'Custom', **reading({'recognition': {'param': each}})['recognition']['param']}

    more = {}
    for name, node in nodes.items():
        if name.startswith(prefixes):
            more[name], look = dict(FAST), node.get('recognition') or {}
            if look.get('type') == 'OCR':
                more[name] |= reading(node)
            elif look.get('type') == 'And':
                param = look['param'] | {'all_of': [part(each) for each in look['param']['all_of']]}
                more[name]['recognition'] = {'type': 'And', 'param': param}
    return more


def tabs():
    """历练、协会、吟游诗集、铸造和成就，都是按空格或点红点领。"""
    return [
        Tabs(
            '历练',
            {
                '每日': ((170, 118), '空格', None),
                '入门指南': ((280, 118), '空格', None),
                '备忘手记': ((410, 118), '空格', None),
                '完成度': ((240, 300), '点', None),
            },
        ),
        Tabs(
            '协会',
            {
                '协会任务': (None, '空格', None),
                '每日考察': ((110, 160), '空格', None),
                '每周考察': ((270, 160), '空格', None),
                '本周个人活跃': ((110, 520), '打开', None),
                '宝箱一': ((500, 625), '点', '本周个人活跃'),
                '宝箱二': ((1100, 625), '点', '本周个人活跃'),
            },
        ),
        # 转述见闻领到的点数攒够了，见闻报酬才有东西领
        Tabs('吟游诗集', {'见闻报酬': ((262, 20), '空格', '转述见闻'), '转述见闻': ((427, 18), '空格', None)}, dot=(50, -8)),
        Tabs('铸造', {'铸造完成': (None, '空格', None)}),
        Tabs('成就', {'甲': ((150, 200), '空格', None), '乙': ((150, 300), '空格', None), '丙': ((150, 600), '空格', None)}, dot=(60, -12)),
    ]


def gift(*names):
    return [(name, '提交物品', True) for name in names]


def renown():
    # 前三张都不能交，能交的要滚动才看得到
    first = [('甲', '提交物品', False), ('乙', '提交物品', False), ('丙', '追踪', True), *gift(*'丁戊己庚辛壬癸')]
    return Renown({'冰湖城': first, '净界岛': gift('庚'), '龙莎要塞': [('辛', '提交物品', False)]}, ['冰湖城', '龙莎要塞'])


def events():
    """游戏里各种活动。抽取活动和要玩家自己选的，红点一直都在。"""
    choose, talent = Thing('选择奖励', 1000, 500, dot=(50, -14)), Thing('升华天赋', 1000, 500, dot=(50, -14))
    return Events(
        Event('启行指南', Thing('前往', 1100, 300)),
        Event('铸音回廊', choose, Thing('编织一次', 1060, 690), stays=True),
        Login('愚人的喜剧', left=range(1, 8)),
        Offer('星耀巡游', ('全部领取', 420, 640, None), left=['全部领取']),
        Goals('文明博弈', left=['常规博弈', '积分', '挑战博弈']),
        Event('步入梦乡', talent, stays=True),
        Login('重返的喜剧', left=[3, 6]),
        Offer('恶作剧行动', ('领取', 1000, 500, (50, -14)), left=['领取']),
        Event('糖果梦工厂', choose, Thing('寻觅一次', 1060, 690), stays=True),
    )


def everything():
    kinds = Collected('陈列室', ['角色', '远程武器']), Collected('魔之匣', ['近战武器', '远程武器', '远程同律武器'])
    return [*tabs(), renown(), *kinds, events()]


class ClaimPipelineTest(unittest.TestCase):
    def claim(self, game, picked=None, timeouts=()):
        """picked 是「范围」里勾选的，不写时用默认的。timeouts 是预计等不到结果的节点，不用等很久。返回告诉用户的话。"""
        more, said = on_the_fake(check.load([])[0], ('Claim', '__Claim', 'Popup', 'Scene', '__Scene', 'In')), []
        for name in timeouts:
            more[name]['timeout'] = 50
        with open(check.ASSETS / 'tasks' / 'Claim.json', encoding='utf-8') as f:
            option = json.load(f)['option']['ClaimPages']
        for case in option['cases']:
            if case['name'] in (option['default_case'] if picked is None else picked):
                for name, what in case['pipeline_override'].items():
                    more[name] |= what
        anticheat.tripped.clear()
        screen.look.key = claim.current[0] = None
        player, resource, tasker = Player(game), Resource(), Tasker()
        player.tasker = tasker
        resource.post_bundle(str(check.BASE)).wait()

        def beside(context, image, *spots):
            return [claim.label(player.shown, x, y) for x, y in zip(spots[::2], spots[1::2])]

        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', lambda context: NS(read=lambda img, *_: list(player.shown.items))),
            patch.object(claim.RedDot, 'words', staticmethod(beside)),
            patch.object(claim, 'say', lambda context, text: said.append(text)),
            patch.object(screen, 'say', lambda context, text, **_: said.append(text)),
        ):
            custom.register(resource, data)
            resource.register_custom_recognition('Words', Words(player))
            self.assertTrue(player.post_connection().wait().succeeded)
            tasker.bind(resource, player)
            done = tasker.post_task('ClaimMain', more).wait().succeeded
        self.assertEqual((done, game.at, game.wrong), (True, '大世界', []), said)
        return said


ALL = ['已检查所选界面，可领取的奖励均已领取']
MISSED = '以下界面未能打开，请手动领取：%s。其他所选界面可领取的奖励均已领取'
NODES = {
    '历练': 'ClaimTraining',
    '协会': 'ClaimGuild',
    '吟游诗集': 'ClaimPoems',
    '声名': 'ClaimRenown',
    '铸造': 'ClaimForge',
    '成就': 'ClaimAchievement',
    '陈列室': 'ClaimGallery',
    '魔之匣': 'ClaimWedges',
    '活动': 'ClaimEvents',
}


class EveryPageTest(ClaimPipelineTest):
    def test_everything_is_claimed(self):
        """获得物品的弹窗有两种，哪一种都可能出现在每个界面上。"""
        for popups in (('空白', '确认'), ('确认', '空白')):
            with self.subTest(popups):
                game = Game(*everything(), popups=popups)
                self.assertEqual(self.claim(game), ALL)
                self.assertEqual(game.left(), {})
                self.assertEqual({name: game.taps[name] for name in NODES}, dict.fromkeys(NODES, 1))

    def test_only_the_picked_pages_are_opened(self):
        for picked in (list(NODES)[::2], list(NODES)[1::2]):
            with self.subTest(picked):
                game = Game(*everything())
                self.claim(game, picked=[NODES[name] for name in picked])
                self.assertEqual({name for name in NODES if game.taps[name]}, set(picked))

    def test_items_that_show_up_a_moment_later(self):
        for popups in (('空白', '确认'), ('确认', '空白')):
            with self.subTest(popups):
                game = Game(Collected('陈列室', ['角色']), Collected('魔之匣', ['角色']), events(), popups=popups, late=2)
                self.assertEqual((self.claim(game), game.left()), (ALL, {}))

    def test_items_that_show_up_after_leaving_the_page(self):
        game = Game(*everything(), popups=('确认', '空白'), late=2)
        self.assertEqual((self.claim(game), game.left()), (ALL, {}))

    def test_a_level_up_that_hides_the_red_dots(self):
        poems = tabs()[2]
        game = Game(Poems(poems.title, poems.rows, poems.dot), tabs()[3])
        self.assertEqual((self.claim(game), game.left(), game.taps['吟游诗集']), (ALL, {}, 2))

    def test_the_letters_refresh_while_the_main_menu_is_open(self):
        for refresh in range(8):
            with self.subTest(refresh):
                game = Game(tabs()[0], refresh=refresh)
                self.assertEqual((self.claim(game), game.left(), game.taps['确定']), (ALL, {}, 1))

    def test_every_marked_event_is_opened_once(self):
        """打开一个以后，下面那个可能就看不见了；再往下滚还有更多。"""
        for count, waiting in ((15, [1, 2, 9, 10]), (15, [14]), (24, [0, 8, 9, 13, 23]), (5, [4])):
            with self.subTest(count=count, waiting=waiting):
                names = [f'活动{chr(0x4E10 + n * 7)}{chr(0x5E10 + n)}' for n in range(count)]
                page = Events(*(Event(name, stays=n in waiting) for n, name in enumerate(names)))
                self.claim(Game(page))
                self.assertEqual(page.opened, [names[n] for n in waiting])


class StubbornTest(ClaimPipelineTest):
    def test_pages_that_never_open_are_named(self):
        """有的点了没有反应，有的打开了但认不出标题。"""
        dead, unread = ('历练', '吟游诗集', '铸造', '陈列室', '活动'), ('协会', '声名', '成就', '魔之楔图鉴')
        game = Game(*everything(), dead=dead, unread=unread)
        self.assertEqual(self.claim(game, timeouts=NODES.values()), [MISSED % '、'.join(NODES)])
        self.assertEqual({name: game.taps[name] for name in NODES}, dict.fromkeys(NODES, 2))

    def test_pages_that_open_at_the_second_try(self):
        game = Game(*everything(), opens=dict.fromkeys(NODES, 2))
        self.assertEqual((self.claim(game, timeouts=NODES.values()), game.left()), (ALL, {}))

    def test_what_does_not_answer_costs_nothing_else(self):
        """一处没有反应时到此为止，其他的照样领完。"""
        gallery, wedges = partial(Collected, '陈列室', ['角色']), partial(Collected, '魔之匣', ['角色'])
        offer = partial(Offer, '恶作剧行动', ('领取', 1000, 500, (50, -14)), left=['领取'])
        goals = partial(Goals, '文明博弈', left=['常规博弈', '积分'])
        for pages, more, left, timeouts in (
            ([tabs()[3], gallery()], {'dead': ['空格']}, {'铸造': {'铸造完成'}}, []),
            ([gallery(), wedges()], {'dead': ['收集进度']}, {'陈列室': {'角色'}}, ['ClaimGalleryProgress']),
            ([wedges(), Events(offer())], {'dead': ['收集奖励']}, {'魔之匣': {'角色'}}, ['ClaimWedgesProgress']),
            ([gallery(), Events(offer())], {'unread': ['全部领取']}, {'陈列室': {'角色'}}, ['ClaimCollectTab']),
            ([Renown({'冰湖城': gift('甲')}, ['冰湖城'])], {'dead': ['惠赠']}, {'声名': {('冰湖城', '甲')}}, ['ClaimRenownGift']),
            ([Renown({'冰湖城': []}, ['冰湖城']), gallery()], {'dead': ['返回']}, {}, []),
            ([Events(goals())], {'dead': ['返回']}, {}, []),
            ([Events(goals(), offer())], {'dead': ['空格']}, {'活动': {('文明博弈', '常规博弈')}}, []),
            ([Events(Login('愚人的喜剧'), offer())], {'dead': ['空白处']}, {}, []),
        ):
            with self.subTest(more, pages=[page.title for page in pages]):
                game = Game(*pages, **more)
                self.assertEqual((self.claim(game, timeouts=timeouts), game.left()), (ALL, left))


class ClaimRenownTest(ClaimPipelineTest):
    """提交惠赠会交出物品，默认开着。"""

    def test_only_the_submit_buttons_are_clicked(self):
        page = renown()
        self.claim(Game(page))
        want = {'冰湖城': ['甲', '乙', '丙'], '净界岛': [], '龙莎要塞': ['辛']}
        self.assertEqual({region: [c[0] for c in cards] for region, cards in page.regions.items()}, want)
        self.assertEqual(sorted(page.given), sorted([('冰湖城', name) for name in '丁戊己庚辛壬癸'] + [('净界岛', '庚')]))

    def test_every_region_with_a_level_reward(self):
        page = Renown({region: [] for region in '甲乙丙丁戊'}, '甲乙丙丁戊')
        self.claim(Game(page))
        self.assertEqual(page.left, set())

    def test_a_button_that_never_answers_does_not_go_on_forever(self):
        game = Game(Renown({'冰湖城': gift(*'甲乙丙丁戊')}), dead=['提交物品'])
        self.claim(game)
        # 三个位置各点 8 次，滚动 6 次，每滚动一次重新数
        self.assertLessEqual(game.taps['提交物品'], 3 * 8 * 7)


if __name__ == '__main__':
    unittest.main()
