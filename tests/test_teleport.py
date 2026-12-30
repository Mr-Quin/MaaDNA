# 传送：读地图的函数、每一步的决定，和真正的 MaaFramework 跑的流水线。地图是假的
import itertools
import json
import os
import sys
import tempfile
import time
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
from custom import screen, teleport  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.device.base import Screen  # noqa: E402
from src.nav import teleport as T  # noqa: E402
from tests.telling import Focus  # noqa: E402
from tests.test_inventory_pipeline import ALARM, Counter, finished  # noqa: E402

CITY = {'甲镇': (400, 300), '乙塔': (520, 420), '丙桥': (700, 250), '丁港': (900, 500), '戊坡': (1500, 380)}
AREAS = {
    '冰湖城东区': {'region': '冰湖城周边', 'points': {}},
    '冰湖城下水道': {'region': '冰湖城周边', 'points': {}},
    '净界岛': {'region': '净界岛', 'points': {}},
    '龙莎要塞': {'region': '龙莎要塞', 'points': {}},
    '阿尔卡诺山': {'region': '阿尔卡诺山', 'points': {}},
}
AT = {
    '冰湖城东区': CITY,
    '冰湖城下水道': {'闸门': (300, 300)},
    '净界岛': {'神秘遗迹顶层': (640, 200)},
    '龙莎要塞': {},
    '阿尔卡诺山': {'山脚': (640, 300)},
}


