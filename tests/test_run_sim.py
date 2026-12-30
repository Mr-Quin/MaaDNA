# 用模拟的游戏跑真的 RunLoop：一局几轮、自动轮次、撤离、结算，以及实跑里遇到过的毛病
import unittest

from src.run import loop as L
from src.run import observe as O
from tests.sim_game import Fighter, SimGame


def play(job, behaviours=(Fighter,), **faults):
    game = SimGame(**faults)
    loop = L.RunLoop(
        game,
        job,
        observer=O.Observer(game, game.look),
        clock=lambda: game.now,
        behaviours=behaviours,
        mission=game,
        skills=game,
        keys={},
        checkpoint=game.checkpoint,
    )
    loop.run()
    return game, loop


class TestRunSim(unittest.TestCase):
    def test_three_rounds_play_on_auto_and_end_by_themselves(self):
        game, loop = play(L.Job('target', rounds=3, runs=1))
        self.assertEqual((loop.runs_done, game.rounds_played), (1, 3))
        self.assertIn(('auto', 2), game.calls)
        self.assertNotIn('retreat', game.calls)
        self.assertEqual([s for s in game.slugs if s.startswith('run1-round')], ['run1-round1', 'run1-round2', 'run1-round3'])
        self.assertLess(game.now, 150)

    def test_one_round_retreats_at_the_first_dialog(self):
        game, loop = play(L.Job('target', rounds=1, runs=1))
        self.assertEqual((loop.runs_done, game.rounds_played), (1, 1))
        self.assertEqual(game.calls.count('retreat'), 1)

    def test_runs_follow_each_other_from_the_result_screen(self):
        game, loop = play(L.Job('target', rounds=1, runs=3))
        self.assertEqual(loop.runs_done, 3)
        self.assertEqual(game.calls.count('start'), 3)
        self.assertEqual(game.phase, 'world')

    def test_a_dropped_retreat_click_is_tried_again(self):
        game, loop = play(L.Job('target', rounds=1, runs=1), ignore_quits=1)
        self.assertEqual(loop.runs_done, 1)
        self.assertEqual(game.calls.count('retreat'), 2)

    def test_auto_rounds_that_did_not_take_end_the_run_after_one_round(self):
        game, loop = play(L.Job('target', rounds=3, runs=1), auto_ignored=True)
        self.assertEqual((loop.runs_done, game.rounds_played), (1, 1))
        self.assertIn('run1-leave', game.slugs)

    def test_a_result_screen_that_cannot_be_read_still_ends_the_job(self):
        game, loop = play(L.Job('target', rounds=1, runs=1), result_unreadable=True)
        self.assertEqual(loop.runs_done, 1)
        self.assertEqual(game.calls.count('start'), 1)

    def test_expulsion_plays_every_round_although_each_ends_on_a_result_screen(self):
        # 进度一直读不出来，四轮加起来比超时时间长
        for mode in ('驱离', '驱逐', '避险'):
            with self.subTest(mode):
                game, loop = play(
                    L.Job('target', rounds=4, runs=1), behaviours=L.BEHAVIOURS, mode=mode, round_secs=(50,), result_each_round=True
                )
                self.assertIn(('auto', 3), game.calls)
                self.assertEqual((loop.runs, game.rounds_played), ([('打完', 4)], 4))
                self.assertEqual([game.calls.count(done) for done in ('start', 'reset', 'retreat', 'give_up')], [1, 1, 0, 0])


if __name__ == '__main__':
    unittest.main()
