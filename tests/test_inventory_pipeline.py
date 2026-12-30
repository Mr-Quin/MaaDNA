# 用真正的 MaaFramework 跑购买密函的流水线。商店是 test_inventory.py 里那个假的，文字识别换成它给出的文字
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import cv2
import numpy as np
from maa.controller import CustomController
from maa.custom_recognition import CustomRecognition
from maa.resource import Resource
from maa.tasker import Tasker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402
import custom  # noqa: E402
from custom import collect, inventory, screen  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.device.base import Screen  # noqa: E402
from src.inventory import letters as L  # noqa: E402
from tests.telling import Focus, Reports  # noqa: E402
from tests.test_inventory import Shop, item  # noqa: E402

# 游戏里各个按钮的位置
BUY, CANCEL, BLANK = (0.6, 0.726), (0.397, 0.726), (0.5, 0.89)
TABS = {(0.139, 0.19): L.CHARACTERS, (0.243, 0.19): L.WEAPONS}
BOXES = {(0.806, 0.856): L.UNFINISHED, (0.910, 0.856): L.NO_LETTERS}
STEPS = {(0.723, 0.602): 10, (0.673, 0.602): 1, (0.326, 0.602): -1, (0.277, 0.602): -10}
ALARM = '检测到游戏环境异常(4331003)'
# 付款前要核对的标题和按钮，换成游戏里别的窗口上会有的字
OTHER = {
    '__LetterPayTitle': '委托手册',
    '__LetterPayButton': '取消',
    '__ForgePayTitle': '加速铸造',
    '__ForgePayButton': '取消',
    '__BatchPayTitle': '加速铸造',
    '__BatchPayButton': '加速铸造',
    '__RecallPayTitle': '商店',
    '__RecallPayButton': '出战',
    '__SourcePayTitle': '第七根源',
    '__SourcePayButton': '已解锁',
}
QUICK = {'pre_delay': 0, 'post_delay': 0, 'repeat_delay': 0, 'rate_limit': 0}


class Counter(CustomController):
    """把点击和滚动交给假的商店。"""

    def __init__(self, shop):
        self.shop, self.keys, self.buys, self.got = shop, [], 0, False
        # 点「购买」以后不弹出获得物品的窗口；点「购买」没有反应
        self.silent, self.dead = False, False
        # 数字读对了就弹出反作弊提示；从那以后的点击
        self.alarm, self.after = None, []
        self.frames = 0
        super().__init__()

    def time(self):
        """每截一张图算过了 0.3 秒，等待就不用真的等。"""
        return self.frames * 0.3

    def taken(self, scr):
        """画面被截走。"""
        self.frames += 1
        if self.alarm and self.alarm():
            img = scr.img.copy()
            img[0, 0] = 255
            scr = Screen(img, [*scr.items, item(ALARM, 0.5, 0.5)])
        return scr

    def screencap(self):
        self.shown = self.taken(got_items() if self.got else self.shop.screen())
        return self.shown.img

    def click(self, x, y):
        shop, at = self.shop, (x / 1280, y / 720)
        near = lambda spot: abs(at[0] - spot[0]) < 0.02 and abs(at[1] - spot[1]) < 0.02
        if self.alarm and self.alarm():
            self.after.append(at)
        if self.got:
            self.got = not near(BLANK)
        elif shop.open:
            if near(BUY):
                self.buys += 1
                if not self.dead:
                    shop.do('pay', None)
                    self.got = not self.silent
            elif near(CANCEL):
                shop.do('close', None)
            else:
                shop.do('count', L.STEPS[next(diff for spot, diff in STEPS.items() if near(spot))])
        elif tab := next((tab for spot, tab in TABS.items() if near(spot)), None):
            shop.do('tab', (L.TABS[tab], L.TAB_Y))
        elif box := next((box for spot, box in BOXES.items() if near(spot)), None):
            shop.do('filter', box)
        else:
            shop.do('card', at)
        return True

    def scroll(self, dx, dy):
        self.shop.do('top' if dy > 0 else 'scroll', None)
        return True

    def click_key(self, keycode):
        self.keys.append(keycode)
        return True

    def connect(self):
        return True

    def request_uuid(self):
        return 'shop'

    def get_features(self):
        return 0

    def touch_move(self, *args):
        return True

    def start_app(self, intent):
        return False

    stop_app = input_text = key_down = key_up = touch_up = start_app

    def swipe(self, *args):
        return False

    touch_down = relative_move = shell = swipe

    def inactive(self):
        return True

    def inside(self):
        """界面里还打开着一层，Esc 先关掉它。"""
        return False


