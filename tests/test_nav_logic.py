# 导航层的纯逻辑测试：用假后端记录导航器做出的动作，不需要截图和 OCR
import os
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import numpy as np

from src.device import Device, Screen
from src.nav import (
    CommissionTab,
    Letter,
    MainMenu,
    Menu,
    Mission,
    Nav,
    NavError,
    Nightbook,
    NoLetters,
    NoSuchEntry,
    NotOffered,
    Page,
    World,
    graph,
)
from src.nav import edges as E
from src.nav import handlers as H
from src.nav import screens as S
from src.nav import text_zh as T
from src.nav.edges import open_nightbook_row, same_name
from src.nav.navigator import Navigator

BLANK = np.zeros((90, 160, 3), np.uint8)
# 假的钟，跟着 sleep 走
CLOCK = NS(now=0.0)


def setUpModule():
    fake = patch('src.device.base.time', NS(perf_counter=lambda: CLOCK.now))
    fake.start()
    unittest.addModuleCleanup(fake.stop)


def screen(*texts):
    """texts 为 (文字, x, y)。"""
    return Screen(BLANK, [{'t': t, 'x': x, 'y': y} for t, x, y in texts])


class FakeBackend(Device):
    def __init__(self):
        self.actions = []

    def frame(self):
        return BLANK

    def ocr(self, img):
        return []

    def click(self, x, y):
        self.actions.append(('click', round(x, 3), round(y, 3)))

    def key(self, name):
        self.actions.append(('key', name))

    def scroll(self, x, y, notches):
        self.actions.append(('scroll', notches))

    def park(self):
        self.actions.append(('park',))

    def sleep(self, seconds):
        CLOCK.now += seconds


def navigator(target, **kwargs):
    backend = FakeBackend()
    return Navigator(backend, target, log=lambda msg: None, atlas={}, **kwargs), backend


class TestNames(unittest.TestCase):
    def test_one_misread_character_is_the_same_row(self):
        self.assertTrue(same_name('枯萎游击秽兽', '枯菱游击秽兽'))
        self.assertTrue(same_name('复仇飘浮秽兽II', '复仇飘浮秽兽Ⅱ'))

    def test_numerals_and_different_names_differ(self):
        self.assertFalse(same_name('复仇飘浮秽兽II', '复仇飘浮秽兽III'))
        self.assertFalse(same_name('守护野蜂暗箭', '守护野蜂利刃'))


class TestBag(unittest.TestCase):
    # 背包记得上次停在哪个页签，下面那排按钮跟着页签变，标题有时和快捷键 Q 连在一起读出来
    TABS = {
        '物品': [('背包Q', 0.09, 0.03), ('稀有度', 0.09, 0.81), ('出售', 0.66, 0.81)],
        '魔之楔': [('背包Q', 0.09, 0.03), ('类型', 0.08, 0.81), ('萃取', 0.66, 0.81)],
        '近战武器': [('背包Q', 0.09, 0.03), ('等级', 0.08, 0.81), ('分解', 0.66, 0.81)],
        '任务物品': [('背包', 0.09, 0.02), ('稀有度', 0.09, 0.81)],
        '设计稿': [('背包', 0.09, 0.02), ('类型', 0.08, 0.81), ('出售', 0.66, 0.81)],
    }

    def test_every_tab_reads_as_the_bag(self):
        atlas = S.load_atlas()
        for tab, texts in self.TABS.items():
            with self.subTest(tab=tab):
                scr = screen(*texts, (tab, 0.2, 0.07), ('ESC 返回', 0.97, 0.97))
                self.assertEqual(S.classify(scr, atlas), ('menu', {'name': '背包'}))


class TestSimilarScreens(unittest.TestCase):
    def test_a_purchase_window_needs_its_cancel_button(self):
        amount = ('兑换数量 1/20', 0.5, 0.56)
        self.assertEqual(S.classify(screen(amount, ('取消', 0.4, 0.73)), {}), ('other_menu', {'purchase': True}))
        self.assertEqual(S.classify(screen(amount), {})[0], 'unknown')

    def test_the_round_dialog_offers_both_choices(self):
        leave = ('撤离', 0.4, 0.7)
        self.assertEqual(S.classify(screen(leave, (T.CONTINUE, 0.6, 0.7)), {})[0], 'round_dialog')
        self.assertNotEqual(S.classify(screen(leave), {})[0], 'round_dialog')

    def test_the_run_menu_needs_both_its_buttons(self):
        resume = ('继续游戏', 0.63, 0.945)
        self.assertEqual(S.classify(screen(resume, ('放弃挑战', 0.925, 0.945)), {})[0], 'dungeon_menu')
        self.assertNotEqual(S.classify(screen(resume), {})[0], 'dungeon_menu')

    def test_a_level_list_still_fading_in_has_no_chosen_level(self):
        texts = (
            ('委托', 0.07, 0.03),
            ('扼守/无尽', 0.08, 0.126),
            ('Lv.50', 0.147, 0.436),
            ('Lv.60', 0.147, 0.489),
            ('开始挑战', 0.88, 0.908),
        )
        found, info = S.classify(screen(*texts), {})
        self.assertEqual((found, info['lv'], [t['lv'] for t in info['tiers']]), ('start', None, [50, 60]))


class TestLevelPositions(unittest.TestCase):
    def test_misread_label_is_ignored(self):
        # 55 被读成 50，落在拟合直线外
        scr = screen(('20', 0.075, 0.252), ('40', 0.075, 0.398), ('50', 0.075, 0.568), ('65', 0.075, 0.69))
        levels = S.level_positions(scr)
        self.assertAlmostEqual(levels[65], 0.69, delta=0.01)
        self.assertAlmostEqual(levels[50], 0.252 + 3 * S.LEVEL_STEP, delta=0.01)

    def test_one_label_is_not_enough(self):
        self.assertEqual(S.level_positions(screen(('30', 0.075, 0.3))), {})


class TestSelectedSection(unittest.TestCase):
    def test_the_underline_marks_the_section_not_the_whitest_label(self):
        # 今日行程开着入门指南时，没选中的「委托」字比选中的还白，只有选中的下面有亮线
        img = np.zeros((720, 1280, 3), np.uint8)
        for x, rows in ((S.SECTION_X[0], 3), (S.SECTION_X[1], 5)):
            img[16 : 16 + rows, int((x - 0.03) * 1280) : int((x + 0.03) * 1280)] = 255
        x = S.SECTION_X[0]
        img[37:40, int((x - 0.05) * 1280) : int((x + 0.05) * 1280)] = 255
        self.assertEqual(S.selected_section(Screen(img, [])), '今日行程')


class SwallowingBackend(FakeBackend):
    """主菜单上前几次按 esc 被游戏吞掉，之后才回到大世界。"""

    def __init__(self, swallowed):
        super().__init__()
        self.swallowed = swallowed

    def read(self):
        if self.actions.count(('key', 'esc')) <= self.swallowed:
            return screen((T.UID, 0.1, 0.1), (T.SHOP, 0.2, 0.3))
        return screen((T.LV, 0.05, 0.95))


class TestStuck(unittest.TestCase):
    def test_last_allowed_retry_is_checked_before_giving_up(self):
        backend = SwallowingBackend(swallowed=3)
        nav = Navigator(backend, World(), log=lambda msg: None, atlas={})
        self.assertTrue(nav.run())
        self.assertEqual(backend.actions.count(('key', 'esc')), 4)

    def test_input_that_never_works_is_reported(self):
        nav = Navigator(SwallowingBackend(swallowed=99), World(), log=lambda msg: None, atlas={})
        with self.assertRaisesRegex(NavError, '多次操作后界面仍未变化'):
            nav.run()


