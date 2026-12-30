"""代替游戏的模拟：RunLoop 直接拿它当任务、导航和画面来跑。

游戏按自己的时钟走阶段，对循环的动作（开局、撤离、开局前的加成弹窗、自动轮次设置）做出反应，各段时长取自
委托扼守的实跑日志。faults 打开实机上见过的毛病，实跑里出过的问题在这里几毫秒就能重放。
"""

from types import SimpleNamespace

import numpy as np

from src.run import observe as O

# 驱离每轮之间的结算界面停多久，之后游戏自己开下一轮
AUTO_RESULT = 5
# 实跑日志里的时长：进图加载、一轮打完到弹窗之间的过场、自动继续时弹窗和加成弹窗各停多久、最后一轮或撤离后到结算
LOADING = 6.9
BETWEEN = 1.7
AUTO_DIALOG = 1.1
AUTO_POPUP = 1.1
SETTLING = 5.4
LEAVING = 6.6
LIMIT = 3600


class SimTimeout(AssertionError):
    pass


class SimGame:
    # 密函不限定名称
    only = None

    def __init__(
        self,
        mode='扼守/无尽',
        round_secs=(37, 22, 34),
        ignore_quits=0,
        auto_ignored=False,
        result_unreadable=False,
        result_each_round=False,
    ):
        """ignore_quits：游戏吞掉的撤离点击次数。auto_ignored：nav 设了自动轮次但游戏里还是关着。
        result_unreadable：结算界面在，但认成 OTHER。
        result_each_round：每轮之后出的是结算界面，不是轮次弹窗；自动轮次倒计时的时候点了什么，游戏就停在结算界面。"""
        self.mode, self.round_secs = mode, round_secs
        self.ignore_quits, self.auto_ignored, self.result_unreadable = ignore_quits, auto_ignored, result_unreadable
        self.result_each_round = result_each_round
        self.now = 0.0
        self.auto = 0
        self.auto_left = 0
        self.rounds_played = 0
        self.phase, self.until, self.then = 'world', None, None
        self.calls = []
        self.slugs = []

    # ---- 游戏自己的时钟 ----

    def go_to(self, phase, lasts=None, then=None):
        self.phase = phase
        self.until = None if lasts is None else self.now + lasts
        self.then = then

    def sleep(self, seconds):
        self.now += seconds
        if self.now > LIMIT:
            raise SimTimeout(f'still going after {LIMIT} s, last phase {self.phase}')
        while self.until is not None and self.now >= self.until:
            self.then()

    def round_starts(self):
        self.go_to('in_run', self.round_secs[min(self.rounds_played, len(self.round_secs) - 1)], self.round_ends)

    def round_ends(self):
        self.rounds_played += 1
        self.go_to('other', BETWEEN, self.next_result_shows if self.result_each_round else self.dialog_shows)

    def next_result_shows(self):
        if self.auto_left:
            self.auto_left -= 1
            self.go_to('result', AUTO_RESULT, lambda: self.go_to('manual', AUTO_POPUP, self.round_starts))
        else:
            self.result_shows()

    def dialog_shows(self):
        if self.auto_left:
            self.auto_left -= 1
            self.go_to('round_dialog', AUTO_DIALOG, lambda: self.go_to('manual', AUTO_POPUP, self.round_starts))
        elif self.auto:
            self.go_to('round_dialog', SETTLING, self.result_shows)
        else:
            self.go_to('round_dialog')

    def result_shows(self):
        self.go_to('result')

    # ---- 循环看到的画面 ----

    def look(self, dev):
        if self.phase == 'result' and self.result_unreadable:
            return O.OTHER
        return {'in_run': O.IN_RUN, 'round_dialog': O.ROUND_DIALOG, 'manual': O.MANUAL, 'result': O.RESULT, 'start': O.START}.get(
            self.phase, O.OTHER
        )

    # ---- 任务和开局、弹窗那些按钮 ----

    def log(self, msg):
        pass

    def checkpoint(self, slug, text):
        self.slugs.append(slug)

    def lost(self):
        return False

    def send_key(self, key):
        self.calls.append(('key', key))

    def close_menu(self):
        self.send_key('esc')

    def start(self):
        self.calls.append('start')
        if self.phase in ('start', 'result'):
            # 自动轮次设成 N，游戏打完第一轮后还会自己继续 N 次，弹窗上 N/N 时也还会继续
            self.auto_left = self.auto
            self.rounds_played = 0
            self.go_to('manual')

    def drop_rate(self, between_rounds=False, round_now=0):
        self.calls.append(('manual', between_rounds))
        if self.phase == 'manual' and self.until is None:
            self.go_to('other', LOADING, self.round_starts)
        elif self.phase == 'manual' and self.result_each_round:
            self.result_shows()

    def retreat(self):
        self.calls.append('retreat')
        if self.phase != 'round_dialog':
            return
        if self.ignore_quits:
            self.ignore_quits -= 1
            return
        self.go_to('other', LEAVING, self.result_shows)

    # ---- 局内 ----

    def frame(self):
        return np.zeros((90, 160, 3), np.uint8)

    def ocr(self, img, threshold=None):
        return []

    def key(self, name, hold=None):
        self.send_key(name)

    def reset_position(self):
        self.calls.append('reset')
        return True

    def give_up(self):
        self.calls.append('give_up')
        self.go_to('other', LEAVING, lambda: self.go_to('world'))

    def reset(self):
        pass

    def tick(self):
        self.calls.append('skills')

    # ---- 导航 ----

    def go(self, target):
        self.calls.append(('go', target))
        self.go_to('world' if type(target).__name__ == 'World' else 'start')

    def where(self):
        return SimpleNamespace(screen=self.phase, info={'mode': self.mode}, in_run=self.phase == 'in_run')

    def set_auto_rounds(self, n):
        self.calls.append(('auto', n))
        if not self.auto_ignored:
            self.auto = n

    def dismiss_popup(self):
        return False


class Fighter:
    """代替 Defence 等打法：一直打下去。"""

    names = ('扼守', '驱离', '探险')
    result_each_round = False

    def __init__(self, kit):
        pass

    def begin(self):
        return True

    def tick(self):
        return True

    def next_round(self):
        pass
