"""按「任务」跑完若干局：导航进关卡，按关卡类型选打法，每一拍认出阶段交给对应的处理。

阶段每一拍都重新从画面认，不靠记忆；记下来的只有画面上看不出的东西：打了几局、这一局看到
几个轮次弹窗、这一局是不是已经开始了。所以中途接手、手动点过、漏看了一次切换都不要紧。
"""

import time
import traceback
from dataclasses import dataclass, replace

from src.device.anticheat import AntiCheat
from src.device.base import DeviceError
from src.nav import LetterNotHeld, NavError, NoLetters, NoSuchEntry, NotOffered, World
from src.run.defence import Defence
from src.run.exploration import Exploration
from src.run.expulsion import Expulsion
from src.run.kit import Kit
from src.run.mission import MissionStuck
from src.run.observe import NAMES

BEHAVIOURS = (Defence, Exploration, Expulsion)
# 认不出的画面（加载、菜单、别的弹窗）停留这么久就交给导航重新进关卡
STALL_SECONDS = 20
# 开着游戏的自动轮次时，轮次弹窗倒计时约 10 秒后会自己继续；超过这么久还在，就按没开处理
HANDS_OFF_DIALOG_WAIT = 20
ESC_MENU_WAIT = 3
# 认不出的画面停这么久先看看是不是能就地关掉的提示，比如委托密函整点刷新
POPUP_WAIT = 2
MAX_FAILURES = 3
RETRY_SECONDS = 10
RUN_HUD_WAIT = 8
# 驱逐的怪偶尔卡在地图里，同一个关卡连着放弃这么多次就停下，不再重开
MAX_GIVE_UPS = 3
# 打完过轮次再放弃的局不算连续失败，但一局都结算不了时总得停：上次结算以来放弃这么多次就停
MAX_GIVE_UPS_WITHOUT_RESULT = 5
LEAVE_WAIT = 60
# 画面一直认不出来时，重新进关卡这么多次还没打完一轮就停
MAX_RESTARTS = 5


class JobStopped(Exception):
    """再打下去也没用，整个任务停下，不重试。"""


class GaveUpTooOften(JobStopped):
    pass


class RunLost(JobStopped):
    pass


class UnsupportedMission(Exception):
    def __init__(self, mode):
        super().__init__(mode)
        self.mode = mode


@dataclass(frozen=True)
class Job:
    target: object
    rounds: int = 1
    runs: int = 0
    element: str | None = None