class Words(CustomRecognition):
    """代替文字识别：roi 里有没有要找的字。写了 shown 时，roi 里的字都当作是它。"""

    def __init__(self, game):
        self.game = game
        super().__init__()

    def analyze(self, context, argv):
        x, y, w, h = argv.roi
        want = json.loads(argv.custom_recognition_param)
        for i in self.game.shown.items:
            at = i['x'] * 1280, i['y'] * 720
            inside = x <= at[0] <= x + w and y <= at[1] <= y + h
            if inside and any(re.search(each, want['shown'] or i['t']) for each in want['expected']):
                return self.AnalyzeResult(box=(round(at[0]) - 2, round(at[1]) - 2, 4, 4), detail={})
        return None


def reading(node, shown=None):
    """节点原来的范围和文字，改成在假的画面上找。"""
    look = node['recognition']['param']
    if 'all_of' in look:
        inside = lambda part: isinstance(part, dict) and part['recognition'] == 'OCR'
        parts = [{'recognition': 'Custom', **sought(p, shown)} if inside(p) else p for p in look['all_of']]
        return {'recognition': {'type': 'And', 'param': {**look, 'all_of': parts}}}
    return {'recognition': {'type': 'Custom', 'param': sought(look, shown)}}


def sought(look, shown):
    return {'custom_recognition': 'Words', 'custom_recognition_param': {'expected': look['expected'], 'shown': shown}, 'roi': look['roi']}


ESC = 27
# 主菜单里各个入口的位置
ENTRIES = {'商店': (195, 230), '铸造': (202, 421), '整备': (195, 500), '魔之匣': (120, 585), '地图': (202, 584)}
# 弹窗上的字，第一个是标题，第二个是点了能关掉的
POPUPS = {
    '刷新': (('密函委托已刷新', 640, 330), ('确定', 640, 417)),
    '领取': (('获得物品', 640, 150), ('点击空白区域关闭', 640, 641)),
    '确认': (('获得物品', 640, 150), ('确认', 544, 586), ('使用消耗品', 740, 586)),
}


def texts(shade, *words):
    return Screen(np.full((720, 1280, 3), shade, np.uint8), [item(t, x / 1280, y / 720) for t, x, y in words])


class Walking:
    """混入各个 Hands。从大世界按 Esc 打开主菜单，点入口进去，再按 Esc 一层层退回来。

    at 是大世界、主菜单或某个入口的名称。popups 是进去以后依次盖上来的弹窗。
    """

    def __init__(self, page, at, popups=()):
        self.at, self.popups, self.popup = at, list(popups), None
        self.opened, self.missed, self.looks = [], [], 0
        super().__init__(page)

    def screencap(self):
        if self.at in ENTRIES and not self.popup:
            self.looks += 1
            if self.looks % 6 == 0 and self.popups:
                self.popup = self.popups.pop(0)
        if self.popup:
            self.shown = self.taken(texts(30 + list(POPUPS).index(self.popup), *POPUPS[self.popup]))
        elif self.at == '大世界':
            self.shown = self.taken(texts(60, ('Lv.80', 80, 691)))
        elif self.at == '主菜单':
            self.shown = self.taken(texts(70, ('UID', 100, 60), *((t, *spot) for t, spot in ENTRIES.items())))
        else:
            super().screencap()
            if not self.inside():
                self.shown = Screen(self.shown.img, [*self.shown.items, item('ESC返回', 0.965, 0.971)])
        return self.shown.img

    def click(self, x, y):
        near = lambda spot: abs(x - spot[0]) < 25 and abs(y - spot[1]) < 15
        if self.popup:
            closed = near(POPUPS[self.popup][1][1:])
            self.missed += [] if closed else [(self.popup, x, y)]
            self.popup = None if closed else self.popup
        elif self.at in ENTRIES:
            return super().click(x, y)
        elif self.at == '主菜单' and (name := next((n for n, spot in ENTRIES.items() if near(spot)), None)):
            self.at = name
            self.opened.append(name)
        else:
            self.missed.append((self.at, x, y))
        return True

    def click_key(self, keycode):
        if keycode != ESC:
            return super().click_key(keycode)
        self.keys.append(keycode)
        if self.at in ENTRIES and self.inside():
            self.page.back()
        elif not self.popup:
            self.at = {'大世界': '主菜单', '主菜单': '大世界'}.get(self.at, '主菜单')
        return True


