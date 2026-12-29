# 界面判据测试：真实画面上的图标和读到的文字
import unittest

import numpy as np

from src.device.base import Screen
from src.dna_ui.Defs import REWARD_COUNT_BOX
from src.nav import screens as S
from src.run import observe as O
from src.run.mission import MissionControl
from tests.support.still import Still, shot, words

# 每张图应当认成的阶段
PHASES = {
    'action_dialog_calamity': O.ROUND_DIALOG,
    'action_dialog_defence': O.ROUND_DIALOG,
    'esc_menu': O.ESC_MENU,
    'letter_reward': O.LETTER_REWARD,
    'letter_select_from_ingame': O.LETTER,
    'manual_select_from_start': O.MANUAL,
    'reset_confirm': O.OTHER,
    'result_defence': O.RESULT,
    'start_screen_defence': O.START,
    'start_screen_explore_attr': O.START,
    'start_screen_3': O.OTHER,
    'start_screen_other_layout': O.START,
    'syr_hud': O.IN_RUN,
    'syr_hud_fighting': O.IN_RUN,
    'syr_result': O.OTHER,
    'syr_start': O.OTHER,
    'theatre_esc_menu': O.ESC_MENU,
    'theatre_fighting': O.IN_RUN,
    'theatre_fighting_layer2': O.IN_RUN,
    'theatre_restart_confirm': O.OTHER,
    'theatre_result_fail': O.OTHER,
    'theatre_result_win': O.OTHER,
    'theatre_start': O.IN_RUN,
}


def classify(name, img=None):
    """只看文字就能认的界面没有图。"""
    img = np.zeros((720, 1280, 3), np.uint8) if img is None else img
    return S.classify(Screen(img, words(name)), S.load_atlas())


class TestWorldMenuIcon(unittest.TestCase):
    def test_the_world_is_recognised_without_any_text(self):
        img = np.full((720, 1280, 3), 120, np.uint8)
        self.assertIsNone(S.detect_world(Screen(img, []), None))
        for top in (23, 30, 37):
            img[top : top + 4, 26:44] = 255
        self.assertEqual(S.detect_world(Screen(img, []), None), ('world', {}))
        self.assertLess(S.icon_score(img, 'run_exit', S.RUN_EXIT_BOX), S.ICON_MIN)


class TestKeptImages(unittest.TestCase):
    def test_phases(self):
        for name, phase in PHASES.items():
            with self.subTest(name):
                self.assertEqual(O.observe(Still(name)), phase)

    def test_a_result_page_whose_icons_look_different_is_read_by_its_words(self):
        still = Still('result_defence')
        still.img = np.full((720, 1280, 3), 60, np.uint8)
        self.assertEqual(O.observe(still), O.RESULT)

    def test_the_chosen_enemy_element(self):
        name = 'start_screen_explore_attr'
        screen, info = classify(name, shot(name))
        self.assertEqual((screen, info['mode'], info['element']), ('start', '探险/无尽', '水'))

    def test_the_theatre_result_has_a_way_back(self):
        for name in ('theatre_result_fail', 'theatre_result_win'):
            with self.subTest(name):
                screen, info = classify(name)
                self.assertEqual(screen, 'challenge_result')
                self.assertAlmostEqual(info['back']['y'], 0.936, delta=0.01)

    def test_a_run_with_rewards_is_not_one_without(self):
        screen, info = classify('esc_menu')
        self.assertEqual((screen, info['nothing_earned']), ('dungeon_menu', False))

    def test_manual_popups(self):
        self.assertEqual(classify('manual_select_from_start'), ('manual_popup', {'before_run': True}))
        self.assertEqual(classify('manual_select_next_round'), ('manual_popup', {'before_run': False}))

    def test_result(self):
        self.assertEqual(classify('result_defence'), ('result', {}))

    def test_the_reward_that_is_picked(self):
        mission = MissionControl(Still('letter_reward'), {})
        self.assertEqual([bool(mission.reward_selected(i)) for i in range(len(REWARD_COUNT_BOX))], [True, False, False])


if __name__ == '__main__':
    unittest.main()