class RunLoop:
    def __init__(
        self,
        nav,
        job,
        observer,
        mission,
        skills,
        keys,
        clock=time.time,
        behaviours=BEHAVIOURS,
        stops=(),
        settings=None,
        checkpoint=None,
        progress=None,
        before=0,
    ):
        """mission 管开局、弹窗和撤离的按钮（见 mission.py），skills 按技能槽放技能（见 skills.py），keys 是各种按键。
        stops 是表示有人叫停的异常，碰到时不重试、直接往外抛。
        settings 是这次跑用的设置；checkpoint(slug, text) 是记检查点的去处。
        progress(打完的局数, 这一局打完的轮次, 这一局要打的轮次) 在它们变化时调用。
        before 是在这之前已经打完的局数，记录里的「第几局」接着它数。
        """
        self.nav, self.job, self.observer, self.mission, self.skills = nav, job, observer, mission, skills
        self.dev = observer.dev
        self.record = checkpoint or (lambda slug, text: self.dev.log(text))
        self.progress = progress or (lambda runs, rounds, whole: None)
        self.behaviours = behaviours
        self.kit = Kit(
            self.dev,
            mission,
            skills,
            keys,
            settings or {},
            clock,
            self.dev.log,
            lambda slug, text: self.record(f'run{self.runs_done + 1}-{slug}', text),
        )
        self.stops = (JobStopped, AntiCheat) + tuple(stops)
        self.clock = clock
        self.behaviour = None
        self.mode = ''
        self.hands_off = False
        # 这一局里指定的密函用完了，后面几轮都不能再用密函
        self.letterless = False
        self.before, self.runs_done = before, 0
        self.give_ups = 0
        self.give_ups_since_result = 0
        self.restarts = 0
        self.live = False
        self.rounds_seen = 0
        self.fought = False
        self.left = False
        self.acted_on, self.acted_at = None, 0
        self.entered_at = 0
        # 上一次认出阶段并处理完的时间。处理一拍可能很久，所以从处理完算起
        self.settled_at = 0
        self.failures = 0
        self.broken = False
        # 每一局怎么结束的：(打完|失败|放弃, 打完几轮)
        self.runs = []

    def enter(self):
        if self.live:
            # 出错或卡住后重新进关卡，这一局等于中途放弃
            self.runs.append(('放弃', self.rounds_seen))
            self.live = False
        self.tell_progress()
        self.nav.go(self.job.target)
        self.mode = self.nav.where().info.get('mode') or ''
        kind = next((b for b in self.behaviours if any(n in self.mode for n in b.names)), None)
        if kind is None:
            raise UnsupportedMission(self.mode)
        if type(self.behaviour) is not kind:
            self.behaviour = kind(self.kit)
        if self.job.element:
            self.nav.set_element(self.job.element)
        self.hands_off = self.job.rounds > 1
        # 自动轮次 N 是打完第一轮后再自动继续 N 次，弹窗上 N/N 时还会继续一轮，所以一局一共 N+1 轮；0 是关掉
        self.nav.set_auto_rounds(self.job.rounds - 1 if self.hands_off else 0)
        self.live = False
        self.entered_at = self.clock()

    def restart(self):
        self.restarts += 1
        if self.restarts > MAX_RESTARTS:
            raise GaveUpTooOften('多次重新进入关卡后仍无法识别游戏画面，任务已停止')
        self.enter()

    def run(self):
        self.enter_with_retries()
        last = None
        while True:
            now = self.clock()
            state = self.observer.next(now)
            if state != last:
                self.dev.log(f"当前阶段：{NAMES[state]}")
                last = state
            try:
                if getattr(self, f'on_{state or "switching"}')(now):
                    break
            except (LetterNotHeld, *self.stops):
                raise
            except Exception as e:
                self.failures += 1
                self.broken = True
                self.dev.log(traceback.format_exc())
                why = f'{e}' if isinstance(e, (MissionStuck, NavError, DeviceError)) else '程序内部错误'
                self.record(f'run{self.runs_done + 1}-{state}-error', f"「{NAMES[state]}」阶段出错：{why}")
                if self.failures >= MAX_FAILURES:
                    raise JobStopped(f"连续出错 {self.failures} 次，任务已停止。最后一次出错：{why}") from e
                self.dev.log("重新导航到关卡")
                self.enter()
            if state is not None:
                self.settled_at = self.clock()
            self.dev.sleep(0.1)
        self.nav.go(World())

    def enter_with_retries(self):
        for attempt in range(MAX_FAILURES):
            try:
                return self.enter()
            except (NoSuchEntry, NoLetters, NotOffered):
                raise
            except NavError as e:
                if attempt == MAX_FAILURES - 1:
                    raise
                self.dev.log(f"导航出错，返回大世界后重试：{e}")
                self.nav.go(World())

    @property
    def number(self):
        """正在打的是第几局。"""
        return self.before + self.runs_done + 1

    def tell_progress(self):
        self.progress(self.before + self.runs_done, self.rounds_seen if self.live else 0, self.job.rounds)

    def done(self):
        return bool(self.job.runs) and self.runs_done >= self.job.runs

    def on_in_run(self, now):
        if not self.live:
            # in_run 只认得出 HUD，大世界里也有；开局前用导航确认真的在局内，HUD 刚进局时还没画出来，等几秒
            if not self.kit.until(lambda: self.nav.where().in_run, RUN_HUD_WAIT, self.pause):
                self.dev.log("看着像局内但不是，重新导航到关卡")
                self.restart()
                return
            self.live = True
            self.rounds_seen = 0
            self.left = self.letterless = False
            self.record(f'run{self.runs_done + 1}-start', f"第 {self.number} 局开始（{self.mode}）")
            if not self.behaviour.begin():
                self.gave_up()
        elif not self.behaviour.tick():
            self.gave_up()
        self.fought = self.live

    def gave_up(self):
        self.runs.append(('放弃', self.rounds_seen))
        self.record(f'run{self.runs_done + 1}-gave-up', f"第 {self.number} 局已放弃，已完成 {self.rounds_seen} 轮")
        self.live = False
        # 打完过轮次的局奖励已经到手，只有一轮都没打完就放弃的才算连续失败
        self.give_ups = 0 if self.rounds_seen else self.give_ups + 1
        allowed = getattr(self.behaviour, 'max_give_ups', MAX_GIVE_UPS)
        if self.give_ups >= allowed:
            raise GaveUpTooOften(f"连续 {self.give_ups} 局无法继续，任务已停止。请更换关卡后重试")
        self.give_ups_since_result += 1
        if self.give_ups_since_result >= max(allowed, MAX_GIVE_UPS_WITHOUT_RESULT):
            raise GaveUpTooOften('多次中途退出，未能完成一局，任务已停止。请更换关卡或检查队伍后重试')

        # 放弃后回到手册或大世界，不会回开始界面，等加载完就重新进关卡
        def left():
            state = self.nav.where()
            return state.screen != 'unknown' and not state.in_run

        self.kit.until(left, LEAVE_WAIT, self.pause)
        self.enter()

    def pause(self):
        # nav.where() 是整帧 OCR，连着读会占满一个核，游戏正在加载
        self.dev.sleep(0.5)

    def count_round(self):
        """打完一轮后第一次看到轮次弹窗、结算或加成选择时算一轮，到下一次局内之前不再算。"""
        if not self.fought:
            return
        self.fought = False
        # 出错后重进关卡打完的第一轮不算恢复，不然每打一轮出一次错会一直重来
        if self.broken:
            self.broken = False
        else:
            self.failures = 0
        self.restarts = 0
        self.rounds_seen += 1
        self.tell_progress()
        self.behaviour.next_round()
        self.record(f'run{self.runs_done + 1}-round{self.rounds_seen}', f"第 {self.number} 局第 {self.rounds_seen} 轮已完成")

    def game_goes_on(self, now):
        """开着自动轮次时，轮次之间的画面先留给游戏自己继续，停太久才自己处理。"""
        return self.hands_off and now - self.observer.since < HANDS_OFF_DIALOG_WAIT

    def on_round_dialog(self, now):
        self.count_round()
        if not self.due(now) or self.game_goes_on(now):
            return
        # 弹窗已经自己关掉时，后面的密函窗口还要改选「不使用」，不能在这里等按钮
        if self.letterless and not self.mission.retreat_button():
            return
        self.record(
            f'run{self.runs_done + 1}-leave', "未自动进入下一轮，正在撤离" if self.hands_off else f"已完成 {self.rounds_seen} 轮，正在撤离"
        )
        self.mission.retreat()
        self.left = True
        self.acted(now)

    def on_manual(self, now):
        # 轮次弹窗偶尔认不出来，紧接着的加成选择也说明这一轮打完了
        if self.live:
            self.count_round()
        # 自动轮次的下一轮开局前会弹加成选择，自己倒计时开局；这时去点会把开局取消，游戏就停在结算界面不再继续
        if self.live and self.behaviour.result_each_round and self.game_goes_on(now):
            return
        self.mission.drop_rate(between_rounds=self.live, round_now=self.rounds_seen)

    def on_letter(self, now):
        if self.mission.only:
            return self.on_chosen_letter(now)
        if self.live and self.game_goes_on(now):
            return
        self.mission.letter(between_rounds=self.live)

    def on_chosen_letter(self, now):
        """只能用指定的密函。游戏在选中的密函用完后会自己换成别的，所以一局只用一种，打的轮次不超过它的张数。"""
        if self.live:
            if self.letterless or self.played_out():
                self.mission.confirm_letter(-1, True)
                return
            # 窗口几秒后会自己确认，所以不能逐个点开去找还能用哪一种
            used_up = self.mission.refuse_letter() if self.game_goes_on(now) else not self.mission.keep_letter()
            if used_up:
                self.record(f'run{self.runs_done + 1}-no-letter', '指定的密函已用完，本轮不使用密函，完成后撤离')
                self.letterless, self.hands_off = True, False
            return
        best, held = self.mission.allowed_letter()
        if best is None:
            seen = list(self.mission.letters)
            self.nav.go(World())
            raise LetterNotHeld(self.job.target.column, seen)
        if held < self.job.rounds:
            self.dev.log(f'选中的密函有 {held} 张，本局改为 {held} 轮')
            self.job = replace(self.job, rounds=held)
            self.enter()
            return
        self.mission.confirm_letter(best)

    def on_letter_reward(self, now):
        self.mission.letter_reward()

    def on_result(self, now):
        if self.live and self.behaviour.result_each_round:
            # 每轮打完都出一次结算界面，自动轮次没打完时游戏倒计时几秒后自己开下一轮；一直停在这里才是整局结束
            self.count_round()
            if self.game_goes_on(now):
                return
        finished = self.live
        if finished:
            self.finish_run()
        if self.done():
            return True
        self.start(now)

    def finish_run(self):
        self.live = False
        if self.mission.lost():
            self.runs.append(('失败', self.rounds_seen))
            raise RunLost(f"第 {self.number} 局挑战失败，已完成 {self.rounds_seen} 轮。请降低「每局轮次」，或更换关卡、调整队伍后重试")
        self.runs.append(('打完', self.rounds_seen))
        self.runs_done += 1
        self.failures = 0
        self.give_ups = 0
        self.give_ups_since_result = 0
        self.restarts = 0
        self.tell_progress()
        self.record(
            f'run{self.runs_done}-done',
            f"第 {self.number - 1} 局已完成，共 {self.rounds_seen} 轮",
        )

    def played_out(self):
        return self.left or self.rounds_seen >= self.job.rounds

    def on_start(self, now):
        # 到了开始界面说明上一局已经结束，结算界面没看到也一样，不然下一局会跳过 begin
        if self.live and self.played_out():
            self.finish_run()
        self.live = False
        if self.done():
            return True
        self.start(now)

    def start(self, now):
        if self.due(now):
            self.mission.start()
            self.acted(now)

    def due(self, now):
        """同一次出现只处理一次，过了 RETRY_SECONDS 画面还没变才再处理一次。"""
        return self.acted_on != self.observer.since or now - self.acted_at >= RETRY_SECONDS

    def acted(self, now):
        self.acted_on, self.acted_at = self.observer.since, now

    def on_switching(self, now):
        return self.stalled(self.settled_at, now)

    def on_esc_menu(self, now):
        if self.stalled(self.observer.since, now, '局内菜单未能关闭'):
            return True
        if now - self.observer.since >= ESC_MENU_WAIT:
            self.mission.close_menu()

    def on_other(self, now):
        if now - self.observer.since >= POPUP_WAIT and self.due(now):
            self.acted(now)
            if self.nav.dismiss_popup():
                return
        return self.stalled(self.observer.since, now)

    def stalled(self, since, now, why='无法识别游戏画面'):
        """从 since 起一直没有进展就重新进关卡。返回 True 表示要打的局数已经打完。"""
        if now - max(since, self.entered_at) < STALL_SECONDS:
            return False
        # 已经撤离或打满了轮次，结算界面却一直认不出来：这一局其实打完了，先记上再重新导航，不然会一直重开
        if self.live and self.played_out():
            self.finish_run()
            if self.done():
                return True
        self.record(f'run{self.runs_done + 1}-stalled', f"连续 {STALL_SECONDS} 秒{why}，重新前往关卡")
        self.restart()
        return False


def outcome_text(runs):
    """几局打完、几局放弃、几局失败，一行说完。"""
    done = [rounds for kind, rounds in runs if kind == '打完']
    parts = []
    if done:
        parts.append(f'已完成 {len(done)} 局（{done[0]} 轮）' if len(done) == 1 else f'已完成 {len(done)} 局（共 {sum(done)} 轮）')
    if gave_up := sum(1 for kind, _ in runs if kind == '放弃'):
        parts.append(f'已放弃 {gave_up} 局')
    parts += [f'1 局失败（已完成 {rounds} 轮）' for kind, rounds in runs if kind == '失败']
    return '，'.join(parts) or '未开始挑战'