class SliderBackend(FakeBackend):
    """开始界面的自动轮次面板。点滑条落在点的位置再差 miss 轮（track=False 时点了没反应），按钮每次一轮，点开关切换开关。

    stuck=True 时点什么都没反应；readable=False 时读不出「轮次 N/99」。
    """

    LABEL_Y, BUTTONS_Y = 0.62, 0.682

    def __init__(self, rounds, miss=0, track=True, on=True, stuck=False, readable=True):
        super().__init__()
        self.rounds, self.miss, self.track, self.on, self.stuck, self.readable = rounds, miss, track, on, stuck, readable

    def read(self):
        img = np.zeros((720, 1280, 3), np.uint8)
        if self.on:
            img[int((self.LABEL_Y - 0.012) * 720) : int((self.LABEL_Y + 0.012) * 720), int(0.905 * 1280) : int(0.94 * 1280)] = 255
        texts = [('开始挑战', 0.85, 0.9), ('自动轮次', 0.62, self.LABEL_Y)]
        if self.readable:
            texts.append(('轮次 %d/99' % self.rounds, 0.86, self.LABEL_Y))
        return Screen(img, screen(*texts).items)

    def click(self, x, y):
        super().click(x, y)
        at = lambda button, row: abs(x - button) < 0.01 and abs(y - row) < 0.02
        if self.stuck:
            return
        if at(0.9375, self.LABEL_Y):
            self.on = not self.on
        elif not self.on:
            return
        elif at(0.612, self.BUTTONS_Y):
            self.rounds = 1
        elif at(0.955, self.BUTTONS_Y):
            self.rounds = 99
        elif at(0.648, self.BUTTONS_Y):
            self.rounds -= 1
        elif at(0.919, self.BUTTONS_Y):
            self.rounds += 1
        elif self.track and 0.674 <= x <= 0.8945 and abs(y - self.BUTTONS_Y) < 0.02:
            self.rounds = round((x - 0.674) / 0.00225) + 1 + self.miss


class ElementBackend(FakeBackend):
    """开始界面的敌人属性那一排：选中的图标衬着彩色的圆，点一个就选中它（stuck=True 时点了没反应）。"""

    XS = {'水': 0.638, '火': 0.697, '风': 0.756, '雷': 0.816, '光': 0.875, '暗': 0.934}
    Y = 0.853

    def __init__(self, selected, row=True, stuck=False, hidden=0, glare=None):
        super().__init__()
        self.selected, self.row, self.stuck, self.hidden, self.glare = selected, row, stuck, hidden, glare

    def read(self):
        img = np.zeros((720, 1280, 3), np.uint8)

        def fill(x, tall, color):
            img[int((self.Y - tall) * 720) : int((self.Y + tall) * 720), int((x - 0.01) * 1280) : int((x + 0.01) * 1280)] = color

        if self.hidden:
            self.hidden -= 1
        elif self.row:
            if self.glare:
                # 背后有光时没选中的格里也有亮像素，这里约占一成
                fill(self.XS[self.glare], 0.003, 255)
            # 深紫色：灰度只有 100 左右，但红蓝通道过 150
            fill(self.XS[self.selected], 0.015, (200, 40, 160))
        return Screen(img, screen(('开始挑战', 0.85, 0.9)).items)

    def click(self, x, y):
        super().click(x, y)
        hit = next((name for name, at in self.XS.items() if abs(x - at) < 0.02 and abs(y - self.Y) < 0.02), None)
        if hit and not self.stuck:
            self.selected = hit


class TestEnemyElement(unittest.TestCase):
    def test_the_wanted_icon_is_tapped_and_read_back(self):
        for wanted in ('水', '火', '风', '雷', '光', '暗'):
            with self.subTest(wanted):
                backend = ElementBackend('暗' if wanted == '水' else '水')
                Nav(backend).set_element(wanted)
                self.assertEqual((backend.selected, len(backend.actions)), (wanted, 1))

    def test_an_element_already_chosen_is_left_alone(self):
        backend = ElementBackend('雷')
        Nav(backend).set_element('雷')
        self.assertEqual(backend.actions, [])

    def test_the_icon_beside_the_title_is_not_the_mission_type(self):
        for icon in (('V', 0.1, 0.13), ('0', 0.1, 0.145)):
            scr = screen(('夜航手册', 0.06, 0.03), icon, ('避险', 0.055, 0.14), ('避险', 0.045, 0.257), ('Lv.75', 0.145, 0.257))
            self.assertEqual((S.start_info(scr)['mode'], S.start_info(scr)['lv']), ('避险', 75))
        scr = screen(('夜航手册', 0.06, 0.03), ('V', 0.1, 0.13), ('避险', 0.045, 0.257), ('Lv.75', 0.145, 0.257))
        self.assertEqual(S.start_info(scr)['mode'], '避险')

    def test_a_start_screen_without_the_picker_is_an_error(self):
        with self.assertRaises(NavError):
            Nav(ElementBackend('雷', row=False)).set_element('雷')

    def test_a_row_that_is_still_fading_in_is_waited_for(self):
        backend = ElementBackend('水', hidden=3)
        Nav(backend).set_element('雷')
        self.assertEqual(backend.selected, '雷')

    def test_glare_behind_another_icon_does_not_hide_the_chosen_one(self):
        backend = ElementBackend('风', glare='水')
        Nav(backend).set_element('雷')
        self.assertEqual(backend.selected, '雷')

    def test_a_tap_the_game_ignores_gives_up_after_a_few_tries(self):
        backend = ElementBackend('水', stuck=True)
        with self.assertRaises(NavError):
            Nav(backend).set_element('雷')
        self.assertEqual(len(backend.actions), 4)


class TestAutoRounds(unittest.TestCase):
    def test_far_target_is_tapped_on_the_track_then_corrected_with_buttons(self):
        backend = SliderBackend(1, miss=-2)
        Nav(backend).set_auto_rounds(39)
        self.assertEqual(backend.rounds, 39)
        self.assertEqual(backend.actions, [('click', 0.76, 0.682)] + [('click', 0.919, 0.682)] * 2)

    def test_a_track_that_ignores_the_tap_falls_back_to_the_nearer_end(self):
        backend = SliderBackend(1, track=False)
        Nav(backend).set_auto_rounds(85)
        self.assertEqual(backend.rounds, 85)
        self.assertEqual(backend.actions[1:], [('click', 0.955, 0.682)] + [('click', 0.648, 0.682)] * 14)

    def test_near_target_uses_the_buttons_only(self):
        for start, target, button in ((39, 41, 0.919), (41, 39, 0.648)):
            with self.subTest(target=target):
                backend = SliderBackend(start)
                Nav(backend).set_auto_rounds(target)
                self.assertEqual(backend.rounds, target)
                self.assertEqual(backend.actions, [('click', button, 0.682)] * 2)

    def test_the_first_and_the_last_count_have_their_own_buttons(self):
        for target, button in ((1, 0.612), (99, 0.955)):
            with self.subTest(target=target):
                backend = SliderBackend(40)
                Nav(backend).set_auto_rounds(target)
                self.assertEqual((backend.rounds, backend.actions), (target, [('click', button, 0.682)]))

    def test_a_switch_that_is_off_is_turned_on_before_setting_rounds(self):
        backend = SliderBackend(1, on=False)
        Nav(backend).set_auto_rounds(3)
        self.assertEqual((backend.on, backend.rounds), (True, 3))
        self.assertEqual(backend.actions[0], ('click', 0.938, 0.62))

    def test_rounds_off_turns_the_switch_off(self):
        backend = SliderBackend(5)
        Nav(backend).set_auto_rounds(0)
        self.assertFalse(backend.on)

    def test_a_count_that_cannot_be_set_or_read_is_an_error(self):
        for backend, why in (
            (SliderBackend(5, stuck=True), '无法将自动轮次设为 30'),
            (SliderBackend(5, on=False, stuck=True), '无法将自动轮次设为 30'),
            (SliderBackend(5, readable=False), '无法识别当前轮数'),
            (ElementBackend('水'), '未找到自动轮次设置'),
        ):
            with self.subTest(why), self.assertRaisesRegex(NavError, why):
                Nav(backend).set_auto_rounds(30)