class Atlas:
    """假的地图。covered 是被别的图标挡住的，near 是和别的图标叠在一起的，locked 是没解锁的。"""

    # 区域列表显示到哪里
    bottom = 0.48

    def __init__(self, area='净界岛', covered=(), near=(), locked=(), standing=None, dead=(), world=False, edge=None, lost=0, stuck=False):
        self.area, self.view, self.shift, self.far = area, 'world' if world else 'map', (0, 0), False
        self.covered, self.near, self.locked, self.standing, self.dead = covered, near, locked, standing, dead
        self.open, self.region, self.gone, self.marks, self.clicks = None, None, None, 0, 0
        self.went, self.loads, self.loaded = 0, True, 0.9
        # 地图最多能移动多少
        self.edge = edge
        # 前几次点传送点没有反应
        self.lost, self.stuck = lost, stuck

    def spots(self):
        return {n: (x - self.shift[0], y - self.shift[1]) for n, (x, y) in AT[self.area].items()}

    def screen(self):
        img = np.full((720, 1280, 3), 150, np.uint8)
        words = []
        put = lambda t, x, y: words.append({'t': t, 'x': x, 'y': y})
        if self.gone:
            # 先回到原来的地方，过一会儿才开始加载
            past = time.monotonic() - self.went
            if past > 0.1 and not (self.loads and 0.3 < past < self.loaded):
                put('Lv.80', 0.0625, 0.96)
            img[:20] = int(past * 100) % 250
            return Screen(img, words)
        if self.view != 'list':
            for name, (x, y) in self.spots().items():
                if 10 < x < 1270 and 20 < y < 700 and name != self.standing:
                    color = (200, 200, 200) if name in self.locked else (230, 100, 40)
                    cv2.rectangle(img, (x - 4, y - 11), (x + 4, y + 11), color, -1)
        if self.view in ('map', 'world', 'choice'):
            put('世界地图', 0.15, 0.026)
            put('区域地图', 0.32, 0.027)
        put('ESC返回', 0.965, 0.971)
        if self.view == 'map':
            put('缩放 添加标记前往任务/当前位置', 0.818, 0.968)
            put(self.area, 0.934, 0.872)
            img[270:450, 41:46] = 150
            y = 432 if self.far else 360
            img[y - 5 : y + 6, 41:46] = 5
        elif self.view == 'world':
            put('冰湖城周边', 0.408, 0.295)
            put('龙莎要塞', 0.48, 0.582)
        elif self.view == 'list':
            put('选择区域', 0.769, 0.033)
            for text, y in self.rows():
                if y < self.bottom:
                    put(text, 0.81, y)
        elif self.view == 'panel':
            put(self.open, 0.8, 0.651)
            put('综合历练I', 0.8, 0.722)
            if self.open in self.locked:
                put('尚未记录当前地点', 0.85, 0.81)
                put('追踪', 0.85, 0.858)
            else:
                put('传送', 0.85, 0.858)
        elif self.view == 'quest':
            put('一场误会', 0.8, 0.3)
            put('前往附近', 0.85, 0.86)
        elif self.view == 'marker':
            put('已标记：21/199', 0.85, 0.817)
            put('确认标记', 0.85, 0.864)
        elif self.view == 'choice':
            x, y = self.spots()[self.open]
            put('灵鸟回声·扼守（丁港）', x / 1280 + 0.1, y / 720 + 0.12)
            put(self.open, x / 1280 + 0.1, y / 720 + 0.19)
        # 文字没有画出来，但是文字变了画面也要跟着变
        img[700:, 600:] = zlib.crc32(repr(words).encode()) % 251
        return Screen(img, words)

    def rows(self):
        y = 0.127
        for region in dict.fromkeys(a['region'] for a in AREAS.values()):
            yield region, y
            y += 0.083
            if region == self.region:
                for area in (n for n, a in AREAS.items() if a['region'] == region):
                    # 选中的一行是白底，读不出来
                    yield ('' if area == self.area else area), y
                    y += 0.065

    def click(self, x, y):
        self.clicks += 1
        near = lambda at: abs(at[0] - x) < 0.04 and abs(at[1] - y) < 0.025
        if self.view == 'world' and near((0.32, 0.027)):
            self.view = 'map'
        elif self.view == 'list':
            for text, at in list(self.rows()):
                if text and near((0.81, at)):
                    if (
                        text in AREAS
                        and self.region == AREAS[text]['region']
                        and (text != self.region or at > 0.13 and at != self.header())
                    ):
                        self.area, self.shift, self.far = text, (0, 0), False
                    else:
                        self.region = None if self.region == text else text
                    return
        elif self.view == 'panel' and near((0.86, 0.858)) and self.open not in self.locked:
            if not self.stuck:
                self.gone, self.went = self.open, time.monotonic()
        elif self.view == 'choice':
            at = self.spots()[self.open]
            if near((at[0] / 1280 + 0.1, at[1] / 720 + 0.19)):
                self.view = 'panel'
        elif self.view == 'map' and near((0.934, 0.875)):
            self.view, self.region = 'list', AREAS[self.area]['region']
        elif self.view == 'map':
            self.touch(x * 1280, y * 720)

    def header(self):
        return next(at for text, at in self.rows() if text == self.region)

    def touch(self, x, y):
        hit = next((n for n, (a, b) in self.spots().items() if abs(a - x) < 9 and abs(b - y) < 14), None)
        if hit in self.dead:
            return
        if hit and self.lost:
            self.lost -= 1
            return
        if not hit:
            self.view = 'marker'
        elif hit in self.covered and y < self.spots()[hit][1] + 5:
            self.view = 'quest'
        else:
            a, b = AT[self.area][hit]
            self.view, self.open = 'choice' if hit in self.near else 'panel', hit
            if self.view == 'panel':
                self.shift = a - 640, b - 360
                if self.edge:
                    self.shift = tuple(max(-self.edge, min(self.edge, v)) for v in self.shift)

    def back(self):
        self.view = 'closed' if self.view in ('map', 'world') else 'map'

    def zoom(self):
        self.far = self.view == 'map' or self.far