def walking(hands, page, at, popups=()):
    return type('Walk', (Walking, hands), {})(page, at, popups)


def on_the_way(nodes):
    """从大世界到各个界面路上的节点：不等待，文字在假的画面上找。"""
    scenes = ('InForge', 'InLetterShop', 'InWedgeBook', 'InLoadout', 'InLoading')
    ways = ('Popup', 'SceneAny', '__Scene', '__ForgeMenu', '__ForgeOpen', '__Shop', '__WedgeBook', '__Loadout', *scenes)
    more = {}
    for name in nodes:
        if name.startswith(ways):
            look = nodes[name].get('recognition', {})
            words = look.get('type') == 'OCR' or 'all_of' in look.get('param', {})
            more[name] = {**QUICK, 'post_wait_freezes': 0, **(reading(nodes[name]) if words else {})}
    return more


def finished(tasker, entry, override):
    """运行一个任务。一直停不下来时把它停掉，算作失败。"""
    timer = threading.Timer(120, tasker.post_stop)
    timer.start()
    try:
        return tasker.post_task(entry, override).wait().succeeded
    finally:
        timer.cancel()


def got_items():
    return Screen(np.full((720, 1280, 3), 9, np.uint8), [item('获得物品', 0.5, 0.2), item('点击空白区域关闭', *BLANK)])


class BuyPipelineTest(unittest.TestCase):
    def run_task(self, shop, *cases, entry='LetterBuyMain', names='', buying=True, tamper=None, saved=None, more=None, game=None, **attach):
        anticheat.tripped.clear()
        inventory.desk.__init__()
        screen.look.key = None
        game, said = game or Counter(shop), []
        with open(check.ASSETS / 'tasks' / 'Inventory.json', encoding='utf-8') as f:
            options = json.load(f)['option']
        override = {}

        def add(changes):
            for node, what in changes.items():
                mine = override.setdefault(node, {})
                mine['attach'] = {**mine.get('attach', {}), **what.get('attach', {})}
                mine.update({k: v for k, v in what.items() if k != 'attach'})

        for option, case in [('LetterBuyMode', '直接购买' if buying else '只列出计划'), *cases]:
            add(next(c for c in options[option]['cases'] if c['name'] == case).get('pipeline_override', {}))
        add({'LetterBuyStart': {'attach': {'每种补到': '12', '最多使用线索': '150', '名称': names, **attach}}})
        nodes = check.load([])[0]
        for name in nodes:
            if name.startswith(('Letter', 'Inventory', '__Letter')):
                override.setdefault(name, {}).update(QUICK, timeout=60000)
        if isinstance(game, Walking):
            override |= on_the_way(nodes)
        else:
            override['InLetterShop'] = {'recognition': {'type': 'DirectHit'}}
            override['LettersFinish'].update(next=[])
        for node in ('__LetterPayButton', '__LetterPayTitle'):
            override[node] = reading(nodes[node])
        if tamper:
            override[tamper] = reading(nodes[tamper], OTHER[tamper])
        for node, what in (more or {}).items():
            override.setdefault(node, {}).update(what)
        resource, tasker = Resource(), Tasker()
        resource.post_bundle(str(check.BASE)).wait()

        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', lambda context: NS(read=lambda img, *_: list(game.shown.items))),
            patch.object(inventory, 'zoomed', lambda context, image, region: joined(game.shown, region)),
            patch.object(inventory, 'say', lambda context, text: said.append(text)),
            patch.object(screen, 'say', lambda context, text, **_: said.append(text)),
            patch.object(collect, 'FrameClock', lambda: screen.FrameClock(game.time)),
        ):
            path = os.path.join(data, 'inventory', 'inventory.json')
            if saved:
                os.makedirs(os.path.dirname(path))
                with open(path, 'w', encoding='utf-8') as f:
                    json.dump({'version': 1, **saved}, f)
            custom.register(resource, data)
            resource.register_custom_recognition('Words', Words(game))
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            tasker.add_context_sink(Focus(said))
            done = finished(tasker, entry, override)
            self.locked = os.path.exists(os.path.join(data, 'config', 'anticheat_stop'))
            self.saved = {}
            if os.path.exists(path):
                with open(path, encoding='utf-8') as f:
                    self.saved = json.load(f)
        # 在商店里按空格等于点「购买」
        self.assertEqual({*game.keys} - {ESC}, set())
        self.game, self.said = game, said
        return done


