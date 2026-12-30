# 按阶段跑局：数局数、轮次弹窗怎么处理、按关卡类型选打法、卡住时重新导航、一直出错时停下
import unittest
from types import SimpleNamespace as NS

from src.nav import Letter, NoLetters
from src.run import loop as L
from src.run import observe as O


class FakeTask:
    """同时代替任务和开局、弹窗那些按钮（MissionControl）。"""

    only = None

    def __init__(self):
        self.now = 0.0
        self.calls = []
        self.logs = []
        self.is_lost = False
        self.slugs = []

    def sleep(self, seconds):
        self.now += seconds

    def log(self, msg):
        self.logs.append(msg)

    def checkpoint(self, slug, text):
        self.slugs.append(slug)
        self.log(text)

    def lost(self):
        return self.is_lost

    def send_key(self, key):
        self.calls.append(('key', key))

    def close_menu(self):
        self.calls.append(('key', 'esc'))

    def start(self):
        self.calls.append('start')

    def retreat(self):
        self.calls.append('retreat')

    def letter(self, between_rounds=False):
        self.calls.append(('letter', between_rounds))

    def letter_reward(self):
        self.calls.append('letter_reward')

    def drop_rate(self, between_rounds=False, round_now=0):
        self.calls.append(('manual', between_rounds, round_now))


class FakeNav:
    def __init__(self, mode, in_run=True, popups=0):
        self.mode = mode
        self.in_run = in_run
        self.popups = popups
        self.calls = []

    def go(self, target):
        if len(self.calls) > 500:
            raise AssertionError('一直在重新进关卡')
        self.calls.append(('go', target))

    def where(self):
        return type('State', (), {'screen': 'start', 'info': {'mode': self.mode}, 'in_run': self.in_run})()

    def set_element(self, name):
        self.calls.append(('element', name))

    def set_auto_rounds(self, n):
        self.calls.append(('auto', n))

    def dismiss_popup(self):
        shown, self.popups = self.popups > 0, max(0, self.popups - 1)
        self.calls.append(('dismiss', shown))
        return shown


def behaviour(kind_name, begins=None, ticks=None, each=False):
    class Fake:
        names = (kind_name,)
        result_each_round = each
        log = []
        results = list(begins or [])
        tick_results = list(ticks or [])

        def __init__(self, kit):
            pass

        def begin(self):
            Fake.log.append('begin')
            return Fake.results.pop(0) if Fake.results else True

        def tick(self):
            Fake.log.append('tick')
            return Fake.tick_results.pop(0) if Fake.tick_results else True

        def next_round(self):
            Fake.log.append('round')

    return Fake


def run(
    script,
    job,
    mode='扼守/无尽',
    begins=None,
    hold=1,
    nav=None,
    behaviours=None,
    frames=None,
    lost=False,
    task=None,
    **extra,
):
    """script 里每个阶段连着看到 hold 拍，frames 给出时按原样一拍一拍看；用完后停在最后一个。"""
    task, nav = task or FakeTask(), nav or FakeNav(mode)
    task.is_lost = lost
    extra.setdefault('checkpoint', task.checkpoint)
    frames = list(frames or [s for s in script for _ in range(hold * O.Observer.SETTLE)])
    look = lambda t: frames.pop(0) if len(frames) > 1 else frames[0]
    defence, expulsion = behaviour('扼守', begins), behaviour('驱离', begins)
    loop = L.RunLoop(
        nav,
        job,
        observer=O.Observer(task, look),
        clock=lambda: task.now,
        behaviours=behaviours or (defence, expulsion),
        mission=task,
        skills=task,
        keys={},
        **extra,
    )
    loop.run()
    return task, nav, loop, defence, expulsion


class ChosenLetter(FakeTask):
    """只能用指定的密函。held 是每次开局时读到的 (第几种, 张数)，swapped 是游戏换成了别的密函的那几次。"""

    only = staticmethod(bool)
    letters = ('甲', '乙')

    def __init__(self, *held, swapped=(), usable=False, dialog=True):
        super().__init__()
        self.held, self.swapped, self.usable, self.dialog = list(held), list(swapped), usable, dialog

    def allowed_letter(self):
        return self.held.pop(0) if len(self.held) > 1 else self.held[0]

    def refuse_letter(self):
        return self.swapped.pop(0) if self.swapped else False

    def keep_letter(self):
        self.calls.append(('keep', self.usable))
        return self.usable

    def retreat_button(self):
        return self.dialog

    def confirm_letter(self, n, between_rounds=False):
        self.calls.append(('confirm', n, between_rounds))