class TestStartingTheGame(unittest.TestCase):
    VERSION = ('OS_ Windows_ Product_1.6.208.1', 0.11, 0.99)

    def classify(self, *texts):
        return S.classify(screen(*texts), {})

    def test_title_screen_is_entered_by_clicking(self):
        found, info = self.classify(('当前区服', 0.92, 0.04), ('点击进入游戏', 0.5, 0.9), self.VERSION)
        self.assertEqual(found, 'title')
        nav, backend = navigator(World())
        H.on_title(nav, screen(), info)
        self.assertEqual(backend.actions, [('click', 0.5, 0.9)])

    def test_boot_screens_are_waited_through_without_pressing_anything(self):
        for texts in ([('光敏性癫痫警告', 0.5, 0.3)], [('检查更新中·', 0.5, 0.9), self.VERSION], [('登录', 0.5, 0.9), self.VERSION]):
            found, info = self.classify(*texts)
            self.assertEqual(found, 'boot', texts)
            nav, backend = navigator(World())
            self.assertIsNone(H.on_boot(nav, screen(), info))
            self.assertEqual(backend.actions, [])

    def test_the_login_screen_is_known_without_its_version(self):
        self.assertEqual(self.classify(('登录', 0.499, 0.903)), ('boot', {'login': True}))
        self.assertEqual(self.classify(('请输入邮箱', 0.5, 0.4), self.VERSION), ('boot', {'login': True}))
        self.assertEqual(self.classify(('检查更新中·', 0.5, 0.9), self.VERSION), ('boot', {'login': False}))
        self.assertNotEqual(self.classify(('登录', 0.5, 0.5))[0], 'boot')

    def test_a_blank_frame_while_starting_is_waited_on(self):
        nav, backend = navigator(World())
        H.on_boot(nav, screen(), {'login': False})
        self.assertIsNone(H.on_unknown(nav, screen(), {}))
        self.assertEqual(backend.actions, [])

    def test_an_exploration_run_before_the_device_is_operated_has_not_started(self):
        found, info = S.classify(screen(('探险', 0.02, 0.27), ('当前轮次：1', 0.06, 0.27), ('调查目标', 0.04, 0.31)), {})
        self.assertEqual((found, info['to_objective']), ('dungeon', True))

    def test_a_reward_popup_is_closed_by_clicking_empty_space(self):
        nav, backend = navigator(World())
        self.assertFalse(H.on_blank_close(nav, screen(), {}))
        self.assertEqual(backend.actions, [('click', 0.5, 0.89)])

    def test_the_notice_board_after_login_is_closed(self):
        found, _ = S.classify(
            screen(
                ('活动公告', 0.13, 0.05),
                ('系统公告', 0.24, 0.05),
                ('资讯', 0.35, 0.05),
                ('【永恒梦魇】活动说明', 0.17, 0.16),
                ('Esc', 0.03, 0.96),
                ('退出', 0.06, 0.96),
            ),
            {},
        )
        self.assertEqual(found, 'notice')
        nav, backend = navigator(World())
        self.assertEqual([H.on_notice(nav, screen(), {}) for _ in range(2)], [False, False])
        self.assertEqual(backend.actions, [('key', 'esc'), ('click', 0.973, 0.037)])

    def test_the_event_pages_after_login_are_closed(self):
        found, _ = S.classify(screen(('前往', 0.7, 0.78), ('7日内不再提醒', 0.2, 0.8)), {})
        self.assertEqual(found, 'splash')
        nav, backend = navigator(World())
        self.assertEqual([graph.HANDLERS[found](nav, screen(), {}) for _ in range(2)], [False, False])
        self.assertEqual(backend.actions, [('key', 'esc'), ('click', 0.844, 0.24)])

    def test_a_notice_title_elsewhere_is_not_the_notice_board(self):
        found, _ = S.classify(screen(('活动公告', 0.5, 0.5), ('系统公告', 0.5, 0.6)), {})
        self.assertNotEqual(found, 'notice')

    def test_a_page_with_an_esc_hint_after_entering_the_game_is_closed(self):
        nav, backend = navigator(World())
        H.on_title(nav, screen(), {'enter': {'x': 0.5, 'y': 0.9}})
        found, info = S.classify(screen(('水仙平原出勤累积', 0.7, 0.25), ('Esc', 0.95, 0.97), ('返回', 0.98, 0.97)), {})
        self.assertEqual(found, 'other_menu')
        results = [graph.HANDLERS[found](nav, screen(), info) for _ in range(3)]
        self.assertEqual(results, [None, None, False])
        self.assertEqual(backend.actions[-1], ('key', 'esc'))

    def test_a_menu_that_ignores_esc_is_left_by_its_back_arrow(self):
        nav, backend = navigator(World())
        menu = screen(('协会任务', 0.08, 0.03), ('每日考察', 0.12, 0.18), ('Esc', 0.95, 0.97), ('返回', 0.98, 0.97))
        found, info = S.classify(menu, {})
        self.assertEqual(found, 'other_menu')
        results = [graph.HANDLERS[found](nav, menu, info) for _ in range(5)]
        self.assertEqual(results, [None, None, False, False, False])
        self.assertEqual(backend.actions, [('key', 'esc'), ('click', 0.02, 0.025), ('key', 'esc')])

    def test_waiting_too_long_at_login_asks_for_a_manual_login(self):
        nav, backend = navigator(World())
        with self.assertRaisesRegex(NavError, '手动登录'):
            for _ in range(H.MAX_LOGIN_WAITS + 1):
                H.on_boot(nav, screen(), {'login': True})

    def test_the_agent_gets_the_user_to_sign_in(self):
        nav, backend = navigator(World())
        nav.sign_in = Mock()
        self.assertFalse(H.on_boot(nav, screen(), {'login': True}))
        nav.sign_in.assert_called_once_with()
        self.assertEqual(backend.actions, [])

    def test_a_dialog_while_starting_is_left_to_the_user(self):
        found, info = self.classify(
            ('发现新版本，是否下载？', 0.5, 0.45), ('确定', 0.6, 0.6), ('取消', 0.4, 0.6), ('点击进入游戏', 0.5, 0.9), self.VERSION
        )
        self.assertEqual(found, 'boot_dialog')
        nav, backend = navigator(World())
        # 弹窗里可能有账号，内容不能出现在会发送出去的原因里
        with patch.object(nav, 'log') as log, self.assertRaisesRegex(NavError, '弹窗$'):
            H.on_boot_dialog(nav, screen(), info)
        self.assertIn('发现新版本', log.call_args.args[0])
        self.assertEqual(backend.actions, [])


class TestRoutes(unittest.TestCase):
    def test_nightbook_route(self):
        self.assertEqual(Nightbook(65, 2).route(), [('world', None), ('commission', T.TABS[1]), ('start', T.TABS[1])])

    def test_page_goes_through_its_book_section(self):
        self.assertEqual(Page('boss_map').route(), [('world', None), ('book', '梦魔残声'), ('page', 'boss_map')])


class TestRouteWalking(unittest.TestCase):
    def test_world_opens_the_book_or_the_main_menu(self):
        nav, backend = navigator(CommissionTab(T.TABS[0]))
        nav.follow_route(screen(), 'world', {})
        nav2, backend2 = navigator(MainMenu())
        nav2.follow_route(screen(), 'world', {})
        self.assertEqual(backend.actions, [('key', 'l')])
        self.assertEqual(backend2.actions, [('key', 'esc')])

    def test_book_section_switches_to_the_commission_page(self):
        nav, backend = navigator(CommissionTab(T.TABS[1]))
        nav.follow_route(screen(), 'book', {'section': '今日行程'})
        self.assertEqual(backend.actions, [('click', S.SECTION_X[1], S.SECTION_Y)])

    def test_commission_tab_switch(self):
        nav, backend = navigator(CommissionTab(T.TABS[2]))
        nav.follow_route(screen(), 'commission', {'tab': T.TABS[0]})
        self.assertEqual(backend.actions, [('click', S.TAB_X[2], S.TAB_Y)])

    def test_unrelated_screen_backs_out(self):
        nav, backend = navigator(CommissionTab(T.TABS[0]))
        nav.follow_route(screen(), 'menu', {'name': '背包'})
        self.assertEqual(backend.actions, [('key', 'esc')])

    def test_arrived(self):
        nav, backend = navigator(CommissionTab(T.TABS[3]))
        self.assertTrue(nav.follow_route(screen(), 'commission', {'tab': T.TABS[3]}))
        self.assertEqual(backend.actions, [])

    def test_unreadable_tab_parks_the_cursor_before_clicking(self):
        nav, backend = navigator(CommissionTab(T.TABS[2]))
        self.assertIsNone(H.on_commission(nav, screen(), {'tab': None}))
        self.assertIsNone(H.on_commission(nav, screen(), {'tab': None}))
        self.assertIn(('park',), backend.actions)


