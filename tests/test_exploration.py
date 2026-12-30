# 探险开局：走到装置前按交互键打开机关，再按 F 快速破解
import unittest

from src.run import exploration as X
from src.walk import approach
from tests.support.kit import FakeKit


class FakeWalker:
    """seen 是每次 find() 看到的标记，用完后重复最后一个。"""

    def __init__(self, seen=(None,)):
        self.seen = list(seen)
        self.turns = []

    def find(self, frame):
        return self.seen.pop(0) if len(self.seen) > 1 else self.seen[0]

    def face(self, x):
        self.turns.append(x)


class TestBegin(unittest.TestCase):
    def test_a_run_whose_device_is_already_open_goes_straight_to_fighting(self):
        kit = FakeKit({X.PROGRESS_BOX: ['血清 35%']})
        self.assertTrue(X.Exploration(kit).begin())
        self.assertEqual(kit.dev.keys, [])

    def test_no_marker_gives_the_run_up(self):
        kit = FakeKit()
        explore = X.Exploration(kit)
        explore.walker = lambda: type('W', (), {'wait_for_marker': lambda self, timeout: None})()
        self.assertFalse(explore.begin())
        self.assertTrue(kit.mission.gave_up)


class SpawnWalker(FakeWalker):
    def __init__(self, x, y):
        super().__init__([(x, 40)])
        self.last_y = y
        self.walked = []

    def wait_for_marker(self, timeout):
        return self.find(None)

    def run(self, seen, arrive):
        self.walked.append((seen, arrive))


class TestKnownMaps(unittest.TestCase):
    def begin(self, x, y):
        shown = {approach.PROMPT_BOX: [approach.PROMPT], X.QUICK_SOLVE_BOX: ['', X.QUICK_SOLVE, X.QUICK_SOLVE, ''], X.SOLVED_BOX: ['']}
        kit = FakeKit(shown)
        explore = X.Exploration(kit)
        walker = SpawnWalker(x, y)
        explore.walker = lambda: walker
        return kit, walker, explore.begin()

    def assert_followed_at_once(self, kit, walker, x):
        # 从开局看到的标记走过去，离装置 5 米时停下；没有先直走，只按了交互和快速破解
        self.assertEqual(walker.walked, [((x, 40), 5)])
        self.assertEqual(kit.dev.keys, ['g', 'f'])

    def test_the_ground_map_follows_the_marker(self):
        kit, walker, ok = self.begin(-0.07, 0.306)
        self.assertTrue(ok)
        self.assert_followed_at_once(kit, walker, -0.07)

    def test_the_platform_map_goes_straight_off_the_ledge_first(self):
        order = []
        walker = SpawnWalker(-0.378, 0.579)
        walker.seen = [(-0.378, 42), (-0.6, 12), (-0.6, 12), (0.0, 12)]
        walker.run = lambda seen, arrive: order.append(('walk', seen))
        kit = FakeKit({approach.PROMPT_BOX: [approach.PROMPT], X.QUICK_SOLVE_BOX: [X.QUICK_SOLVE, ''], X.SOLVED_BOX: ['']})
        press = kit.dev.key
        kit.dev.key = lambda name, hold=None: order.append((name, hold)) or press(name, hold)
        explore = X.Exploration(kit)
        explore.walker = lambda: walker
        self.assertTrue(explore.begin())
        self.assertEqual(order[:2], [('w', 6.5), ('walk', (0.0, 12))])
        self.assertEqual(walker.turns[0], -0.6)

    def test_an_unknown_spawn_follows_the_marker(self):
        kit, walker, ok = self.begin(0.3, 0.45)
        self.assertTrue(ok)
        self.assert_followed_at_once(kit, walker, 0.3)


class TestOperate(unittest.TestCase):
    def test_interacts_then_quick_solves(self):
        kit = FakeKit(
            {approach.PROMPT_BOX: ['', approach.PROMPT], X.QUICK_SOLVE_BOX: ['', X.QUICK_SOLVE, X.QUICK_SOLVE, ''], X.SOLVED_BOX: ['']}
        )
        self.assertTrue(X.Exploration(kit).operate(FakeWalker()))
        # 提示没出来时往前挪一步，交互键打开机关，F 快速破解
        self.assertEqual(kit.dev.keys, ['w', 'g', 'f'])

    def test_gives_up_when_the_prompt_never_shows(self):
        kit = FakeKit({approach.PROMPT_BOX: ['']})
        self.assertFalse(X.Exploration(kit).operate(FakeWalker()))
        self.assertEqual(kit.dev.keys, ['w'] * approach.NUDGES)

    def test_the_markers_own_label_is_not_the_prompt(self):
        kit = FakeKit({approach.PROMPT_BOX: ['操作装置']})
        self.assertFalse(X.Exploration(kit).operate(FakeWalker()))
        self.assertEqual(kit.dev.keys, ['w'] * approach.NUDGES)

    def test_a_covered_marker_label_does_not_end_the_approach(self):
        kit = FakeKit(
            {
                approach.PROMPT_BOX: [approach.PROMPT, '', approach.PROMPT],
                X.QUICK_SOLVE_BOX: [''] * 5 + [X.QUICK_SOLVE, X.QUICK_SOLVE, ''],
                X.SOLVED_BOX: [''],
            }
        )
        self.assertTrue(X.Exploration(kit).operate(FakeWalker([(0.0, 9), (0.0, 5), (0.0, 2)])))
        self.assertIn('w', kit.dev.keys)
        self.assertEqual(kit.dev.keys[-1], 'f')

    def test_jumps_when_a_step_did_not_get_closer(self):
        kit = FakeKit({approach.PROMPT_BOX: ['', '', approach.PROMPT], X.QUICK_SOLVE_BOX: ['', X.QUICK_SOLVE, ''], X.SOLVED_BOX: ['']})
        self.assertTrue(X.Exploration(kit).operate(FakeWalker([(0.0, 12)])))
        self.assertEqual(kit.dev.keys[:3], ['w', 'space', 'g'])
        self.assertEqual(kit.dev.held, [('down', 'w'), ('up', 'w')])

    def test_steps_aside_when_jumping_did_not_help(self):
        kit = FakeKit({approach.PROMPT_BOX: ['']})
        X.Exploration(kit).operate(FakeWalker([(0.0, 5)]))
        self.assertEqual(kit.dev.keys[:6], ['w', 'space', 'd', 'w', 'a', 'w'])

    def test_steps_get_shorter_near_the_device(self):
        kit = FakeKit({approach.PROMPT_BOX: ['']})
        held = []
        kit.dev.key = lambda name, hold=None: held.append(round(hold, 2))
        X.Exploration(kit).operate(FakeWalker([(0.0, 12), (0.0, 4), (0.0, 2)]))
        self.assertEqual(held[:3], [0.8, 0.6, 0.2])

    def test_turns_to_a_device_beside_the_character_before_stepping(self):
        kit = FakeKit({approach.PROMPT_BOX: ['', approach.PROMPT], X.QUICK_SOLVE_BOX: ['', X.QUICK_SOLVE, ''], X.SOLVED_BOX: ['']})
        walker = FakeWalker([(0.4, 2), (0.2, 2), (0.01, 1)])
        self.assertTrue(X.Exploration(kit).operate(walker))
        self.assertEqual(walker.turns, [0.4, 0.2])
        self.assertEqual(kit.dev.keys[:2], ['w', 'g'])


if __name__ == '__main__':
    unittest.main()