class TestChosenLetter(unittest.TestCase):
    PLAYED = [O.IN_RUN, O.ROUND_DIALOG, O.LETTER]

    def play(self, task, script, rounds=5):
        return run(script, L.Job('target', rounds=rounds, runs=1), task=task)

    def test_a_run_is_no_longer_than_the_letters_last(self):
        task, nav, loop, _, _ = self.play(
            ChosenLetter((1, 2)), [O.START, O.LETTER, O.START, O.LETTER, *self.PLAYED, O.IN_RUN, O.ROUND_DIALOG, O.RESULT]
        )
        self.assertEqual([c for c in nav.calls if c[0] == 'auto'], [('auto', 4), ('auto', 1)])
        self.assertEqual([c for c in task.calls if c[0] == 'confirm'][0], ('confirm', 1, False))
        self.assertEqual(loop.runs, [('打完', 2)])

    def test_enough_letters_start_the_run_at_once(self):
        task, nav, _, _, _ = self.play(ChosenLetter((0, 5)), [O.START, O.LETTER, O.IN_RUN, O.ROUND_DIALOG, O.RESULT])
        self.assertEqual([c for c in nav.calls if c[0] == 'auto'], [('auto', 4)])
        self.assertIn(('confirm', 0, False), task.calls)

    def test_no_chosen_letter_leaves_without_using_one(self):
        task = ChosenLetter((None, 0))
        nav = FakeNav('扼守')
        with self.assertRaisesRegex(L.LetterNotHeld, '「角色」密函中没有指定的密函（已检查：甲、乙）'):
            run([O.START, O.LETTER], L.Job(Letter('扼守/无尽', column='角色'), rounds=5, runs=1), task=task, nav=nav)
        self.assertFalse([c for c in task.calls if c[0] == 'confirm'])
        self.assertEqual(nav.calls[-1], ('go', L.World()))

    def test_a_letter_the_game_swapped_in_ends_the_run(self):
        task, _, loop, _, _ = self.play(
            ChosenLetter((0, 5), swapped=[True]), [O.START, O.LETTER, *self.PLAYED, O.IN_RUN, O.ROUND_DIALOG, O.RESULT]
        )
        self.assertIn('run1-no-letter', task.slugs)
        self.assertIn('retreat', task.calls)
        self.assertEqual(loop.runs, [('打完', 2)])

    def test_once_refused_every_later_window_uses_no_letter(self):
        # 弹窗在撤离以前自己关掉了，下一个密函窗口里也只选「不使用」，不逐个点开
        task = ChosenLetter((0, 5), swapped=[True], dialog=False)
        opened = []
        task.allowed_letter = lambda real=task.allowed_letter: (opened.append(1), real())[1]
        _, _, loop, _, _ = self.play(task, [O.START, O.LETTER, *self.PLAYED, *self.PLAYED, O.IN_RUN, O.ROUND_DIALOG, O.RESULT])
        self.assertEqual([c for c in task.calls if c[0] == 'confirm'], [('confirm', 0, False), ('confirm', -1, True)])
        self.assertNotIn('retreat', task.calls)
        self.assertEqual((len(opened), task.slugs.count('run1-no-letter')), (1, 1))

    def test_a_window_the_game_leaves_open_is_answered_without_looking_for_another(self):
        for usable in (True, False):
            task = ChosenLetter((0, 5), (None, 0), usable=usable)
            run(
                None,
                L.Job('target', rounds=5, runs=1),
                task=task,
                frames=[s for s in (O.START, O.LETTER, O.IN_RUN, O.ROUND_DIALOG) for _ in range(O.Observer.SETTLE)]
                + [O.LETTER] * 300
                + [s for s in (O.IN_RUN, O.ROUND_DIALOG, O.RESULT) for _ in range(O.Observer.SETTLE)],
            )
            self.assertIn(('keep', usable), task.calls)
            self.assertEqual('run1-no-letter' in task.slugs, not usable)
            self.assertEqual(len(task.held), 1)


