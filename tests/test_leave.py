# 中止步骤后立即离开关卡
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock

from src.nav import NavError, World
from src.run.leave import REWARD, TRIES, quit_run
from src.run.mission import LETTER_REWARD_DEFAULT, LETTER_REWARD_WAIT_USER, MissionStuck


class Leaving:
    """每次操作后换到 screens 里的下一个画面。"""

    RUN = ('dungeon', 'dungeon_menu', 'round_dialog', 'exit_confirm', 'letter_popup', 'manual_popup')

    def __init__(self, *screens, **settings):
        self.screens, self.done, self.settings, self.dev = list(screens), [], settings, NS(sleep=Mock())
        self.log = Mock()

    def where(self):
        at = self.screens[0]
        name = at.removeprefix('start_').removeprefix('unread_')
        info = {'before_run': at.startswith('start_')}
        if name == 'exit_confirm':
            info = {'confirm': None if at.startswith('unread_') else {'x': 0.6, 'y': 0.58}}
        return NS(screen=name, info=info, in_run=name in self.RUN and not info.get('before_run'))

    def act(self, what):
        self.done.append(what)
        if len(self.screens) > 1:
            self.screens.pop(0)

    def go(self, target):
        assert target == World()
        self.done.append('go')

    def tap(self, x, y):
        if self.screens[0] == 'manual_popup':
            self.done.append('no manual')
        else:
            self.act('tap')

    def letter_reward_popup(self):
        return self.screens[0] == 'reward'

    def letter_reward(self):
        self.act(self.settings.get(REWARD))

    def give_up(self):
        self.act('give_up')

    def retreat(self):
        self.act('retreat')

    def confirm_letter(self, n, between_rounds):
        self.act(('letter', n, between_rounds))

    def drop_rate(self, between_rounds):
        self.act(('manual', between_rounds))

    def must(self, cond, what, timeout=None, act=None):
        act()
        if not cond():
            raise MissionStuck(what)

    def until(self, cond, timeout=None, act=None):
        for _ in range(3):
            if cond():
                return True
            act()
        return False


class LeaveTest(unittest.TestCase):
    def leave(self, *screens, **settings):
        self.game = Leaving(*screens, **settings)
        quit_run(self.game, self.game)
        return self.game.done

    def test_each_screen(self):
        for screen, expected in (
            ('dungeon', 'give_up'),
            ('dungeon_menu', 'give_up'),
            ('round_dialog', 'retreat'),
            ('exit_confirm', 'tap'),
        ):
            self.assertEqual(self.leave(screen, 'result'), [expected, 'go'], screen)

    def test_a_level_already_left_needs_nothing_more(self):
        self.assertEqual(self.leave('world'), ['go'])

    def test_navigation_never_starts_while_still_in_the_level(self):
        with self.assertRaisesRegex(NavError, '请在游戏中手动退出'):
            self.leave('unread_exit_confirm')
        self.assertEqual(self.game.done, [])

    def test_windows_between_rounds_use_nothing(self):
        self.assertEqual(
            self.leave('manual_popup', 'letter_popup', 'dungeon', 'result'),
            ['no manual', ('manual', True), ('letter', -1, True), 'give_up', 'go'],
        )
        # 关卡开始前的同样两个窗口，导航会退出
        self.assertEqual(self.leave('start_letter_popup'), ['go'])

    def test_the_reward_is_taken_without_waiting_for_the_player(self):
        self.assertEqual(self.leave('reward', 'result', **{REWARD: LETTER_REWARD_WAIT_USER}), [LETTER_REWARD_DEFAULT, 'go'])

    def test_a_reward_that_cannot_be_read_falls_back_to_the_default(self):
        self.game = Leaving('reward', 'result', **{REWARD: '持有最少的'})
        real = self.game.letter_reward

        def once():
            if self.game.settings[REWARD] != LETTER_REWARD_DEFAULT:
                raise MissionStuck('未能读取')
            real()

        self.game.letter_reward = once
        quit_run(self.game, self.game)
        self.assertEqual(self.game.done, [LETTER_REWARD_DEFAULT, 'go'])

    def test_a_run_that_stays_open_is_an_error(self):
        with self.assertRaisesRegex(NavError, '请在游戏中手动退出'):
            self.leave('dungeon')
        self.assertEqual(self.game.done, ['give_up'] * TRIES)
        with self.assertRaisesRegex(NavError, '未能退出关卡：结束挑战确认弹窗未关闭'):
            self.leave('exit_confirm')


if __name__ == '__main__':
    unittest.main()
