# 开局、手册、密函、密函奖励、撤离这些按钮：点对地方，界面换了才算点到
import unittest
from unittest.mock import patch

import numpy as np

from src.device.base import Device
from src.dna_ui.Defs import COORD, REF_HEIGHT, REF_WIDTH, REWARD_COUNT_BOX, Ui
from src.run import mission as M

START = (Ui.START_SCREEN_START,)
MANUAL = (Ui.MANUAL_SELECT_NOT_USE,)
LETTER = (Ui.LETTER_SELECT_NOT_USE,)
REWARD = (Ui.LETTER_REWARD_CONFIRM,)
RESULT = (Ui.RESULT_AGAIN_BTN,)
DIALOG = (Ui.ACTION_DIALOG_RETREAT,)
IN_RUN = ('lv_text',)


def at(coord):
    x, y = coord
    return round(x / REF_WIDTH, 4), round(y / REF_HEIGHT, 4)


def centre(box):
    x0, y0, x1, y1 = box
    return at(((x0 + x1) / 2, (y0 + y1) / 2))


class FakeGame(Device):
    """screen 是画面上能认出的模板；clicks 把点到的坐标接到下一个画面上，点别处没反应。"""

    def __init__(self, screen, clicks=None, texts=None, selected=None, width=1600):
        self.screen = screen
        self.clicks = dict(clicks or {})
        self.texts = texts or {}
        self.selected = selected
        self.width = width
        self.now = 0.0
        self.taps = []
        self.keys = []

    def frame(self):
        return np.zeros((self.width * 9 // 16, self.width, 3), np.uint8)

    def find(self, img, label, region=None, threshold=None):
        if label == 'reward_selected':
            return self.selected is not None and self.selected == self.reward_slot(region)
        return label in self.screen

    def reward_slot(self, region):
        return next(i for i, b in enumerate(REWARD_COUNT_BOX) if abs(region[0] - b[0] / REF_WIDTH) < 0.05)

    def ocr_region(self, scr, x0, y0, x1, y1, scale=2.0):
        self.scale = scale
        return [{'t': t, 'x': x0, 'y': y0} for box, t in self.texts.items() if abs(box[0] - x0) < 0.01 and abs(box[1] - y0) < 0.01]

    def click(self, x, y):
        spot = round(x, 4), round(y, 4)
        self.taps.append(spot)
        then = self.clicks.get(spot)
        if callable(then):
            then()
        elif then is not None:
            self.screen = then

    def key(self, name, hold=None):
        self.keys.append(name)

    def sleep(self, seconds):
        self.now += seconds


def control(game, **settings):
    return M.MissionControl(game, settings, log=lambda msg: None, clock=lambda: game.now)


class TestStart(unittest.TestCase):
    def test_the_start_button_is_pressed_until_the_next_popup_shows(self):
        game = FakeGame(START, {at(COORD.START_SCREEN_BTN): MANUAL})
        control(game).start()
        self.assertEqual(game.taps, [at(COORD.START_SCREEN_BTN)])

    def test_a_result_screen_starts_the_next_run_with_again(self):
        game = FakeGame(RESULT, {at(COORD.RESULT_AGAIN): LETTER})
        control(game).start()
        self.assertEqual(game.taps, [at(COORD.RESULT_AGAIN)])

    def test_a_run_that_starts_straight_away_counts_as_started(self):
        game = FakeGame(START, {at(COORD.START_SCREEN_BTN): IN_RUN})
        control(game).start()
        self.assertEqual(game.screen, IN_RUN)

    def test_a_popup_that_is_already_open_is_not_clicked_through(self):
        for screen in (MANUAL, LETTER, IN_RUN):
            game = FakeGame(screen)
            control(game).start()
            self.assertEqual(game.taps, [], screen)

    def test_a_start_button_that_does_nothing_is_stuck(self):
        game = FakeGame(START)
        with self.assertRaisesRegex(M.MissionStuck, '点击「开始」或「再次进行」后界面未切换'):
            control(game).start()
        self.assertGreater(len(game.taps), 1)

    def test_no_start_button_at_all_is_stuck_without_clicking(self):
        game = FakeGame(())
        with self.assertRaisesRegex(M.MissionStuck, '未找到「开始」或「再次进行」按钮'):
            control(game).start()
        self.assertEqual(game.taps, [])


class TestDropRate(unittest.TestCase):
    def test_the_popup_before_the_run_is_confirmed_with_start_challenge(self):
        game = FakeGame(MANUAL, {at(COORD.MANUAL_CONFIRM): ()})
        control(game).drop_rate()
        self.assertEqual(game.taps, [at(COORD.MANUAL_CONFIRM)])

    def test_the_popup_between_rounds_has_one_button_in_the_middle(self):
        game = FakeGame(MANUAL, {at(COORD.MANUAL_CONFIRM_NEXT): ()})
        control(game).drop_rate(between_rounds=True, round_now=1)
        self.assertEqual(game.taps, [at(COORD.MANUAL_CONFIRM_NEXT)])

    def test_the_chosen_manual_is_picked_before_confirming(self):
        # 从左到右依次是不使用、100%、200%、800%、2000%，格子隔 130
        for item, x in (('100%', 674), ('200%', 804), ('800%', 934), ('2000%', 1064)):
            game = FakeGame(MANUAL, {at(COORD.MANUAL_CONFIRM): ()})
            control(game, 委托手册=item).drop_rate()
            self.assertEqual(game.taps, [at((x, 394)), at(COORD.MANUAL_CONFIRM)], item)

    def test_listed_rounds_get_the_manual_and_the_others_do_not(self):
        settings = {'委托手册': '800%', '委托手册指定轮次': '1,3'}
        for between, round_now, used in ((False, 0, True), (True, 1, False), (True, 2, True), (True, 0, False)):
            game = FakeGame(MANUAL, {at(COORD.MANUAL_CONFIRM): (), at(COORD.MANUAL_CONFIRM_NEXT): ()})
            control(game, **settings).drop_rate(between_rounds=between, round_now=round_now)
            self.assertEqual(at(COORD.MANUAL_ITEM['800%']) in game.taps, used, (between, round_now))

    def test_a_popup_that_never_closes_is_stuck(self):
        game = FakeGame(MANUAL)
        with self.assertRaisesRegex(M.MissionStuck, '委托手册'):
            control(game).drop_rate()


class TestLetter(unittest.TestCase):
    def test_the_first_letter_is_picked_from_the_second_slot_then_confirmed(self):
        game = FakeGame(LETTER, {at(COORD.LETTER_CONFIRM): ()})
        control(game).letter()
        self.assertEqual(game.taps, [centre(COORD.LETTER_FIRST), at(COORD.LETTER_CONFIRM)])

    def test_between_rounds_the_confirm_button_sits_further_left(self):
        game = FakeGame(LETTER, {at(COORD.LETTER_INGAME_CONFIRM): ()})
        control(game).letter(between_rounds=True)
        self.assertEqual(game.taps[-1], at(COORD.LETTER_INGAME_CONFIRM))

    def test_a_window_that_closed_by_itself_is_not_clicked(self):
        game = FakeGame(IN_RUN)
        control(game).letter(between_rounds=True)
        self.assertEqual(game.taps, [])


class LetterBox(FakeGame):
    """密函弹窗。names 是持有的密函，点哪一格左边就写哪个名称，labels 是读出来的字和名称不一样的。"""

    def __init__(self, *names, labels=None):
        super().__init__(LETTER, {at(COORD.LETTER_CONFIRM): ()})
        self.names, self.labels, self.shown = names, labels or {}, ''
        self.counts = {}
        # 前几次点击没有反应
        self.deaf = 0

    def frame(self):
        img = np.full((900, 1600, 3), 150, np.uint8)
        x0, y0, x1, y1 = COORD.LETTER_COUNT
        for n in range(len(self.names)):
            img[y0:y1, x0 + n * COORD.LETTER_STEP : x1 + n * COORD.LETTER_STEP] = 10
        return img

    def ocr_region(self, scr, x0, y0, x1, y1, scale=2.0):
        if abs(y0 - COORD.LETTER_COUNT[1] / REF_HEIGHT) < 0.001:
            n = round((x0 * REF_WIDTH - COORD.LETTER_COUNT[0]) / COORD.LETTER_STEP)
            return [{'t': self.counts.get(self.names[n], ''), 'x': x0, 'y': y0}]
        if self.shown is None:
            return [{'t': '无法获得密函奖励', 'x': x0, 'y': y0}]
        return [{'t': '密函：' + self.labels.get(self.shown, self.shown), 'x': x0, 'y': y0}]

    def click(self, x, y):
        if self.deaf:
            self.deaf -= 1
            self.taps.append((round(x, 4), round(y, 4)))
            return
        super().click(x, y)
        for n, name in [*enumerate(self.names), (-1, None)]:
            if (round(x, 4), round(y, 4)) == at(control(self).letter_cell(n)):
                self.shown = name


class TestBestLetter(unittest.TestCase):
    def used(self, game, rank):
        self.told = []
        self.mission = M.MissionControl(game, {}, tell=self.told.append, clock=lambda: game.now, letter_rank=rank)
        self.mission.letter()
        self.assertEqual(game.taps[-1], at(COORD.LETTER_CONFIRM))
        return game.shown

    def test_the_letter_with_the_lowest_rank_is_used(self):
        self.assertEqual(self.used(LetterBox('甲', '乙', '丙'), {'甲': 1, '乙': 0, '丙': 0}.get), '乙')
        self.assertEqual(self.told, ['使用「乙」密函（持有：甲、乙、丙）'])

    def test_the_names_are_read_again_only_when_they_changed(self):
        game = LetterBox('甲', '乙')
        self.used(game, {'甲': 1, '乙': 0, '丙': 2}.get)
        for names, used, told in ((('甲', '乙'), '乙', 1), (('甲', '丙'), '甲', 2), (('丙',), '丙', 3)):
            game.names, game.screen = names, LETTER
            self.mission.letter()
            self.assertEqual((game.shown, len(self.told)), (used, told))

    def test_the_next_run_uses_the_names_already_read(self):
        game, told, letters = LetterBox('甲', '乙'), [], []
        for _ in range(2):
            game.screen, game.shown = LETTER, '甲'
            M.MissionControl(
                game, {}, tell=told.append, clock=lambda: game.now, letter_rank={'甲': 0, '乙': 1}.get, letters=letters
            ).letter()
        self.assertEqual((told, letters), (['使用「甲」密函（持有：甲、乙）'], ['甲', '乙']))

    def chosen(self, game, *names):
        return M.MissionControl(
            game, {}, clock=lambda: game.now, letter_rank=lambda n: names.index(n) if n in names else 9, only=lambda n: n in names
        )

    def test_only_a_chosen_letter_is_offered_with_its_count(self):
        game = LetterBox('甲', '乙', '丙')
        game.counts = {'乙': '12'}
        self.assertEqual(self.chosen(game, '丙', '乙').allowed_letter(), (2, 1))
        self.assertEqual(self.chosen(game, '乙').allowed_letter(), (1, 12))
        for wrong in ('', 'x3', '12345', '0'):
            game.counts = {'乙': wrong}
            self.assertEqual(self.chosen(game, '乙').allowed_letter(), (1, 1), wrong)
        self.assertEqual(self.chosen(game, '丁').allowed_letter(), (None, 0))
        self.assertNotIn(at(COORD.LETTER_CONFIRM), game.taps)

    def test_no_letters_at_all_forgets_the_names_read_before(self):
        game = LetterBox('甲')
        mission = self.chosen(game, '甲')
        self.assertEqual(mission.allowed_letter(), (0, 1))
        game.names = ()
        self.assertEqual(mission.allowed_letter(), (None, 0))

    def test_a_letter_that_was_not_chosen_is_swapped_for_none(self):
        game = LetterBox('甲', '乙')
        game.clicks = {at(COORD.LETTER_INGAME_CONFIRM): ()}
        mission = self.chosen(game, '乙')
        for shown in ('乙', ''):
            game.shown = shown
            self.assertFalse(mission.refuse_letter())
        self.assertEqual(game.taps, [])
        game.shown = '甲'
        self.assertTrue(mission.refuse_letter())
        x0, y0, x1, y1 = COORD.LETTER_FIRST
        self.assertEqual(game.taps, [at(((x0 + x1) / 2 - COORD.LETTER_STEP, (y0 + y1) / 2)), at(COORD.LETTER_INGAME_CONFIRM)])

    def test_nothing_is_confirmed_until_the_right_letter_is_selected(self):
        game = LetterBox('甲', '乙')
        mission = self.chosen(game, '甲')
        best, _ = mission.allowed_letter()
        self.assertEqual(game.shown, '乙')
        game.deaf, game.taps = 2, []
        mission.confirm_letter(best)
        self.assertEqual((game.shown, game.taps.count(at(COORD.LETTER_CONFIRM))), ('甲', 1))
        game.screen, game.shown, game.deaf, game.taps = LETTER, '乙', 99, []
        for n in (0, -1):
            with self.assertRaises(M.MissionStuck):
                mission.confirm_letter(n)
        self.assertNotIn(at(COORD.LETTER_CONFIRM), game.taps)

    def test_a_misread_name_is_not_a_swapped_letter(self):
        game = LetterBox('煜明', '止流')
        known = ('煜明', '止流')
        mission = self.chosen(game, '煜明')
        mission.only = lambda n: n == '煜明' if n in known else None
        mission.allowed_letter()
        game.taps = []
        for label in ('煜', '煌明'):
            game.shown, game.labels = '煜明', {'煜明': label}
            self.assertFalse(mission.refuse_letter(), label)
        # 淡入时读到的，过一会就变了
        game.shown, game.labels, reads = '煜明', {}, ['止流', '煜明']
        with patch.object(mission, 'letter_name', lambda: reads.pop(0)):
            self.assertFalse(mission.refuse_letter())
        self.assertEqual(game.taps, [])

    def test_a_window_left_open_keeps_only_a_chosen_letter(self):
        for shown, kept in (('乙', True), ('甲', False), ('', False)):
            game = LetterBox('甲', '乙')
            game.clicks = {at(COORD.LETTER_INGAME_CONFIRM): ()}
            game.shown = shown
            self.assertEqual(self.chosen(game, '乙').keep_letter(), kept)
            self.assertEqual(game.shown, '乙' if kept else None)

    def test_a_letter_that_may_not_be_used_is_not_announced(self):
        told, game = [], LetterBox('甲', '乙')
        mission = self.chosen(game, '丙')
        mission.tell = told.append
        self.assertEqual((mission.allowed_letter(), told), ((None, 0), []))

    def test_the_name_does_not_need_the_colon_and_may_take_two_lines(self):
        game = LetterBox('甲')
        lines = [{'t': '乙丙', 'x': 0.1, 'y': 0.6}, {'t': '密函甲', 'x': 0.1, 'y': 0.5}]
        game.ocr_region = lambda *args, **more: lines
        self.assertEqual(control(game).letter_name(), '甲乙丙')
        lines[:] = [{'t': '甲', 'x': 0.2, 'y': 0.579}, {'t': '密函：', 'x': 0.1, 'y': 0.581}]
        self.assertEqual(control(game).letter_name(), '甲')
        lines[:] = [{'t': '密画：甲', 'x': 0.1, 'y': 0.58}]
        self.assertEqual(control(game).letter_name(), '甲')

    def test_a_name_that_cannot_be_read_does_not_stop_the_run_and_is_read_again(self):
        game = LetterBox('甲', '乙', labels={'乙': ''})
        rank = lambda name: {'乙': 0}.get(name, 1)
        self.assertEqual(self.used(game, rank), '甲')
        game.labels, game.screen = {}, LETTER
        self.mission.letter()
        self.assertEqual(game.shown, '乙')


class TestLetterReward(unittest.TestCase):
    def counts(self, *numbers):
        return {M.ref_box(*box): f'持有数：{n}' for box, n in zip(REWARD_COUNT_BOX, numbers)}

    def test_the_default_reward_is_just_confirmed(self):
        game = FakeGame(REWARD, {at(COORD.LETTER_REWARD_CONFIRM): ()})
        control(game).letter_reward()
        self.assertEqual(game.taps, [at(COORD.LETTER_REWARD_CONFIRM)])

    def test_the_preferred_reward_is_picked_until_it_shows_the_tick(self):
        for strategy, counts, card in (
            ('持有数最少', (22, 5, 36440), 1),
            ('持有数最多', (22, 5, 36440), 2),
            ('持有数为0', (22, 5, 0), 2),
            ('持有数为0', (22, 0, 5), 1),
        ):
            with self.subTest(strategy, counts=counts):
                game, spot = (
                    FakeGame(REWARD, {at(COORD.LETTER_REWARD_CONFIRM): ()}, texts=self.counts(*counts)),
                    centre(REWARD_COUNT_BOX[card]),
                )
                # 第一下没点中
                game.clicks[spot] = lambda game=game, spot=spot, card=card: setattr(
                    game, 'selected', card if game.taps.count(spot) > 1 else None
                )
                control(game, 密函奖励偏好=strategy).letter_reward()
                self.assertEqual(game.taps, [spot, spot, at(COORD.LETTER_REWARD_CONFIRM)])

    def test_the_player_is_asked_and_nothing_is_clicked_until_they_choose(self):
        for answered in (True, False):
            with self.subTest(answered):
                game, asked = FakeGame(REWARD), []
                slept = game.sleep

                def sleep(seconds, game=game, slept=slept, answered=answered):
                    slept(seconds)
                    if answered and game.now > 240:
                        game.screen = IN_RUN

                game.sleep = sleep
                mission = M.MissionControl(
                    game, {'密函奖励偏好': '等待用户选择'}, log=lambda msg: None, clock=lambda game=game: game.now, ask=asked.append
                )
                if answered:
                    mission.letter_reward()
                else:
                    with self.assertRaisesRegex(M.MissionStuck, '5 分钟内未选择密函奖励'):
                        mission.letter_reward()
                self.assertEqual((asked, game.taps), (['请在 5 分钟内到游戏中选择密函奖励'], []))

    def test_no_reward_held_zero_times_keeps_the_default(self):
        game = FakeGame(REWARD, {at(COORD.LETTER_REWARD_CONFIRM): ()}, texts=self.counts(22, 5, 36440))
        control(game, 密函奖励偏好=M.LETTER_REWARD_COUNT_ZERO).letter_reward()
        self.assertEqual(game.taps, [at(COORD.LETTER_REWARD_CONFIRM)])

    def test_counts_are_read_larger_on_small_windows(self):
        game = FakeGame(REWARD, texts=self.counts(1, 2, 3), width=1600)
        control(game).reward_counts()
        self.assertEqual(game.scale, 2.0)
        game.width = 3200
        control(game).reward_counts()
        self.assertEqual(game.scale, 1.0)

    def test_unreadable_counts_are_stuck(self):
        game = FakeGame(REWARD, texts=self.counts(1, 2))
        with self.assertRaisesRegex(M.MissionStuck, '持有数'):
            control(game, 密函奖励偏好=M.LETTER_REWARD_COUNT_MAX).letter_reward()


class TestRetreatAndResult(unittest.TestCase):
    def test_retreat_is_pressed_until_the_dialog_goes_and_the_run_is_left(self):
        game = FakeGame(DIALOG + IN_RUN, {at(COORD.ACTION_RETREAT): ()})
        control(game).retreat()
        self.assertEqual(game.taps, [at(COORD.ACTION_RETREAT)])

    def test_a_retreat_that_keeps_the_run_going_is_stuck(self):
        game = FakeGame(DIALOG + IN_RUN, {at(COORD.ACTION_RETREAT): IN_RUN})
        with self.assertRaisesRegex(M.MissionStuck, '仍在局内'):
            control(game).retreat()

    def test_a_lost_run_says_try_again(self):
        self.assertTrue(control(FakeGame(RESULT, texts={M.RESULT_TITLE: '再接再厉'})).lost())
        self.assertFalse(control(FakeGame(RESULT, texts={M.RESULT_TITLE: '委托完成'})).lost())

    def test_a_loss_is_seen_once_the_title_has_faded_in(self):
        game = FakeGame(RESULT)
        read = game.ocr_region
        game.ocr_region = lambda *a, **k: read(*a, **k) if game.now >= 1.5 else []
        game.texts = {M.RESULT_TITLE: '再接再厉'}
        self.assertTrue(control(game).lost())

    def test_the_title_box_holds_the_title_where_a_loss_and_a_win_put_it(self):
        # 输了的结算多一行「今日剩余加成次数」，标题比赢了时高出一截
        lost, won = (0.553, 0.59), (0.617, 0.655)
        self.assertLessEqual(M.RESULT_TITLE[1], lost[0])
        self.assertGreaterEqual(M.RESULT_TITLE[3], won[1])

    def test_closing_the_menu_presses_escape(self):
        game = FakeGame(())
        control(game).close_menu()
        self.assertEqual(game.keys, ['esc'])


if __name__ == '__main__':
    unittest.main()
