# 驱离类关卡：开局先复位角色；按进度算超时，进度在涨就一直打，不动才放弃
import unittest

from src.run import expulsion as E
from tests.support.kit import FakeKit, Mission


class TestTakingPosition(unittest.TestCase):
    def begin(self, settings, **kw):
        kit = FakeKit(settings=settings, **kw)
        return E.Expulsion(kit).begin(), kit

    def test_resetting_the_character_then_stepping_off_the_wall(self):
        ok, kit = self.begin({})
        self.assertTrue(ok)
        self.assertEqual((kit.mission.reset_count, kit.dev.keys), (1, ['w']))

    def test_a_reset_that_fails_leaves_the_run(self):
        ok, kit = self.begin({}, mission=Mission(resets=False))
        self.assertFalse(ok)
        self.assertTrue(kit.mission.gave_up)


class TestExpulsionTimeout(unittest.TestCase):
    def setUp(self):
        self.now = [1000.0]

    def play(self, readings, seconds):
        kit = FakeKit({E.PROGRESS_BOX: readings}, settings={"超时时间": 60}, clock=lambda: self.now[0])
        behaviour = E.Expulsion(kit)
        alive = True
        for _ in range(seconds // E.PROGRESS_EVERY):
            self.now[0] += E.PROGRESS_EVERY
            alive = behaviour.tick()
            if not alive:
                break
        return kit, alive

    def test_a_slow_run_that_keeps_progressing_is_not_given_up(self):
        readings = ['已驱逐敌人：%d/40' % (k // 3) for k in range(120)]
        kit, alive = self.play(readings, 300)
        self.assertTrue(alive)
        self.assertFalse(kit.mission.gave_up)

    def test_a_run_stuck_at_the_same_count_is_given_up(self):
        kit, alive = self.play(['已驱逐敌人：12/40', '已驱逐敌人：24/40'], 300)
        self.assertFalse(alive)
        self.assertTrue(kit.mission.gave_up)

    def test_misread_numbers_do_not_keep_a_stuck_run_alive(self):
        readings = ['血清 30%', '血清 3O%', '', '血清 30%', '2440'] * 30
        kit, alive = self.play(readings, 300)
        self.assertTrue(kit.mission.gave_up)

    def test_a_new_auto_round_restarts_the_timer(self):
        kit = FakeKit(settings={"超时时间": 60}, clock=lambda: self.now[0])
        behaviour = E.Expulsion(kit)
        for step in range(100 // E.PROGRESS_EVERY):
            self.now[0] += E.PROGRESS_EVERY
            if self.now[0] - 1000 == 45:
                behaviour.next_round()
            self.assertTrue(behaviour.tick(), self.now[0] - 1000)
        self.assertFalse(kit.mission.gave_up)

    def test_skills_fire_every_tick(self):
        kit, _ = self.play(['已驱逐敌人：1/40'], 20)
        self.assertEqual(kit.skills.ticks, 4)


if __name__ == '__main__':
    unittest.main()
