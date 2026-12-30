# 设置换成关卡，以及打完、跳过、失败时各说什么
import unittest
from types import SimpleNamespace as NS

from src.nav import Letter, Mission, NavError, Nightbook, NoLetters, NoSuchEntry, NotOffered
from src.nav import text_zh as T
from src.run import job as J
from src.run.loop import GaveUpTooOften, Job, RunLost, UnsupportedMission

LETTER = Letter(T.ENDLESS)


def play(target, error=None, runs=()):
    def run():
        if error:
            raise error

    return J.play(NS(job=Job(target), run=run, runs=list(runs)))


class PlayTest(unittest.TestCase):
    def test_the_note_adds_up_the_runs(self):
        played = play(LETTER, runs=[('放弃', 0), ('打完', 20)])
        self.assertEqual((played.skipped, played.note), (False, '已完成 1 局（20 轮），已放弃 1 局'))

    def test_no_commission_is_skipped_with_what_was_offered(self):
        played = play(LETTER, NotOffered(None, T.ENDLESS, {'角色': ['驱逐'], '武器': None, '魔之楔': None}))
        self.assertEqual((played.skipped, played.letters_left), (True, True))
        self.assertEqual(played.note, '没有找到扼守或探险委托。当前提供：角色（驱逐）。未持有武器、魔之楔密函')
        played = play(LETTER, NotOffered('武器', J.MODE, ['驱逐', '探险/无尽']))
        self.assertEqual(played.note, '「武器」密函中没有找到「扼守」委托。当前提供：驱逐、探险/无尽')

    def test_running_out_of_letters(self):
        # 一栏里什么都没认出来，不等于密函用完了
        self.assertTrue(play(LETTER, NotOffered('角色', T.ENDLESS, [])).letters_left)
        for error, note in ((NoLetters(None), '所有密函均已用完'), (NoLetters('角色'), '「角色」密函已用完')):
            with self.subTest(note):
                played = play(LETTER, error)
                self.assertEqual((played.skipped, played.letters_left, played.note), (True, False, note))

    def test_running_out_after_a_run_left_halfway_still_counts_it(self):
        played = play(LETTER, NoLetters('角色'), runs=[('放弃', 3)])
        self.assertEqual((played.skipped, played.spent, played.rounds), (False, 1, 3))

    def test_a_lost_run_can_be_told_apart(self):
        with self.assertRaises(J.Lost):
            play(Nightbook(65, 0), RunLost('第 1 局失败'))

    def test_other_stops_fail_with_a_reason_naming_the_target(self):
        cases = (
            (NoSuchEntry(60, 4, ['甲', '乙']), Nightbook(60, 4), '夜航手册 Lv.60 只有 2 个关卡（甲、乙），没有第 5 个。请修改「关卡序号」'),
            (UnsupportedMission('勘察/无尽'), Nightbook(30, 0), '夜航手册 Lv.30 第 1 个关卡是「勘察/无尽」，暂不支持'),
            (GaveUpTooOften('连续放弃 3 局'), Mission(J.MODE, lv=60), '「扼守/无尽」委托 Lv.60：连续放弃 3 局'),
            (RunLost('第 2 局失败'), Nightbook(65, 0), '第 2 局失败'),
            (NavError('没找到委托'), Nightbook(30, 0), '^没找到委托$'),
        )
        for error, target, why in cases:
            with self.subTest(why=why), self.assertRaisesRegex(J.Failed, why):
                play(target, error)

    def test_a_stage_lost_after_some_runs_does_not_start_another_from_zero(self):
        for error, why in ((UnsupportedMission(None), '无法识别委托类型'), (NoSuchEntry(60, 0, []), '没有找到该关卡')):
            with self.subTest(why), self.assertRaisesRegex(J.Failed, f'已完成 1 局（4 轮）。下一局未能开始，{why}') as caught:
                play(Nightbook(60, 0), error, runs=[('打完', 4)])
            self.assertNotIsInstance(caught.exception, J.Unplayable)


class JobFromSettingsTest(unittest.TestCase):
    def test_each_source(self):
        self.assertEqual(J.job_from({'来源': '夜航手册', '等级': 'Lv.30', '第几个': 2}).target, Nightbook(30, 1))
        self.assertEqual(J.job_from({'来源': '委托 扼守', '等级': 'Lv.60'}).target, Mission(J.MODE, lv=60))
        self.assertEqual(J.job_from({'来源': '委托密函', '密函': '任意', '密函委托': '探险'}).target, Letter('探险/无尽', column=None))

    def test_the_element_is_only_for_commissions(self):
        self.assertEqual(J.job_from({'来源': '委托 探险', '敌人属性': '雷'}).element, '雷')
        self.assertIsNone(J.job_from({'来源': '委托 扼守', '敌人属性': '不改'}).element)
        self.assertIsNone(J.job_from({'来源': '夜航手册', '敌人属性': '雷'}).element)

    def test_rounds_and_runs(self):
        job = J.job_from({'每局轮次': 7, '刷几次': 4})
        self.assertEqual((job.rounds, job.runs), (7, 4))


if __name__ == '__main__':
    unittest.main()