class TestStartScreen(unittest.TestCase):
    def test_other_tier_on_offer(self):
        info = {'via': T.TABS[0], 'mode': '扼守/无尽', 'lv': 50, 'tiers': [{'lv': 50, 'y': 0.3}, {'lv': 60, 'y': 0.35}]}
        self.assertIsNone(H.start_matches(info, Mission('扼守/无尽', lv=60).goal()))
        self.assertFalse(H.start_matches(info, Mission('驱离', lv=60).goal()))

    def test_letter_goal_backs_out_of_another_start_screen(self):
        nav, backend = navigator(Letter('驱逐'))
        info = {'via': T.TABS[0], 'mode': '扼守/无尽', 'lv': 60, 'tiers': [{'lv': 60, 'y': 0.3}], 'entries': [], 'column': None}
        self.assertFalse(H.on_start(nav, screen(), info))
        self.assertEqual(backend.actions, [('key', 'esc')])

    def test_the_same_mission_in_another_letter_column_is_not_entered(self):
        nav, backend = navigator(Letter('驱逐', column='武器'))
        info = {'via': T.TABS[2], 'mode': '驱逐', 'lv': 40, 'tiers': [], 'entries': [{'mode': '驱逐', 'y': 0.22}], 'column': '角色'}
        self.assertFalse(H.on_start(nav, screen(), info))
        self.assertEqual(backend.actions, [('key', 'esc')])

    def test_a_letter_column_without_the_mission_this_hour_is_reported(self):
        nav, _ = navigator(Letter(T.ENDLESS, column='武器'))
        rows = (('追缉', 0.224), ('调停', 0.277), ('避险', 0.33))
        page = screen(
            ('委托密函', 0.073, 0.026),
            ('追缉', 0.055, 0.126),
            *((mode, 0.045, y) for mode, y in rows),
            *(('Lv.40', 0.147, y) for _, y in rows),
            ('委托报酬', 0.07, 0.788),
            ('武器', 0.64, 0.855),
            ('开始挑战', 0.88, 0.908),
        )
        found, info = S.classify(page, {})
        self.assertEqual(found, 'start')
        with self.assertRaises(NotOffered) as raised:
            H.on_start(nav, page, info)
        self.assertEqual(raised.exception.offered, ['追缉', '调停', '避险'])

    def test_a_letter_column_with_no_letters_left_is_not_entered(self):
        tab = [
            ('角色', 0.15, 0.4),
            ('持有数 0', 0.15, 0.43),
            ('探险/无尽', 0.1, 0.72),
            ('武器', 0.37, 0.4),
            ('持有数 188', 0.37, 0.43),
            ('扼守/无尽', 0.32, 0.72),
        ]
        nav, backend = navigator(Letter(T.ENDLESS))
        self.assertFalse(E.open_letter(nav, screen(*tab), 'commission', ('start', T.TABS[2]), {}))
        self.assertEqual(backend.actions, [('click', 0.32, 0.72)])
        nav, backend = navigator(Letter(T.ENDLESS, column='角色'))
        with self.assertRaises(NoLetters):
            E.open_letter(nav, screen(*tab), 'commission', ('start', T.TABS[2]), {})
        self.assertEqual(backend.actions, [])

    def test_an_endless_mission_that_cannot_be_played_is_passed_over(self):
        tab = [('角色', 0.15, 0.4), ('勘察/无尽', 0.1, 0.62), ('探险/无尽', 0.1, 0.72), ('武器', 0.37, 0.4), ('勘察/无尽', 0.32, 0.72)]
        nav, backend = navigator(Letter(T.ENDLESS))
        self.assertFalse(E.open_letter(nav, screen(*tab), 'commission', ('start', T.TABS[2]), {}))
        self.assertEqual(backend.actions, [('click', 0.1, 0.72)])
        nav, backend = navigator(Letter(T.ENDLESS, column='武器'))
        with self.assertRaises(NotOffered):
            E.open_letter(nav, screen(*tab), 'commission', ('start', T.TABS[2]), {})
        self.assertEqual(backend.actions, [])

        # 刚打开这一栏时，选中的可能正是打不了的那个
        entries = [{'mode': '勘察/无尽', 'y': 0.22}, {'mode': '扼守/无尽', 'y': 0.28}]
        info = {'via': T.TABS[2], 'mode': '勘察/无尽', 'lv': 40, 'tiers': [], 'entries': entries, 'column': '武器'}
        self.assertFalse(H.on_start(nav, screen(), info))
        self.assertEqual(backend.actions, [('click', H.LETTER_ENTRY_X, 0.28)])

    def test_every_column_out_of_letters_is_reported_as_no_letters(self):
        tab = [
            ('角色', 0.15, 0.4),
            ('持有数 0', 0.15, 0.43),
            ('扼守/无尽', 0.1, 0.72),
            ('武器', 0.37, 0.4),
            ('持有数 0', 0.37, 0.43),
            ('探险/无尽', 0.32, 0.72),
        ]
        nav, backend = navigator(Letter(T.ENDLESS))
        with self.assertRaises(NoLetters) as raised:
            E.open_letter(nav, screen(*tab), 'commission', ('start', T.TABS[2]), {})
        self.assertIsNone(raised.exception.column)
        self.assertEqual(str(raised.exception), '所有密函均已用完')
        self.assertEqual(backend.actions, [])

    def test_the_letter_picker_is_not_the_manual_popup(self):
        before = screen((T.LETTER_TITLE, 0.47, 0.33), (T.MANUAL_SKIP, 0.47, 0.48), ('Space', 0.77, 0.64), (T.LETTER_GIVE_UP, 0.61, 0.64))
        between = screen((T.LETTER_TITLE, 0.47, 0.33), (T.MANUAL_SKIP, 0.47, 0.48), ('Space', 0.55, 0.64))
        self.assertEqual(S.classify(before, {}), ('letter_popup', {'before_run': True}))
        self.assertEqual(S.classify(between, {}), ('letter_popup', {'before_run': False}))