def joined(scr, region):
    return ''.join(i['t'] for i in sorted(scr.items_in(region), key=lambda i: i['x']))


def shop():
    return Shop(
        {L.CHARACTERS: [['甲甲', 5, 3, False], ['乙乙', 2, 0, False]], L.WEAPONS: [['丙丙', None, 0, False], ['丁丁', 3, 0, False]]}, 999
    )


MANY = [chr(0x4E10 + n) + chr(0x6E10 + n) for n in range(20)]


class LettersTest(BuyPipelineTest):
    def setUp(self):
        self.told = Reports(self)

    def test_buying_nothing_is_told_apart(self):
        self.assertTrue(self.run_task(shop()))
        read = [[(n, None, '种')] for n in range(5)]
        self.assertEqual((self.told.parts[:5], self.told.parts[5], self.told.parts[-1]), (read, [(0, 15, '张')], [(15, 15, '张')]))
        self.assertEqual(self.told.clear(), [])
        self.assertTrue(self.run_task(shop(), buying=False))
        self.assertEqual(self.told.clear(), ['plan'])
        plenty = Shop({L.CHARACTERS: [['甲甲', 5, 12, False]], L.WEAPONS: [['丙丙', 6, 12, False]]}, 999)
        self.assertTrue(self.run_task(plenty))
        self.assertEqual((list(self.told.parts), self.told.clear()), (read[:3], ['nothing']))
        poor = shop()
        poor.clues = 1
        self.assertTrue(self.run_task(poor))
        self.assertEqual((poor.paid, self.told.clear()), ([], ['short']))
        # 持有数没有读出来，不能说不用买
        unread = Shop({L.CHARACTERS: [['甲甲', 5, 3, False]], L.WEAPONS: [['丙丙', 6, 12, False]]}, 999)
        unread.misread['held'] = '？'
        self.assertTrue(self.run_task(unread))
        self.assertEqual((unread.paid, self.told.clear()), ([], []))
        self.assertIn('无法确定是否需要购买', ''.join(self.said))
        # 还没有持有清单时买指定的，没有总数
        self.assertTrue(self.run_task(shop(), ('LetterBuyTarget', '指定名称'), names='乙乙'))
        self.assertEqual((self.told.parts, self.told.results), ([], []))

    def test_buys_once_for_each_letter(self):
        s = shop()
        self.assertTrue(self.run_task(s))
        # 没有的先买，再按等级；一共最多花 150
        self.assertEqual(dict(s.paid), {'丙丙': 12, '甲甲': 3})
        self.assertEqual((self.game.buys, s.clues), (2, 849))
        self.assertEqual(self.saved['characters']['items']['甲甲']['letters'], 6)
        self.assertEqual(len(self.saved['bought']), 2)

    def test_from_the_world_and_back(self):
        """中途弹出密函刷新的提示和获得物品的窗口。打开商店时已经选中「角色」，列表停在最下面。"""
        for entry, paid in (('InventoryMain', {}), ('LetterBuyMain', {'乙乙': 12})):
            s = Shop({L.CHARACTERS: [['乙乙', 2, 0, False], *([name, 5, 12, False] for name in MANY[:14])]}, 999)
            s.tab, s.flags[L.UNFINISHED], s.row = L.CHARACTERS, True, 1
            game = walking(Counter, s, '大世界', ['刷新', '领取'])
            with self.subTest(entry):
                self.assertTrue(self.run_task(s, ('LetterBuyKinds', '角色'), entry=entry, game=game), self.said)
                self.assertEqual((len(self.saved['characters']['items']), dict(s.paid)), (15, paid))
                self.assertEqual((game.at, game.opened, game.popups, game.missed), ('大世界', ['商店'], [], []))

    def test_named_ones_at_both_ends_of_the_list(self):
        s = Shop({L.CHARACTERS: [[name, 5, 0, False] for name in MANY]}, 999)
        cases = ('LetterBuyTarget', '指定名称'), ('LetterBuyKinds', '角色')
        self.assertTrue(self.run_task(s, *cases, names=f'{MANY[-1]}、{MANY[0]}', 每种补到='2'), self.said)
        self.assertEqual(s.paid, [(MANY[-1], 2), (MANY[0], 2)])

    def test_the_icon_tells_the_level_when_the_text_does_not(self):
        """名称后面的罗马数字常常都读成 I，图标认得准。"""
        levels = {'甲甲': 0, '乙乙': 1, '丙丙': 2, '丁丁': 5, '戊戊': 6}
        s = Shop({L.CHARACTERS: [[name, level, 0, False] for name, level in levels.items()]}, 999)
        plain = s.screen

        def drawn():
            scr = plain()
            if not s.open:
                return scr
            icon = cv2.imread(str(check.BASE / 'image' / 'Inventory' / f'Level{s.open[1]}.png'))
            scr.img[244 : 244 + icon.shape[0], 540 : 540 + icon.shape[1]] = icon
            return Screen(scr.img, [i | {'t': f'持有数：0{s.open[0]}I？'} if '持有数' in i['t'] else i for i in scr.items])

        s.screen = drawn
        self.assertTrue(self.run_task(s, ('LetterBuyKinds', '角色'), buying=False), self.said)
        self.assertEqual({name: facts['level'] for name, facts in self.saved['characters']['items'].items()}, levels)

    def test_listing_the_plan_never_clicks_buy(self):
        s = shop()
        self.assertTrue(self.run_task(s, buying=False))
        self.assertEqual((self.game.buys, s.paid, s.clues), (0, [], 999))
        self.assertIn('可以购买：', ''.join(self.said))

    def test_owned_weapons_are_bought_only_when_asked_for(self):
        """丁丁已拥有，还没有达到五级熔炼。"""
        for cases, extra in (((), {}), ((('LetterBuyWeapons', '未达到五级熔炼'),), {'丁丁': 12})):
            s = shop()
            self.assertTrue(self.run_task(s, *cases, 最多使用线索='900'), self.said)
            self.assertEqual(dict(s.paid), {'丙丙': 12, '甲甲': 9, '乙乙': 12, **extra})

    def test_clues_to_keep_are_not_spent(self):
        s = shop()
        self.assertTrue(self.run_task(s, 最多使用线索='900', 保留线索='900'), self.said)
        # 窗口里只写够买 99 张，也就是至少有 990 个
        self.assertEqual((s.paid, s.clues), ([('丙丙', 9)], 909))

    def test_what_the_lists_already_know_is_used(self):
        """部件已齐的武器不再买。只看没升满的，不能把清单里已经升满的弄丢。"""
        recipe = {'name': '丙丙', 'batch': 1, 'plans': 1, 'owned': 0, 'coins': 1, 'ready': True, 'costs': [{'have': 1, 'need': 1}]}
        done = {'finished': True, 'owned': True, 'level': None, 'letters': None}
        saved = {'weapon_recipes': {'read_at': time.time(), 'items': [recipe]}, 'characters': {'read_at': 1, 'items': {'戊戊': done}}}
        s = shop()
        self.assertTrue(self.run_task(s, saved=saved), self.said)
        self.assertEqual(dict(s.paid), {'甲甲': 9, '乙乙': 6})
        self.assertIn('不再购买密函：丙丙', ''.join(self.said))
        self.assertEqual(set(self.saved['characters']['items']), {'甲甲', '乙乙', '戊戊'})
        self.assertEqual(self.saved['characters']['items']['戊戊'], done)

    def test_a_purchase_that_cannot_be_confirmed_is_not_repeated(self):
        """点了「购买」，没有弹出获得物品的窗口：可能买到了，也可能没有点上。"""
        for what in ('silent', 'dead'):
            game = Counter(shop())
            setattr(game, what, True)
            with self.subTest(what):
                self.assertFalse(self.run_task(game.shop, game=game, more={'LetterPay': {'timeout': 300}}))
                self.assertEqual((game.buys, self.told.clear()), (1, []))
                self.assertIn('请在游戏中确认是否购买成功', ''.join(self.said))

    def test_an_anti_cheat_message_stops_before_paying(self):
        s = shop()
        game = Counter(s)
        # 先买的甲甲已经调好张数，正要点「购买」
        game.alarm = lambda: bool(s.open) and s.count == 3
        self.addCleanup(anticheat.tripped.clear)
        self.assertFalse(self.run_task(s, game=game))
        self.assertEqual((s.count, game.after, s.paid), (3, [], []))
        self.assertTrue(anticheat.tripped.is_set() and self.locked)
        self.assertIn('已停止并锁定所有任务', self.said[-1])

    def test_named(self):
        s = shop()
        self.assertTrue(self.run_task(s, ('LetterBuyTarget', '指定名称'), names='乙乙、没有'))
        self.assertEqual((s.paid, self.game.buys), ([('乙乙', 12)], 1))
        self.assertIn('「没有」', ''.join(self.said))

    def test_named_ones_that_were_not_bought_say_why(self):
        """一个的持有数没有读出来，另一个是线索不够。"""
        s = shop()
        s.clues, screen_of = 5, s.screen

        def blurred():
            s.misread = {'held': '？'} if s.open and s.open[0] == '甲甲' else {}
            return screen_of()

        s.screen = blurred
        self.assertTrue(self.run_task(s, ('LetterBuyTarget', '指定名称'), names='甲甲、乙乙'), self.said)
        self.assertEqual((s.paid, self.told.clear()), ([], ['short']))
        self.assertIn('「甲甲」的数量未读出，已跳过', self.said)
        self.assertIn('「乙乙」未购买：线索不足，或已达到使用上限', self.said)

    def test_a_missing_name_is_asked_for(self):
        self.assertFalse(self.run_task(shop(), ('LetterBuyTarget', '指定名称')))
        self.assertIn('请先展开', ''.join(self.said))

    def test_nothing_is_paid_when_the_button_or_the_title_is_wrong(self):
        for node in ('__LetterPayButton', '__LetterPayTitle'):
            s = shop()
            self.assertFalse(self.run_task(s, tamper=node, more={'LettersLoop': {'timeout': 5000}}))
            # 停在调好张数的窗口上
            self.assertEqual((self.game.buys, s.paid, s.open[0], s.count), (0, [], '甲甲', 3))
            self.assertIn('长时间没有进展', self.said[-2])

    def test_a_bug_in_reading_stops_at_once_and_says_so(self):
        s = shop()
        with patch.object(L, 'read_offer', side_effect=KeyError('名称')):
            self.assertFalse(self.run_task(s))
        self.assertIn('程序内部错误。任务已停止，请在游戏中确认', self.said)
        self.assertEqual(s.paid, [])


if __name__ == '__main__':
    unittest.main()