def go(game, area, name, known=None, limit=400):
    """不用流水线走一遍，返回 Trip。同一帧里像流水线那样每一步都问一次。"""
    now = [0]
    areas = {k: {**a, 'points': (known or {}) if k == area else {}} for k, a in AREAS.items()}
    with patch.object(T, 'AREAS', areas), patch.object(T, 'REGIONS', tuple(dict.fromkeys(a['region'] for a in areas.values()))):
        trip = T.Trip(area, name, now=lambda: now[0])
        trip.steps = []
        for _ in range(limit):
            now[0] += 0.4
            page = T.read_page(game.screen())
            found = [trip.step(page) for _ in range(10)]
            assert len(set(found)) == 1, found
            if not found[0]:
                continue
            step, spot = found[0]
            trip.take(step, page)
            trip.steps.append(step)
            if step == 'stop':
                break
            if step == 'back':
                game.back()
            elif step == 'zoom':
                game.zoom()
            else:
                game.click(*spot)
            if game.gone:
                break
    return trip


class TripTest(unittest.TestCase):
    def test_goes_there(self):
        for name in CITY:
            game = Atlas()
            trip = go(game, '冰湖城东区', name)
            self.assertEqual((game.gone, trip.problem), (name, None))

    def test_known_places_save_clicks(self):
        # 记着的位置和这一次打开地图时差了一段
        known = {n: (x - 137, y + 52) for n, (x, y) in CITY.items()}
        game = Atlas()
        trip = go(game, '冰湖城东区', '丁港', known)
        self.assertEqual((game.gone, trip.steps.count('look')), ('丁港', 1))
        # 屏幕外的先点一个离它最近的
        trip = go(game := Atlas(), '冰湖城东区', '戊坡', known)
        self.assertEqual((game.gone, trip.steps.count('look')), ('戊坡', 2))

    def test_standing_on_it(self):
        known = {n: (x + 30, y) for n, (x, y) in CITY.items()}
        game = Atlas(standing='乙塔')
        go(game, '冰湖城东区', '乙塔', known)
        self.assertEqual(game.gone, '乙塔')

    def test_wrong_known_places(self):
        known = dict(zip(CITY, list(CITY.values())[1:] + [CITY['甲镇']]))
        for name in CITY:
            game = Atlas()
            go(game, '冰湖城东区', name, known)
            self.assertEqual(game.gone, name)

    def test_other_icons_in_the_way(self):
        for name in CITY:
            game = Atlas(covered=('乙塔', '丙桥'), near=('甲镇',))
            trip = go(game, '冰湖城东区', name)
            self.assertEqual((game.gone, trip.problem), (name, None))

    def test_map_stops_at_its_edge(self):
        for name in ('甲镇', '乙塔', '丙桥', '丁港'):
            game = Atlas(edge=60, covered=('丙桥',))
            trip = go(game, '冰湖城东区', name)
            self.assertEqual((game.gone, trip.problem), (name, None))
        trip = go(Atlas(edge=60), '冰湖城东区', '戌坡岭')
        self.assertEqual({n: p for n, p in trip.names.items()}, {n: CITY[n] for n in ('甲镇', '乙塔', '丙桥', '丁港')})

    def test_names_that_differ_by_one_character(self):
        for area, places in T.AREAS.items():
            for name in places['points']:
                same = [other for other in places['points'] if T.is_point(other, name, places['points'])]
                self.assertEqual(same, [name], area)
        points = T.AREAS['冰湖城东区']['points']
        self.assertTrue(T.is_point('冰湖城外围厂场', '冰湖城外围广场', points))
        self.assertFalse(T.is_point('神秘遗迹中层', '神秘遗迹顶层', ['神秘遗迹顶层', '神秘遗迹中层']))

    def test_takes_no_neighbour_with_a_similar_name(self):
        twins = {'神秘遗迹中层': (400, 300), '神秘遗迹顶层': (520, 420)}
        with patch.dict(AT, 净界岛=twins):
            game = Atlas(locked=('神秘遗迹顶层',))
            trip = go(game, '净界岛', '神秘遗迹顶层', twins)
            self.assertIsNone(game.gone)
            self.assertIn('尚未解锁', trip.problem)

    def test_standing_on_the_only_one(self):
        with patch.dict(AT, 龙莎要塞={'下水道': (640, 360)}):
            game = Atlas(area='龙莎要塞', standing='下水道')
            go(game, '龙莎要塞', '下水道')
            self.assertEqual(game.gone, '下水道')

    def test_a_lost_click(self):
        game = Atlas(lost=1)
        go(game, '冰湖城东区', '丁港')
        self.assertEqual(game.gone, '丁港')
        trip = go(Atlas(dead=('乙塔',)), '冰湖城东区', '乙塔')
        self.assertIn('另有 1 个传送点点击后没有反应', trip.problem)

    def test_a_covered_one_does_not_end_the_search(self):
        game = Atlas(covered=('乙塔',))
        touch = game.touch
        # 被挡住的下半部分点了也没有反应
        game.touch = lambda x, y: (
            None if abs(y - game.spots()['乙塔'][1] - T.FOOT) < 2 and abs(x - game.spots()['乙塔'][0]) < 9 else touch(x, y)
        )
        go(game, '冰湖城东区', '戊坡')
        self.assertEqual(game.gone, '戊坡')

    def test_region_with_the_same_name(self):
        game = Atlas(area='冰湖城东区')
        go(game, '净界岛', '神秘遗迹顶层')
        self.assertEqual(game.gone, '神秘遗迹顶层')

    def test_region_pushed_off_the_list(self):
        game = Atlas(area='冰湖城东区')
        trip = go(game, '阿尔卡诺山', '山脚')
        self.assertEqual((game.gone, trip.problem), ('山脚', None))

    def test_from_the_world_map(self):
        game = Atlas(area='冰湖城东区', world=True)
        go(game, '冰湖城东区', '甲镇')
        self.assertEqual(game.gone, '甲镇')

    def test_not_there(self):
        game = Atlas()
        trip = go(game, '冰湖城东区', '戌坡岭')
        self.assertIsNone(game.gone)
        for name in CITY:
            self.assertIn(name, trip.problem)

    def test_locked(self):
        game = Atlas(locked=('丙桥',))
        self.assertIn('可能尚未解锁', go(game, '冰湖城东区', '丙桥').problem)
        self.assertEqual(go(Atlas(locked=('丙桥',)), '冰湖城东区', '丙桥', CITY).problem, '传送点「丙桥」尚未解锁')
        self.assertIsNone(game.gone)

    def test_nothing_unlocked(self):
        self.assertIn('没有找到已解锁的传送点', go(Atlas(), '龙莎要塞', '中央控制室').problem)

    def test_dead_clicks_end(self):
        game = Atlas(area='冰湖城东区', dead=tuple(CITY))
        self.assertTrue(go(game, '冰湖城东区', '甲镇').problem)
        game = Atlas()
        with patch.object(game, 'click', lambda x, y: None):
            self.assertTrue(go(game, '冰湖城东区', '甲镇').problem)
        game = Atlas(area='冰湖城东区')
        with patch.object(game, 'zoom', lambda: None):
            self.assertTrue(go(game, '冰湖城东区', '甲镇').problem)

    def test_frames_that_cannot_be_read_are_waited_out(self):
        game, frames = Atlas(), itertools.count()
        full, blank = game.screen, Screen(np.zeros((720, 1280, 3), np.uint8), [])
        game.screen = lambda: blank if next(frames) % 4 < 2 else full()
        go(game, '冰湖城东区', '丁港')
        self.assertEqual(game.gone, '丁港')

    def test_a_map_whose_name_is_unreadable_ends(self):
        game = Atlas(area='冰湖城东区')
        full = game.screen
        # 右下角的区域名称一直读不出来
        game.screen = lambda: (lambda scr: Screen(scr.img, [i for i in scr.items if i['x'] != 0.934]))(full())
        trip = go(game, '冰湖城东区', '丁港')
        self.assertIsNone(game.gone)
        self.assertTrue(trip.problem)