class TestNightbookRows(unittest.TestCase):
    ROWS = ['残火暴徒秽兽', '霹雳疾冲秽兽', '枯萎游击秽兽', '凛霜疾冲秽兽']

    def page(self, names):
        texts = []
        for k, name in enumerate(names):
            y = 0.25 + 0.1 * k
            texts += [(name, 0.2, y), (T.GO, 0.62, y)]
        return screen(*texts)

    def nightbook(self, row):
        nav, backend = navigator(Nightbook(30, row))
        nav.cache = {'names/30': list(self.ROWS)}
        levels = {lv: 0.25 + 0.07 * k for k, lv in enumerate(S.LEVELS)}
        return nav, backend, {'tab': T.TABS[1], 'levels': levels}

    def test_selects_the_level_then_presses_the_row(self):
        nav, backend, info = self.nightbook(2)
        scr = self.page(self.ROWS)
        open_nightbook_row(nav, scr, None, None, dict(info))
        open_nightbook_row(nav, scr, None, None, dict(info))
        self.assertEqual(backend.actions, [('click', S.LEVEL_X, round(info['levels'][30], 3)), ('click', 0.62, 0.45)])
        self.assertEqual(nav.state['entered_row'], '枯萎游击秽兽')

    def test_misread_name_does_not_add_a_row(self):
        nav, backend, info = self.nightbook(4)
        scr = self.page(['残火暴徒秽兽', '霹雳疾冲秽兽', '枯菱游击秽兽', '凛霜疾冲秽兽'])
        with self.assertRaises(NoSuchEntry) as raised:
            for _ in range(4):
                open_nightbook_row(nav, scr, None, None, dict(info))
        self.assertEqual(len(raised.exception.names), 4)

    def test_rows_are_counted_by_position_across_a_scroll(self):
        rows = ['爆破疾冲秽兽', '猩红游击秽兽', '守护飘浮秽兽Ⅱ', '凛霜灼心秽兽', '复仇蒙恩的先锋', '霜狱蒙恩的执事']
        nav, backend = navigator(Nightbook(20, 5))
        nav.cache = {'names/20': rows[:5]}
        levels = {lv: 0.25 + 0.07 * k for k, lv in enumerate(S.LEVELS)}
        info = {'tab': T.TABS[1], 'levels': levels}
        nav.state['nightbook'] = {'level': 20, 'names': None, 'seen': []}
        # 滚动后「Ⅱ」读成了「ⅡI」，按名字去重会多出一行，按位置对齐不会
        first = self.page(rows[:5])
        second = self.page(['猩红游击秽兽', '守护飘浮秽兽ⅡI', '凛霜灼心秽兽', '复仇蒙恩的先锋', '霜狱蒙恩的执事'])
        for scr in (first, second):
            open_nightbook_row(nav, scr, None, None, dict(info))
        self.assertEqual(nav.state['entered_row'], '霜狱蒙恩的执事')
        self.assertEqual(nav.cache['names/20'][-1], '霜狱蒙恩的执事')
        self.assertEqual(len(nav.cache['names/20']), 6)

    def test_the_level_column_read_once_is_remembered_on_the_page(self):
        nav, backend, info = self.nightbook(5)
        rows = ['残火暴徒秽兽', '霹雳疾冲秽兽', '枯萎游击秽兽', '凛霜疾冲秽兽', '复仇蒙恩的先锋', '霜狱蒙恩的执事']
        nav.cache = {'names/30': rows[:4]}
        open_nightbook_row(nav, self.page(rows[:4]), None, None, dict(info))
        open_nightbook_row(nav, self.page(rows[:4]), None, None, dict(info))
        # 滚动后等级栏读不出来（FakeBackend 的 OCR 什么都读不到），还按记下的位置走
        open_nightbook_row(nav, self.page(rows[1:]), None, None, {'tab': T.TABS[1]})
        self.assertEqual(nav.state['entered_row'], '霜狱蒙恩的执事')

    def test_a_row_is_found_by_its_name_even_when_it_is_read_in_two_parts(self):
        nav, backend, info = self.nightbook('霹雳疾冲秽兽')
        scr = self.page(['残火暴徒秽兽', '霹雳', '枯萎游击秽兽', '霹雳灼心秽兽'])
        scr.items.append({**scr.items[2], 't': '疾冲秽兽', 'x': 0.25})
        for _ in range(2):
            open_nightbook_row(nav, scr, None, None, dict(info))
        self.assertEqual(backend.actions[-1], ('click', 0.62, 0.35))

    def test_a_row_is_found_by_its_name_when_the_numeral_is_misread(self):
        nav, backend, info = self.nightbook('守护飘浮秽兽II')
        scr = self.page(['残火暴徒秽兽', '守护飘浮秽兽ⅡI', '枯萎游击秽兽'])
        for _ in range(2):
            open_nightbook_row(nav, scr, None, None, dict(info))
        self.assertEqual(backend.actions[-1], ('click', 0.62, 0.35))

    def test_a_half_hidden_row_keeps_its_place_without_a_name(self):
        # 只露出一半的行，名字的位置上读到的是列表顶上的花纹
        scr = self.page(['HTHHHIHRYH', '残火暴徒秽兽', '霹雳疾冲秽兽'])
        self.assertEqual([r['name'] for r in S.nightbook_rows(scr)], [None, '残火暴徒秽兽', '霹雳疾冲秽兽'])

    def test_a_row_whose_name_is_unreadable_still_aligns(self):
        from src.nav.edges import align

        known = ['爆破疾冲秽兽', '猩红游击秽兽', '守护飘浮秽兽Ⅱ', '凛霜灼心秽兽', '复仇蒙恩的先锋']
        self.assertEqual(align(known, [None, '守护飘浮秽兽ⅡI', '凛霜灼心秽兽', '复仇蒙恩的先锋', None]), 1)
        self.assertIsNone(align(known, [None, None, '霜狱蒙恩的执事']))
        # 只露出一半的边上那行读成了别的字
        self.assertEqual(align(known, ['相以', '凛霜灼心秽兽', '复仇蒙恩的先锋', '霜狱蒙恩的执事']), 2)
        self.assertIsNone(align(known, ['猩红游击秽兽', '相以', '凛霜灼心秽兽']))


class TestCommissionTab(unittest.TestCase):
    LETTERS = [
        ('历练', 0.07, 0.03),
        ('今日行程', 0.19, 0.03),
        ('歧路足音', 0.55, 0.03),
        *zip(T.TABS, S.TAB_X, [0.157] * 4, strict=True),
        ('角色', 0.15, 0.4),
        ('武器', 0.37, 0.4),
    ]

    def test_the_letters_tab_can_be_open_without_its_bright_line(self):
        self.assertEqual(S.classify(screen(*self.LETTERS), {}), ('commission', {'tab': '委托密函'}))
        self.assertEqual(S.classify(screen(*self.LETTERS[:-2]), {}), ('commission', {'tab': None}))

    def test_the_bright_line_counts_first(self):
        img = BLANK.copy()
        x, (top, bottom) = S.TAB_X[1], S.TAB_LINE_Y
        img[int(top * 90) : int(bottom * 90) + 1, int((x - 0.05) * 160) : int((x + 0.05) * 160)] = 255
        scr = screen(*self.LETTERS)
        self.assertEqual(S.classify(Screen(img, scr.items), {}), ('commission', {'tab': '夜航手册'}))