class TestGivenSinks(unittest.TestCase):
    def test_checkpoints_and_progress_go_to_the_given_places(self):
        sunk, told = [], []
        _, _, loop, _, _ = run(
            [O.START, O.IN_RUN, O.ROUND_DIALOG, O.RESULT],
            L.Job('target', rounds=1, runs=1),
            checkpoint=lambda slug, text: sunk.append(slug),
            progress=lambda *now: told.append(now),
            before=2,
        )
        loop.kit.checkpoint('note', '说明')
        self.assertEqual(sunk, ['run1-start', 'run1-round1', 'run1-leave', 'run1-done', 'run2-note'])
        # 前面已经打完 2 局
        self.assertEqual(told, [(2, 0, 1), (2, 1, 1), (3, 0, 1)])

    def test_a_stop_from_the_caller_is_raised_without_retrying(self):
        class Stopped(Exception):
            pass

        class Stops(behaviour('扼守')):
            def begin(self):
                Stops.log.append('begin')
                raise Stopped()

        task, nav = FakeTask(), FakeNav('扼守')
        frames = [O.IN_RUN] * 4 + [O.RESULT]
        loop = L.RunLoop(
            nav,
            L.Job('target', rounds=1, runs=1),
            observer=O.Observer(task, lambda t: frames.pop(0) if len(frames) > 1 else frames[0]),
            clock=lambda: task.now,
            behaviours=(Stops,),
            mission=task,
            skills=task,
            keys={},
            stops=(Stopped,),
        )
        with self.assertRaises(Stopped):
            loop.run()
        self.assertEqual(Stops.log, ['begin'])

    def test_a_single_frame_of_the_result_screen_mid_run_is_ignored(self):
        frames = [O.IN_RUN] * 4 + [O.RESULT] + [O.IN_RUN] * 4 + [O.ROUND_DIALOG] * 2 + [O.RESULT] * 2
        task, _, loop, _, _ = run(None, L.Job('target', rounds=1, runs=1), mode='扼守', frames=frames)
        self.assertEqual(loop.runs_done, 1)
        self.assertEqual(task.calls.count('retreat'), 1)

    def test_the_manual_popup_layout_depends_on_whether_the_run_has_started(self):
        task, _, _, _, _ = run(
            [O.START, O.MANUAL, O.IN_RUN, O.ROUND_DIALOG, O.MANUAL, O.IN_RUN, O.ROUND_DIALOG, O.RESULT], L.Job('target', rounds=2, runs=1)
        )
        # 第三个数是已经打完几轮，按它挑哪几轮用手册
        self.assertEqual([c for c in task.calls if c[0] == 'manual'], [('manual', False, 0), ('manual', True, 1)])

    def test_the_letter_popup_layout_depends_on_whether_the_run_has_started(self):
        # 自动轮次开着时，轮次之间的密函窗口先留给游戏，停太久才自己确认
        between = [O.LETTER] * (O.Observer.SETTLE + 10)
        for rounds, stays, answered in ((1, 1, True), (2, 1, False), (2, 20, True)):
            with self.subTest(rounds=rounds, stays=stays):
                frames = [s for s in (O.START, O.LETTER, O.IN_RUN, O.ROUND_DIALOG) for _ in range(O.Observer.SETTLE)]
                frames += between * stays + [O.RESULT] * O.Observer.SETTLE
                task, _, _, _, _ = run(None, L.Job('target', rounds=rounds, runs=1), frames=frames)
                letters = [c for c in task.calls if c[0] == 'letter']
                self.assertEqual(letters[0], ('letter', False))
                self.assertEqual(('letter', True) in letters, answered)

    def test_the_letter_reward_is_answered(self):
        task, _, _, _, _ = run([O.IN_RUN, O.LETTER_REWARD, O.ROUND_DIALOG, O.RESULT], L.Job('target', runs=1))
        self.assertIn('letter_reward', task.calls)

    def test_a_navigation_error_on_the_way_in_is_retried_from_the_open_world(self):
        nav = FakeNav('扼守')
        failures = [L.NavError('一直重复')]
        real_go = nav.go

        def go(target):
            real_go(target)
            if target == 'target' and failures:
                raise failures.pop()

        nav.go = go
        _, _, loop, _, _ = run([O.IN_RUN, O.ROUND_DIALOG, O.RESULT], L.Job('target', rounds=1, runs=1), nav=nav)
        self.assertEqual(loop.runs_done, 1)
        self.assertEqual([c[1] for c in nav.calls if c[0] == 'go'][:3], ['target', L.World(), 'target'])

    def test_a_way_in_that_never_works_is_tried_three_times(self):
        nav = FakeNav('扼守')
        real_go = nav.go

        def go(target):
            real_go(target)
            if target == 'target':
                raise L.NavError('一直重复')

        nav.go = go
        with self.assertRaisesRegex(L.NavError, '一直重复'):
            run([O.START], L.Job('target', runs=1), nav=nav)
        self.assertEqual(nav.calls.count(('go', 'target')), 3)

    def test_a_mission_it_cannot_play_is_never_started(self):
        task, nav = FakeTask(), FakeNav('勘察/无尽')
        with self.assertRaises(L.UnsupportedMission) as caught:
            run([O.START, O.IN_RUN, O.ROUND_DIALOG, O.RESULT], L.Job('target', runs=1), task=task, nav=nav)
        self.assertEqual((caught.exception.mode, task.calls, nav.calls), ('勘察/无尽', [], [('go', 'target')]))

    def test_the_chosen_element_is_set_on_the_way_in(self):
        _, nav, _, _, _ = run([O.IN_RUN, O.ROUND_DIALOG, O.RESULT], L.Job('target', runs=1, element='雷'))
        self.assertEqual(nav.calls[:3], [('go', 'target'), ('element', '雷'), ('auto', 0)])

    def test_a_finished_run_counts_when_the_result_screen_is_missed(self):
        _, _, loop, _, _ = run([O.IN_RUN, O.ROUND_DIALOG, O.START, O.START], L.Job('target', rounds=1, runs=1))
        self.assertEqual(loop.runs_done, 1)

    def test_running_out_of_letters_is_not_retried(self):
        nav = FakeNav('扼守')

        def go(target):
            nav.calls.append(('go', target))
            raise NoLetters('角色')

        nav.go = go
        with self.assertRaises(NoLetters):
            run([O.START], L.Job('target', runs=1), nav=nav)
        self.assertEqual(nav.calls, [('go', 'target')])

    def test_a_different_mission_on_re_entry_gets_its_own_behaviour(self):
        parent = behaviour('驱离')

        class Child(parent):
            names = ('探险',)

        task, nav = FakeTask(), FakeNav('探险')
        loop = L.RunLoop(
            nav,
            L.Job('target', runs=1),
            observer=O.Observer(task, lambda t: O.START),
            behaviours=(Child, parent),
            mission=task,
            skills=task,
            keys={},
        )
        loop.enter()
        nav.mode = '驱离'
        loop.enter()
        self.assertIs(type(loop.behaviour), parent)

    def test_the_open_world_hud_is_not_taken_for_a_new_run(self):
        nav = FakeNav('驱离', in_run=False)
        real_go = nav.go

        def go(target):
            real_go(target)
            # 第一次进关卡后看到的是大世界，第二次才真的进了局内
            nav.in_run = len([c for c in nav.calls if c == ('go', 'target')]) >= 2

        nav.go = go
        expulsion = behaviour('驱离')
        _, _, loop, _, _ = run([O.IN_RUN, O.START, O.IN_RUN, O.RESULT], L.Job('target', runs=1), nav=nav, behaviours=(expulsion,))
        self.assertEqual(expulsion.log, ['begin'])
        self.assertEqual(loop.runs_done, 1)

    def test_an_unrecognised_screen_for_too_long_navigates_back(self):
        task, nav, loop, _, _ = run([O.OTHER, O.IN_RUN, O.RESULT], L.Job('target', runs=1), hold=120)
        self.assertEqual([c for c in nav.calls if c == ('go', 'target')], [('go', 'target')] * 2)

    def test_a_screen_never_recognised_stops_the_job(self):
        task, nav = FakeTask(), FakeNav('扼守/无尽')
        with self.assertRaisesRegex(L.GaveUpTooOften, '仍无法识别游戏画面'):
            run([O.OTHER], L.Job('target', runs=1), task=task, nav=nav)
        self.assertEqual(nav.calls.count(('go', 'target')), 1 + L.MAX_RESTARTS)

    def test_a_run_that_is_never_entered_stops_the_job(self):
        task, nav = FakeTask(), FakeNav('扼守/无尽', in_run=False)
        with self.assertRaisesRegex(L.GaveUpTooOften, '仍无法识别游戏画面'):
            run([O.IN_RUN], L.Job('target', runs=1), task=task, nav=nav)
        self.assertEqual(nav.calls.count(('go', 'target')), 1 + L.MAX_RESTARTS)

    def test_a_menu_that_never_closes_stops_the_job(self):
        task, nav = FakeTask(), FakeNav('扼守/无尽')
        with self.assertRaises(L.GaveUpTooOften):
            run(None, L.Job('target', runs=1), task=task, nav=nav, frames=[O.IN_RUN] * 2 + [O.ESC_MENU] * 2000 + [O.RESULT] * 2)
        self.assertEqual(nav.calls.count(('go', 'target')), 1 + L.MAX_RESTARTS)
        self.assertIn('连续 20 秒局内菜单未能关闭，重新前往关卡', task.logs)

    def test_a_screen_that_keeps_changing_stops_the_job(self):
        task, nav = FakeTask(), FakeNav('扼守/无尽')
        with self.assertRaises(L.GaveUpTooOften):
            run(None, L.Job('target', runs=1), task=task, nav=nav, frames=[O.OTHER, O.RESULT] * 1000 + [O.IN_RUN] * 2 + [O.RESULT] * 2)
        self.assertEqual(nav.calls.count(('go', 'target')), 1 + L.MAX_RESTARTS)

    def test_a_long_fight_is_not_a_stall(self):
        # 一拍里打了很久，接着有几帧看不清
        class Fights(behaviour('扼守')):
            def __init__(self, kit):
                self.dev = kit.dev

            def tick(self):
                self.dev.sleep(L.STALL_SECONDS * 3)
                return True

        frames = [O.IN_RUN] * 3 + [O.OTHER, O.RESULT, O.OTHER] + ([O.IN_RUN] * 2 + [O.RESULT] * 2) * 2
        _, nav, loop, _, _ = run(None, L.Job('target', runs=1), behaviours=(Fights,), frames=frames)
        self.assertEqual(nav.calls.count(('go', 'target')), 1)
        self.assertEqual(loop.runs, [('打完', 0)])

    def test_stalls_far_apart_do_not_add_up(self):
        # 每打完一轮、每打完一局都重新数
        many, stalled, target = L.MAX_RESTARTS + 2, [O.OTHER] * 120, ('go', 'target')
        _, nav, _, _, _ = run([*[*stalled, O.IN_RUN, O.ROUND_DIALOG] * many, O.RESULT], L.Job('target', rounds=50, runs=1))
        self.assertEqual(nav.calls.count(target), 1 + many)
        _, nav, _, _, _ = run([*stalled, O.IN_RUN, O.RESULT] * many, L.Job('target', runs=many))
        self.assertEqual(nav.calls.count(target), 1 + many)

    def test_a_lost_run_stops_the_job(self):
        with self.assertRaisesRegex(L.RunLost, '第 1 局挑战失败，已完成 1 轮'):
            run([O.IN_RUN, O.ROUND_DIALOG, O.RESULT], L.Job('target', rounds=1, runs=1), lost=True)

    def test_the_unrecognised_screen_is_kept_before_navigating_back(self):
        task = FakeTask()
        run([O.OTHER, O.IN_RUN, O.RESULT], L.Job('target', runs=1), hold=120, task=task)
        self.assertIn('run1-stalled', task.slugs)

    def test_a_notice_over_the_run_is_closed_without_leaving_the_run(self):
        frames = [O.IN_RUN] * 4 + [O.OTHER] * 50 + [O.IN_RUN] * 4 + [O.RESULT] * 4
        _, nav, loop, _, _ = run(None, L.Job('target', runs=1), nav=FakeNav('扼守/无尽', popups=1), frames=frames)
        self.assertIn(('dismiss', True), nav.calls)
        self.assertEqual(nav.calls.count(('go', 'target')), 1)
        self.assertEqual(loop.runs_done, 1)

    def test_a_screen_that_only_flashes_by_is_not_closed(self):
        _, nav, _, _, _ = run(None, L.Job('target', runs=1), frames=[O.IN_RUN] * 4 + [O.OTHER] * 15 + [O.RESULT] * 4)
        self.assertEqual([c for c in nav.calls if c[0] == 'dismiss'], [])

    def test_a_menu_left_open_after_the_last_round_does_not_lose_the_run(self):
        frames = [s for s in (O.START, O.IN_RUN, O.ROUND_DIALOG) for _ in range(O.Observer.SETTLE)] + [O.ESC_MENU] * 400
        task, nav, loop, _, _ = run(None, L.Job('target', runs=1), frames=frames)
        self.assertEqual((loop.runs, nav.calls.count(('go', 'target'))), ([('打完', 1)], 1))

    def test_a_popup_that_never_closes_stops_the_job_even_though_the_level_is_reached_each_time(self):
        task = StuckManualTask([True] * 100)
        with self.assertRaisesRegex(L.JobStopped, '连续出错'):
            run([O.START, O.MANUAL] * 20 + [O.IN_RUN, O.RESULT], L.Job('target', runs=1), task=task)
        self.assertEqual(len(task.tries), L.MAX_FAILURES)

    def test_each_error_is_recorded_with_the_frame(self):
        task = StuckManualTask([True] * 100)
        with self.assertRaises(L.JobStopped):
            run([O.START, O.MANUAL] * 20, L.Job('target', runs=1), task=task)
        self.assertEqual(task.slugs, ['run1-manual-error'] * L.MAX_FAILURES)

    def test_the_user_reads_names_and_reasons_but_no_internals(self):
        class Broken(FakeTask):
            def __init__(self, error):
                super().__init__()
                self.error = error

            def drop_rate(self, **_):
                raise self.error

        for error, why in ((L.MissionStuck('委托手册弹窗未关闭'), '委托手册弹窗未关闭'), (KeyError('mode'), '程序内部错误')):
            task = Broken(error)
            with self.subTest(why), self.assertRaisesRegex(L.JobStopped, f'最后一次出错：{why}$'):
                run([O.START, O.MANUAL] * 20, L.Job('target', runs=1), task=task)
            self.assertTrue(any(line.startswith('「选择委托手册」阶段出错：') for line in task.logs))

    def test_a_run_that_breaks_after_every_first_round_stops_the_job(self):
        class NoRetreat(FakeTask):
            def retreat(self):
                raise L.NavError('撤离不了')

        with self.assertRaisesRegex(L.JobStopped, '连续出错'):
            run([O.START, O.IN_RUN, O.ROUND_DIALOG] * 20 + [O.IN_RUN, O.RESULT], L.Job('target', runs=1), task=NoRetreat())

    def test_errors_far_apart_in_a_long_run_do_not_add_up(self):
        class Trips(FakeTask):
            def letter(self, between_rounds=False):
                raise L.NavError('一时没点到')

        rounds = [O.IN_RUN, O.ROUND_DIALOG] * 3
        script = [O.START] + (rounds + [O.LETTER]) * (L.MAX_FAILURES + 2) + rounds + [O.IN_RUN, O.RESULT]
        _, _, loop, _, _ = run(script, L.Job('target', runs=1), task=Trips())
        self.assertEqual(loop.runs_done, 1)

    def test_a_run_left_after_an_error_is_noted_as_given_up(self):
        class TripsOnce(FakeTask):
            tripped = False

            def letter(self, between_rounds=False):
                if not self.tripped:
                    self.tripped = True
                    raise L.NavError('一时没点到')

        script = [O.START, O.IN_RUN, O.ROUND_DIALOG, O.LETTER, O.START, O.IN_RUN, O.ROUND_DIALOG, O.RESULT]
        _, _, loop, _, _ = run(script, L.Job('target', runs=1), task=TripsOnce())
        self.assertEqual(loop.runs, [('放弃', 1), ('打完', 1)])

    def test_getting_into_the_run_starts_the_error_count_again(self):
        one_run = [O.START, O.MANUAL] * (L.MAX_FAILURES - 1) + [O.START, O.MANUAL, O.IN_RUN, O.ROUND_DIALOG, O.RESULT]
        fails = ([True] * (L.MAX_FAILURES - 1) + [False]) * 2
        _, _, loop, _, _ = run(one_run * 2, L.Job('target', runs=2), task=StuckManualTask(fails))
        self.assertEqual(loop.runs_done, 2)