class StepTest(unittest.TestCase):
    def setUp(self):
        self.now = 10
        self.trip = T.Trip('冰湖城东区', '丁港', now=lambda: self.now)

    def test_the_old_screen_right_after_a_click_is_not_acted_on(self):
        page = T.Page('marker')
        self.trip.take('look', page)
        self.now += 0.4
        self.assertIsNone(self.trip.step(page))
        self.now += 0.2
        self.assertEqual(self.trip.step(page)[0], 'back')

    def test_a_description_that_is_still_coming_in_is_waited_for(self):
        self.trip.at = self.now - 1
        self.assertIsNone(self.trip.step(T.Page('panel', ready=True)))
        self.assertIsNone(self.trip.step(T.Page('panel', name='丁港')))
        self.assertEqual(self.trip.step(T.Page('panel', name='丁港', ready=True))[0], 'go')

    def test_a_description_without_the_button_ends(self):
        self.trip.at = self.now - 4
        self.assertEqual(self.trip.step(T.Page('panel', name='丁港'))[0], 'stop')
        self.assertIn('没有「传送」', self.trip.problem)

    def test_a_list_without_the_region_ends(self):
        self.trip.at = self.now - 4
        self.assertEqual(self.trip.step(T.Page('list', rows=(('其他地方', 0.81, 0.2),)))[0], 'stop')
        self.assertIn('区域列表中没有「冰湖城周边」', self.trip.problem)