class TestLeavingARun(unittest.TestCase):
    def test_unstarted_run_is_given_up(self):
        nav, backend = navigator(World())
        H.on_dungeon(nav, screen(), {'to_objective': True, 'round': 1})
        self.assertEqual(backend.actions, [('key', 'esc')])
        self.assertTrue(nav.state['giving_up'])

    def test_the_player_is_told_once_why_nothing_happens(self):
        nav, _ = navigator(World())
        said = []
        nav.tell = said.append
        for _ in range(50):
            H.on_dungeon(nav, screen(), {'to_objective': False, 'round': 2})
        self.assertEqual(len(said), 1)
        self.assertIn('将在本轮或本局结束后退出', said[0])

    def test_run_in_progress_is_waited_out(self):
        nav, backend = navigator(World())
        self.assertIsNone(H.on_dungeon(nav, screen(), {'to_objective': False, 'round': 2}))
        self.assertEqual(backend.actions, [])

    def test_a_run_without_rounds_checks_the_menu_once_then_waits(self):
        nav, backend = navigator(World())
        info = {'to_objective': False, 'round': None, 'mode': '驱逐'}
        self.assertFalse(H.on_dungeon(nav, screen(), info))
        self.assertEqual(backend.actions, [('key', 'esc')])
        self.assertTrue(nav.state['giving_up'])
        self.assertIsNone(H.on_dungeon(nav, screen(), info))
        self.assertEqual(backend.actions, [('key', 'esc')])

    def test_the_auto_rounds_switch_is_on_the_count_row_when_the_label_is_unreadable(self):
        info = S.auto_round_info(screen(('轮次99/99', 0.784, 0.644)))
        self.assertEqual(info['auto_rounds'], 99)
        self.assertAlmostEqual(info['auto_switch'][1], 0.644)

    def test_a_run_without_rounds_is_recognised_by_its_mode_title(self):
        screen_name, info = S.detect_dungeon(screen(('驱逐', 0.033, 0.274), ('驱逐敌人', 0.07, 0.31)), None)
        self.assertEqual((screen_name, info['mode']), ('dungeon', '驱逐'))

    def test_gives_up_only_when_nothing_is_earned(self):
        menu = {'resume': {'x': 0.5, 'y': 0.9}, 'give_up': {'x': 0.9, 'y': 0.9}}
        nav, backend = navigator(World())
        nav.state['giving_up'] = True
        H.on_dungeon_menu(nav, screen(), dict(menu, nothing_earned=True))
        nav2, backend2 = navigator(World())
        nav2.state['giving_up'] = True
        H.on_dungeon_menu(nav2, screen(), dict(menu, nothing_earned=False))
        self.assertEqual(backend.actions, [('click', 0.9, 0.9)])
        self.assertEqual(backend2.actions, [('click', 0.5, 0.9)])
        self.assertFalse(nav2.state['giving_up'])

    def test_exit_is_confirmed_only_after_the_menu_showed_no_reward(self):
        confirm = {'cancel': {'x': 0.4, 'y': 0.6}, 'confirm': {'x': 0.6, 'y': 0.6}}
        clicks = []
        for state in ({}, {'giving_up': True}, {'giving_up': True, 'no_reward_seen': True}):
            nav, backend = navigator(World())
            nav.state.update(state)
            H.on_exit_confirm(nav, screen(), confirm)
            clicks.append(backend.actions)
        self.assertEqual(clicks, [[('click', 0.4, 0.6)], [('click', 0.4, 0.6)], [('click', 0.6, 0.6)]])

    def test_an_exit_dialog_whose_confirm_button_is_unreadable_is_cancelled(self):
        for cancel, action in (({'x': 0.4, 'y': 0.6}, ('click', 0.4, 0.6)), (None, ('key', 'esc'))):
            nav, backend = navigator(World())
            nav.state.update(giving_up=True, no_reward_seen=True)
            self.assertFalse(H.on_exit_confirm(nav, screen(), {'cancel': cancel, 'confirm': None}))
            self.assertEqual(backend.actions, [action])

    def test_round_dialog_retreats(self):
        nav, backend = navigator(World())
        H.on_round_dialog(nav, screen(), {'auto': (1, 3), 'retreat': {'x': 0.33, 'y': 0.69}})
        self.assertEqual(backend.actions, [('click', 0.33, 0.69)])

    def test_manual_popup_before_a_run_is_closed(self):
        nav, backend = navigator(World())
        H.on_manual_popup(nav, screen(), {'before_run': True})
        self.assertEqual(backend.actions, [('key', 'esc')])

    def test_popups_between_rounds_are_left_to_the_player(self):
        between = ('不使用', 0.47, 0.48), ('Space', 0.55, 0.64)
        for texts, name in ((between, 'manual_popup'), ((('选择密函', 0.47, 0.33), *between), 'letter_popup')):
            with self.subTest(name):
                nav, backend = navigator(World())
                found, info = S.classify(screen(*texts), {})
                self.assertEqual(found, name)
                self.assertIsNone(graph.HANDLERS[found](nav, screen(*texts), info))
                self.assertEqual(backend.actions, [])


class RunBackend(FakeBackend):
    """一局：phase 是现在的画面。started=False 时第一波还没开始，这时局内菜单上写着「无奖励」。"""

    PAGES = {
        'menu': [('设置', 0.726, 0.942), ('继续游戏', 0.632, 0.945), ('放弃挑战', 0.925, 0.945)],
        'confirm': [('是否结束当前任务', 0.5, 0.45), ('取消', 0.4, 0.6), ('确定', 0.6, 0.6)],
        'round': [('撤离', 0.34, 0.69), ('继续挑战', 0.66, 0.69)],
        'result': [('委托完成', 0.2, 0.1), ('再次进行', 0.7, 0.88), ('退出委托', 0.85, 0.88)],
        'loading': [],
        'world': [('Lv.60', 0.05, 0.95)],
    }

    def __init__(self, started, round_ends=True):
        super().__init__()
        self.started, self.round_ends, self.phase, self.reads, self.lost = started, round_ends, 'run', 0, False

    def read(self):
        self.reads += 1
        if self.phase == 'run' and self.round_ends and self.reads > 20:
            self.phase = 'round'
        elif self.phase == 'loading' and self.reads > 30:
            self.phase = 'world'
        if self.phase == 'run':
            goal = '击败敌人' if self.started else '前往目标点'
            return screen(('扼守/无尽', 0.05, 0.27), ('当前轮次：2', 0.06, 0.27), (goal, 0.06, 0.31))
        earned = [] if self.started else [('无奖励', 0.5, 0.5)]
        return screen(*self.PAGES[self.phase], *(earned if self.phase == 'menu' else ()))

    def click(self, x, y):
        super().click(x, y)
        hit = next((t for t, a, b in self.PAGES.get(self.phase, []) if abs(a - x) < 0.04 and abs(b - y) < 0.03), None)
        self.phase = {'继续游戏': 'run', '取消': 'run', '放弃挑战': 'confirm', '撤离': 'result'}.get(hit, self.phase)
        if hit == '确定':
            self.lost, self.phase = self.started, 'loading'

    def key(self, name):
        super().key(name)
        self.phase = {'run': 'menu', 'menu': 'run', 'confirm': 'run', 'result': 'loading', 'world': 'other'}[self.phase]


class TestLeavingAWholeRun(unittest.TestCase):
    def test_a_run_that_has_not_started_is_given_up(self):
        backend = RunBackend(started=False)
        Nav(backend).go(World())
        self.assertEqual((backend.phase, backend.lost), ('world', False))
        self.assertEqual(backend.actions, [('key', 'esc'), ('click', 0.925, 0.945), ('click', 0.6, 0.6)])

    def test_a_run_with_rewards_is_left_when_the_round_ends(self):
        backend = RunBackend(started=True)
        Nav(backend).go(World())
        self.assertEqual((backend.phase, backend.lost), ('world', False))
        self.assertEqual(backend.actions, [('click', 0.34, 0.69), ('key', 'esc')])

    def test_a_round_that_never_ends_is_reported_and_not_given_up(self):
        backend = RunBackend(started=True, round_ends=False)
        with self.assertRaisesRegex(NavError, '未自动放弃本局'):
            Nav(backend).go(World())
        self.assertEqual((backend.phase, backend.actions), ('run', []))

    def test_a_screen_that_never_goes_away_is_not_an_arrival(self):
        # 挑战结算页的「返回」一直读不出来，只能等
        backend = FakeBackend()
        backend.read = lambda: screen(('挑战完成', 0.7, 0.07))
        with self.assertRaisesRegex(NavError, '未能打开大世界'):
            Nav(backend).go(World())
        self.assertEqual(backend.actions, [])


REFRESHED = (('提示', 0.5, 0.4), ('密函委托已刷新', 0.5, 0.475), ('确定', 0.5, 0.58))


class PopupBackend(FakeBackend):
    def __init__(self, shown):
        super().__init__()
        self.shown = shown

    def read(self):
        return screen(*REFRESHED) if self.shown else screen(('探险', 0.02, 0.27))

    def click(self, x, y):
        super().click(x, y)
        self.shown = False


class TestLettersRefreshed(unittest.TestCase):
    def test_the_hourly_refresh_notice_is_recognised_over_a_run(self):
        found, _ = S.classify(screen(*REFRESHED, ('探险', 0.02, 0.27), ('当前轮次：1', 0.06, 0.27)), {})
        self.assertEqual(found, 'letters_refreshed')

    def test_the_notice_is_confirmed_on_the_way_anywhere(self):
        nav, backend = navigator(World())
        found, info = S.classify(screen(*REFRESHED), {})
        self.assertFalse(graph.HANDLERS[found](nav, screen(*REFRESHED), info))
        self.assertEqual(backend.actions, [('click', 0.5, 0.58)])

    def test_a_run_can_close_the_notice_without_leaving(self):
        backend = PopupBackend(True)
        self.assertTrue(Nav(backend).dismiss_popup())
        self.assertEqual(backend.actions, [('click', 0.5, 0.58)])
        self.assertFalse(Nav(backend).dismiss_popup())
        self.assertEqual(len(backend.actions), 1)