class TestGivingUp(unittest.TestCase):
    ONE_ROUND = [O.IN_RUN, O.ROUND_DIALOG, O.IN_RUN]

    def test_a_level_that_always_fails_at_the_start_is_entered_three_times(self):
        fails, nav = behaviour('扼守', begins=[False] * 50), FakeNav('扼守')
        with self.assertRaisesRegex(L.GaveUpTooOften, '连续 3 局无法继续'):
            run([O.IN_RUN], L.Job('target', runs=1), nav=nav, behaviours=(fails,))
        self.assertEqual((fails.log, nav.calls.count(('go', 'target'))), (['begin'] * 3, 3))

    def test_a_level_with_a_new_map_every_time_gets_more_tries(self):
        fails = behaviour('探险', begins=[False] * 50)
        fails.max_give_ups = 8
        with self.assertRaisesRegex(L.GaveUpTooOften, '连续 8 局无法继续'):
            run([O.IN_RUN], L.Job('target', runs=1), mode='探险', behaviours=(fails,))
        self.assertEqual(fails.log, ['begin'] * 8)

    def test_a_level_that_is_never_finished_is_entered_five_times(self):
        # 每局打完一轮才卡住，奖励拿到了，但是一直没有结算
        fails, nav = behaviour('扼守', ticks=[False] * 50), FakeNav('扼守')
        with self.assertRaisesRegex(L.GaveUpTooOften, '未能完成一局'):
            run(self.ONE_ROUND * 20, L.Job('target', rounds=3, runs=1), nav=nav, behaviours=(fails,))
        self.assertEqual((fails.log.count('begin'), nav.calls.count(('go', 'target'))), (5, 5))

    def test_a_finished_run_starts_the_count_again(self):
        script = [O.IN_RUN, O.IN_RUN, O.IN_RUN, O.ROUND_DIALOG, O.RESULT, O.START] * 3
        task, _, loop, _, _ = run(script, L.Job('target', runs=3), begins=[False, False, True] * 3)
        self.assertEqual(loop.runs, [('放弃', 0), ('放弃', 0), ('打完', 1)] * 3)
        self.assertEqual(task.slugs.count('run1-gave-up'), 2)

    def test_the_level_is_entered_again_only_after_the_old_one_is_left(self):
        class Loading(FakeNav):
            entered = []

            def go(self, target):
                super().go(target)
                self.entered.append(task.now)

            def where(self):
                since = task.now - self.entered[0]
                screen, in_run = ('dungeon', True) if since < 5 else ('unknown', False) if since < 20 else ('world', False)
                self.in_run = in_run or len(self.entered) > 1
                return NS(screen=screen, info={'mode': self.mode}, in_run=self.in_run)

        task = FakeTask()
        nav = Loading('扼守')
        run([O.IN_RUN, O.IN_RUN, O.ROUND_DIALOG, O.RESULT], L.Job('target', runs=1), task=task, nav=nav, begins=[False, True])
        self.assertGreaterEqual(nav.entered[1], 20)
        self.assertLess(nav.entered[1], 25)


class StuckManualTask(FakeTask):
    """fails 里按顺序给出每次点手册弹窗是不是一直关不掉。"""

    def __init__(self, fails):
        super().__init__()
        self.fails = list(fails)
        self.tries = []

    def drop_rate(self, between_rounds=False, round_now=0):
        self.tries.append(1)
        if self.fails and self.fails.pop(0):
            raise Exception()


if __name__ == '__main__':
    unittest.main()