class Hands(Counter):
    def __init__(self, game):
        super().__init__(game)
        self.game = game

    def screencap(self):
        self.shown = self.game.screen()
        return self.shown.img

    def click(self, x, y):
        self.game.click(x / 1280, y / 720)
        return True

    def scroll(self, dx, dy):
        self.game.zoom()
        return True

    def click_key(self, keycode):
        self.keys.append(keycode)
        self.game.back()
        return True


class PipelineTest(unittest.TestCase):
    def run_task(self, game, area, name, **more):
        anticheat.tripped.clear()
        teleport.ROUTE.start(None)
        screen.look.key = None
        hands, said = Hands(game), []
        override = {n: {'post_delay': 0, 'rate_limit': 0, 'timeout': 6000} for n in check.load([])[0] if n.startswith('Teleport')}
        override['TeleportStart']['attach'] = {'区域': area, '传送点': name}
        override['InMap'] = {'recognition': {'type': 'DirectHit'}}
        resource, tasker = Resource(), Tasker()
        resource.post_bundle(str(check.BASE)).wait()

        tell = lambda context, text, **_: said.append(text)
        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', lambda context: NS(read=lambda img, *_: list(hands.shown.items))),
            patch.object(teleport, 'say', tell),
            patch.object(teleport, 'LOADING', 0.2),
            patch.object(screen, 'say', tell),
            patch.multiple(T, AREAS=AREAS, CALM=0, OPEN_WAIT=0.6),
        ):
            custom.register(resource, data)
            for node, what in more.items():
                override.setdefault(node, {}).update(what)
            self.assertTrue(hands.post_connection().wait().succeeded)
            tasker.bind(resource, hands)
            tasker.add_context_sink(Focus(said))
            done = finished(tasker, 'TeleportMain', override)
            self.locked = os.path.exists(os.path.join(data, 'config', 'anticheat_stop'))
        self.said = '\n'.join(said)
        return done

    def test_goes_there(self):
        game = Atlas(covered=('乙塔',), near=('丙桥',))
        self.assertTrue(self.run_task(game, '冰湖城东区', '丙桥'), self.said)
        self.assertEqual((game.gone, self.said), ('丙桥', '已传送到「丙桥」（冰湖城东区）'))

    def test_waits_for_the_loading_page(self):
        game = Atlas(area='冰湖城东区')
        self.assertTrue(self.run_task(game, '冰湖城东区', '丙桥'), self.said)
        self.assertGreaterEqual(time.monotonic() - game.went, 0.9)

    def test_no_loading_page_when_already_there(self):
        game = Atlas(area='冰湖城东区')
        game.loads = False
        self.assertTrue(self.run_task(game, '冰湖城东区', '丙桥', TeleportWait={'timeout': 1500}), self.said)
        self.assertIn('已传送到「丙桥」', self.said)

    def test_the_teleport_button_does_nothing(self):
        game = Atlas(area='冰湖城东区', stuck=True)
        self.assertFalse(self.run_task(game, '冰湖城东区', '丙桥', TeleportWait={'timeout': 1500}))
        self.assertNotIn('已传送', self.said)
        self.assertIn('点击「传送」后没有开始加载', self.said)

    def test_a_loading_page_that_never_ends_has_its_own_message(self):
        game = Atlas(area='冰湖城东区')
        game.loaded = float('inf')
        self.assertFalse(self.run_task(game, '冰湖城东区', '丙桥', TeleportLoading={'timeout': 300}))
        self.assertIn('90 秒内未返回大世界', self.said)

    def test_an_anti_cheat_message_while_loading_stops_everything(self):
        self.addCleanup(anticheat.tripped.clear)
        game = Atlas(area='冰湖城东区')
        game.loaded, screen_of = float('inf'), game.screen

        def shown():
            scr = screen_of()
            if not game.gone or time.monotonic() - game.went < 0.6:
                return scr
            return Screen(255 - scr.img, [*scr.items, {'t': ALARM, 'x': 0.5, 'y': 0.5}])

        game.screen = shown
        self.assertFalse(self.run_task(game, '冰湖城东区', '丙桥', TeleportLoading={'timeout': 3000}))
        self.assertTrue(self.locked)
        self.assertIn('已停止并锁定所有任务', self.said)

    def test_going_round_in_circles_ends(self):
        """每次点击都有反应，但总是回到同一步：点区域名称或「区域地图」打开了标记，或者关掉说明后地图又放大了。"""
        label, tab, zoom = Atlas(), Atlas(world=True), Atlas(area='冰湖城东区')
        for game in (label, tab):
            game.click = lambda x, y, game=game: vars(game).update(view='marker', clicks=game.clicks + 1)
        tab.back = lambda: setattr(tab, 'view', 'world')
        zoom.back = lambda: vars(zoom).update(view='map', far=False)
        for name, game in (('list', label), ('tab', tab), ('zoom', zoom)):
            with self.subTest(name):
                self.assertFalse(self.run_task(game, '冰湖城东区', '戌坡岭', TeleportLoop={'timeout': 400}))
                self.assertEqual(game.clicks, 10)
                self.assertIn('在地图界面长时间没有进展', self.said)

    def test_from_the_world_map(self):
        game = Atlas(area='冰湖城东区', world=True)
        self.assertTrue(self.run_task(game, '冰湖城东区', '甲镇'), self.said)
        self.assertEqual(game.gone, '甲镇')

    def test_a_map_that_cannot_be_read_ends_with_a_message(self):
        game = Atlas()
        game.click = lambda x, y: setattr(game, 'screen', lambda: Screen(np.zeros((720, 1280, 3), np.uint8), []))
        self.assertFalse(self.run_task(game, '冰湖城东区', '甲镇', TeleportLoop={'timeout': 600}))
        self.assertIn('在地图界面长时间没有进展', self.said)

    def test_fails_when_not_found(self):
        game = Atlas()
        self.assertFalse(self.run_task(game, '冰湖城东区', '戌坡岭'))
        self.assertIsNone(game.gone)
        self.assertIn('未找到传送点「戌坡岭」', self.said)


class PlacesTest(unittest.TestCase):
    """界面上的选项和 points.json 一致。"""

    def test_options(self):
        with open(os.path.join(ROOT, 'assets', 'tasks', 'Teleport.json'), encoding='utf-8') as f:
            options = json.load(f)['option']
        listed = {}
        for case in options['TeleportArea']['cases']:
            for point in options[case['option'][0]]['cases']:
                want = point['pipeline_override']['TeleportStart']['attach']
                listed.setdefault(want['区域'], []).append(want['传送点'])
        self.assertEqual(listed, {a: list(v['points']) for a, v in T.AREAS.items() if v['points']})


if __name__ == '__main__':
    unittest.main()