class BookBackend(FakeBackend):
    """假的主菜单和手册，从大世界一路点到开始界面。位置照游戏画面写，点在空处没有反应。

    picked 是开始界面上选中的 (委托, 等级)，夜航手册里还有是哪一行，委托密函里还有是哪一栏。
    """

    ESC = ('ESC 返回', 0.967, 0.972)
    TILES = {'商店': (0.1, 0.5), '背包': (0.2, 0.5), '活动': (0.3, 0.5)}
    BAG = [('背包Q', 0.09, 0.03), ('稀有度', 0.09, 0.81), ('出售', 0.66, 0.81), ESC]
    MAZE = [('乐土之国的深渊卷', 0.115, 0.242), ('命运纺锤', 0.116, 0.701), ('坠入深渊', 0.911, 0.823), ESC]
    SECTIONS = {'今日行程': 0.182, '委托': 0.302, '梦魔残声': 0.422, '歧路足音': 0.541}
    TABS = {'委托': 0.137, '夜航手册': 0.29, '委托密函': 0.445, '悬赏委托': 0.6}
    MISSIONS = ('勘察/无尽', '避险', '驱逐', '探险/无尽', '调停', '驱离', '护送', '追缉', '扼守/无尽', '迁移')
    LEVELS = (20, 30, 40, 50, 55, 60, 65, 70, 75, 80)
    ROWS = (
        '爆破疾冲秽兽',
        '猩红游击秽兽',
        '守护飘浮秽兽Ⅱ',
        '凛霜灼心秽兽',
        '复仇蒙恩的先锋',
        '霜狱蒙恩的执事',
        '残火暴徒秽兽',
        '枯萎游击秽兽',
        '霹雳疾冲秽兽',
        '守护野蜂利刃',
        '侵蚀飘浮士官',
        '浴血疾冲猎手',
        '沉沦灼心掘墓人',
        '荒原蒙恩的使者',
    )
    OTHER_ROWS = ('霹雳灼心秽兽', '守护野蜂暗箭', '侵蚀枯朽士官', '爆炸狂掘墓人', '浴血精锐士官', '沉沦荒原猎手')
    HEADS = {'角色': 0.15, '武器': 0.37, '魔之楔': 0.59}

    def __init__(self, at='world', section='今日行程', tab='委托', cards=0, letters=None, rows_at=0):
        super().__init__()
        self.at, self.section, self.tab = at, section, tab
        # 卡片往左、等级栏往上各移了多少格滚轮
        self.cards, self.column = cards, 0
        self.level, self.scrolled = 20, {lv: min(rows_at, self.bottom(lv)) for lv in self.LEVELS}
        self.letters = letters or {}
        self.via, self.picked, self.unread = None, None, None

    def names(self, level):
        return self.ROWS if level in (65, 80) else self.OTHER_ROWS

    def bottom(self, level):
        """列表滚到底时移了多少格滚轮。三格一行，一屏五行。"""
        return 3 * (len(self.names(level)) - 5)

    def rows(self):
        """看得到的行 (名称, 高度)。"""
        at = [(name, 0.3 + 0.103 * (k - self.scrolled[self.level] / 3)) for k, name in enumerate(self.names(self.level))]
        return [(name, y) for name, y in at if 0.27 < y < 0.75]

    def level_ys(self):
        return {lv: 0.25 + 0.0731 * (k - self.column / 3) for k, lv in enumerate(self.LEVELS)}

    def card_xs(self):
        return {name: 0.12 + 0.16 * (k - self.cards / 9) for k, name in enumerate(self.MISSIONS)}

    def tiers(self):
        """开始界面左侧的 (委托, 等级, 高度)。"""
        if self.via == '委托':
            return [('', lv, 0.224 + 0.053 * k) for k, lv in enumerate((40, 50, 60, 70))]
        if self.via == '夜航手册':
            return [('避险', self.level, 0.257)]
        return [(mode, 40, 0.224 + 0.053 * k) for k, mode in enumerate(self.letters[self.picked[2]][1])]

    def read(self):
        img = np.zeros((720, 1280, 3), np.uint8)

        def fill(x0, y0, x1, y1, light):
            img[round(y0 * 720) : round(y1 * 720), round(x0 * 1280) : round(x1 * 1280)] = light

        texts = {
            'world': lambda: [('Lv.60', 0.05, 0.95)],
            'main_menu': lambda: [('UID 1', 0.1, 0.1), *((t, *at) for t, at in self.TILES.items())],
            'bag': lambda: self.BAG,
            'maze': lambda: self.MAZE,
            'book': lambda: self.book(fill),
            'start': lambda: self.start(fill),
        }[self.at]()
        return Screen(img, screen(*texts).items)

    def book(self, fill):
        x = self.SECTIONS[self.section]
        fill(x - 0.04, 0.047, x + 0.04, 0.059, 255)
        texts = [('历练', 0.07, 0.027), *((t, x, 0.027) for t, x in self.SECTIONS.items()), self.ESC]
        if self.section == '歧路足音':
            texts.append(('前往', 0.6, 0.7))
        if self.section != '委托':
            return texts
        x = self.TABS[self.tab]
        fill(x - 0.06, 0.174, x + 0.06, 0.192, 180)
        texts += [(t, x, 0.157) for t, x in self.TABS.items()]
        if self.tab == '委托':
            texts += [(t, x, 0.65) for t, x in self.card_xs().items() if 0 < x < 0.75]
        elif self.tab == '夜航手册':
            levels = self.level_ys()
            texts += [(str(lv), 0.075, y) for lv, y in levels.items() if 0.17 < y < 0.93]
            fill(0.086, levels[self.level] - 0.025, 0.095, levels[self.level] + 0.025, 140)
            texts.append(('击杀可能获得', 0.42, 0.22))
            for name, y in self.rows():
                texts += [(name, 0.2, y)] + [('前往', 0.62, y)] * (self.unread != (name, self.scrolled[self.level]))
        elif self.tab == '委托密函':
            for column, (held, modes) in self.letters.items():
                x = self.HEADS[column]
                texts += [(column, x, 0.4), (f'持有数 {held}', x, 0.43)]
                texts += [(mode, x - 0.06, 0.6 + 0.06 * k) for k, mode in enumerate(modes)]
        return texts

    def start(self, fill):
        texts = [(self.via, 0.073, 0.026), (self.picked[0], 0.078, 0.126), ('开始挑战', 0.88, 0.908), self.ESC]
        for mode, lv, y in self.tiers():
            chosen = lv == self.picked[1] and mode in ('', self.picked[0])
            fill(0.02, y - 0.02, 0.19, y + 0.02, 170 if chosen else 60)
            texts += [(f'Lv.{lv}', 0.147, y)] + ([(mode, 0.045, y)] if mode else [])
        if self.via == '委托密函':
            texts.append((self.picked[2], 0.64, 0.855))
        return texts

    def click(self, x, y):
        super().click(x, y)
        near = lambda a, b, wide=0.04, high=0.025: abs(x - a) < wide and abs(y - b) < high
        if self.at == 'main_menu':
            # 图标在名称上面
            hit = next((t for t, (a, b) in self.TILES.items() if near(a, b - 0.04)), None)
            self.at = 'bag' if hit == '背包' else self.at
        elif self.at == 'book' and near(x, 0.027):
            self.section = next((t for t, a in self.SECTIONS.items() if near(a, y)), self.section)
        elif self.at == 'book' and self.section == '歧路足音' and near(0.6, 0.7):
            self.at = 'maze'
        elif self.at == 'book' and self.section == '委托':
            self.on_commission(near, x, y)
        elif self.at == 'start' and x < 0.2:
            hit = next((t for t in self.tiers() if near(x, t[2], high=0.02)), None)
            if hit:
                self.picked = (hit[0] or self.picked[0], hit[1], *self.picked[2:])

    def on_commission(self, near, x, y):
        if near(x, 0.157):
            self.tab = next((t for t, a in self.TABS.items() if near(a, y, wide=0.06)), self.tab)
        elif self.tab == '委托' and x < 0.7:
            hit = next((t for t, a in self.card_xs().items() if near(a, 0.42, wide=0.075, high=0.2)), None)
            if hit:
                self.at, self.via, self.picked = 'start', '委托', (hit, 40)
        elif self.tab == '夜航手册':
            self.level = next((lv for lv, b in self.level_ys().items() if near(0.075, b) and b < 0.87), self.level)
            hit = next((name for name, b in self.rows() if near(0.62, b)), None)
            if hit:
                self.at, self.via, self.picked = 'start', '夜航手册', ('避险', self.level, hit)
        elif self.tab == '委托密函':
            # 不管点的是哪一个委托，进去以后选中的都是这一栏的第一个
            for column, (_, modes) in self.letters.items():
                if any(near(self.HEADS[column] - 0.06, 0.6 + 0.06 * k) for k in range(len(modes))):
                    self.at, self.via, self.picked = 'start', '委托密函', (modes[0], 40, column)

    def key(self, name):
        super().key(name)
        if name == 'l' and self.at == 'world':
            self.at = 'book'
        elif name == 'esc':
            self.at = {'world': 'main_menu', 'bag': 'main_menu', 'start': 'book', 'maze': 'book'}.get(self.at, 'world')

    def scroll(self, x, y, notches):
        super().scroll(x, y, notches)
        if self.at != 'book' or self.section != '委托':
            return
        if self.tab == '委托':
            self.cards = min(63, max(0, self.cards - notches))
        elif self.tab == '夜航手册' and x < 0.12:
            self.column = min(5, max(0, self.column - notches))
        elif self.tab == '夜航手册':
            # 一次最多只挪四行
            self.scrolled[self.level] = min(self.bottom(self.level), max(0, self.scrolled[self.level] - max(-12, min(12, notches))))


class TestWholeTrips(unittest.TestCase):
    def test_every_mission_card_is_found_from_either_end_of_the_list(self):
        for cards in (0, 63):
            for mode in BookBackend.MISSIONS:
                with self.subTest(mode, cards=cards):
                    game = BookBackend(cards=cards)
                    Nav(game).go(Mission(mode))
                    self.assertEqual((game.at, game.picked[0]), ('start', mode))

    def test_the_wanted_mission_level_is_chosen(self):
        for lv in (40, 50, 60, 70):
            with self.subTest(lv=lv):
                game = BookBackend()
                Nav(game).go(Mission('扼守/无尽', lv=lv))
                self.assertEqual((game.at, game.picked), ('start', ('扼守/无尽', lv)))

    def test_a_level_the_mission_does_not_have_is_reported(self):
        game = BookBackend()
        with self.assertRaisesRegex(NavError, '「扼守/无尽」不支持 Lv.65，请选择以下等级：Lv.40、Lv.50、Lv.60、Lv.70'):
            Nav(game).go(Mission('扼守/无尽', lv=65))
        self.assertEqual(game.picked, ('扼守/无尽', 40))

    def test_another_mission_already_open_is_left_first(self):
        game = BookBackend('start', '委托')
        game.via, game.picked = '委托', ('避险', 60)
        Nav(game).go(Mission('驱离', lv=60))
        self.assertEqual((game.at, game.picked), ('start', ('驱离', 60)))

    def test_nightbook_rows_are_counted_from_the_top_of_the_list(self):
        # 列表记着上次停在最下面
        for level, row in ((65, 0), (65, 4), (65, 13), (80, 6)):
            with self.subTest(level=level, row=row):
                game = BookBackend(rows_at=27)
                Nav(game).go(Nightbook(level, row))
                self.assertEqual((game.at, game.picked), ('start', ('避险', level, BookBackend.ROWS[row])))

    def test_a_named_nightbook_row_is_found_above_and_below(self):
        for rows_at in (0, 27):
            for name in (BookBackend.ROWS[0], BookBackend.ROWS[13]):
                with self.subTest(name, rows_at=rows_at):
                    game = BookBackend(rows_at=rows_at)
                    Nav(game).go(Nightbook(65, name))
                    self.assertEqual((game.at, game.picked), ('start', ('避险', 65, name)))

    def test_a_nightbook_mission_that_was_already_open_is_not_taken_for_the_wanted_row(self):
        game = BookBackend('start', '委托', '夜航手册')
        game.level, game.via, game.picked = 65, '夜航手册', ('避险', 65, BookBackend.ROWS[1])
        Nav(game).go(Nightbook(65, 3))
        self.assertEqual((game.at, game.picked), ('start', ('避险', 65, BookBackend.ROWS[3])))

    def test_a_row_whose_button_is_unreadable_is_not_swapped_for_its_neighbour(self):
        game = BookBackend()
        game.unread = BookBackend.ROWS[2], 0
        Nav(game).go(Nightbook(65, 2))
        self.assertEqual(game.picked, ('避险', 65, BookBackend.ROWS[2]))

    def test_a_missing_nightbook_row_is_reported_with_the_whole_list(self):
        for row in (14, '迷途收割者'):
            with self.subTest(row=row):
                game = BookBackend()
                with self.assertRaises(NoSuchEntry) as raised:
                    Nav(game).go(Nightbook(65, row))
                self.assertIsNone(game.picked)
                if row == 14:
                    self.assertEqual(raised.exception.names, list(BookBackend.ROWS))

    def test_rows_learned_once_save_scrolling_to_the_top(self):
        to_top = ('scroll', 30)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'nav_cache.json')
            with open(path, 'w', encoding='utf-8') as f:
                f.write('{"names/65"')
            for scrolls in (True, False):
                game = BookBackend()
                Nav(game, cache_path=path).go(Nightbook(65, 7))
                self.assertEqual(game.picked[2], BookBackend.ROWS[7])
                self.assertEqual(to_top in game.actions, scrolls)

    LETTERS = {
        '角色': (3, ('避险', '驱逐', '调停')),
        '武器': (2, ('追缉', '避险', '扼守/无尽')),
        '魔之楔': (0, ('探险/无尽', '驱离', '护送')),
    }

    def test_the_wanted_letter_mission_is_selected_inside_its_column(self):
        for target, picked in (
            (Letter('/无尽', '武器'), ('扼守/无尽', 40, '武器')),
            (Letter('/无尽'), ('扼守/无尽', 40, '武器')),
            (Letter('避险', '武器'), ('避险', 40, '武器')),
            (Letter('调停'), ('调停', 40, '角色')),
        ):
            with self.subTest(target=target):
                game = BookBackend(letters=self.LETTERS)
                Nav(game).go(target)
                self.assertEqual((game.at, game.picked), ('start', picked))

    def test_a_letter_mission_that_is_not_there_this_hour_is_reported(self):
        game = BookBackend(letters=self.LETTERS)
        with self.assertRaises(NotOffered) as raised:
            Nav(game).go(Letter('/无尽', '角色'))
        self.assertEqual(raised.exception.offered['角色'], ['避险', '驱逐', '调停'])
        self.assertIsNone(raised.exception.offered['魔之楔'])
        self.assertIsNone(game.picked)

    def test_the_bag_is_opened_from_the_main_menu(self):
        game = BookBackend('book')
        Nav(game).go(Menu('背包'))
        self.assertEqual(game.at, 'bag')
        with self.assertRaisesRegex(NavError, '主菜单中未找到「铸造」'):
            Nav(game).go(Menu('铸造'))

    def test_a_page_is_opened_from_its_section(self):
        game = BookBackend('bag')
        Nav(game).go(Page('迷津'))
        self.assertEqual(game.at, 'maze')


if __name__ == '__main__':
    unittest.main()
