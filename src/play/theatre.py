"""沉浸式戏剧「勇者征程」的一层。

一层有五个试炼，只有第一个要走到机关旁开启，后面的会自己接着开始。
"""

import re

from src.device.base import Screen
from src.dna_ui.Defs import REF_HEIGHT, REF_WIDTH
from src.play.level import FIGHT_WAIT, READ_EVERY, Level, buttons
from src.run.job import Failed
from src.run.mission import MissionControl, MissionStuck
from src.walk.approach import PROMPT_BOX, head_for, nudge, prompted
from src.walk.marker_walk import MarkerWalk

RESET, FORWARD = '重置角色位置', '向前移动'
MARKER_WAIT = 10
PRESS_EVERY = 0.5

SETTINGS = '设置'

# 目标栏里写着「第一试炼」的那一行，第五试炼写的是「最终试炼」
TRIAL_TEXT = (34 / REF_WIDTH, 230 / REF_HEIGHT, 219 / REF_WIDTH, 266 / REF_HEIGHT)
TRIAL = re.compile(r'第([一二三四五])试炼|最终试炼')
READS = 3
# 一直读不到第二次的多半是读错了，过了这么久就不管它
PENDING = 8
RED_WAIT = 15
# 角色可能还在攻击，这时按移动键不起作用
SWITCH_SETTLE = 1.5


class Trials:
    """现在是第几试炼。字比场景先变，连着读到几次一样的新试炼才算切换。"""

    def __init__(self):
        self.now = self.new = None
        self.count, self.since = 0, 0

    def read(self, trial, at):
        """返回是不是刚切换到新的试炼。trial 为 None 是没读到，不影响前后的次数。"""
        if trial is None:
            return False
        if self.now in (None, trial):
            self.now, self.new = trial, None
            return False
        if trial != self.new:
            self.new, self.count, self.since = trial, 0, at
        self.count += 1
        if self.count < READS:
            return False
        self.now, self.new = trial, None
        return True

    def pending(self, at):
        return self.new is not None and at - self.since <= PENDING


# 结算页：上面写着「经典剧目/第3幕/勇者征程」，下面每一边是五个试炼，打过的星是亮的
PATH_TEXT = (0.64, 0.11, 0.9, 0.15)
HEADERS = (0.68, 0.19, 0.97, 0.23)
LAST_TRIAL = (0.68, 0.49, 0.97, 0.54)
SIDE = re.compile(r'勇者(征程|归途)')
# 同一边的标题和「第五试炼」左右最多差这么多，两边之间差 0.17
COLUMN = 0.05
# 星在「第五试炼」这几个字左边这么远
STAR_LEFT, STAR_HALF = 0.061, 0.005
STAR_LIT = 110


def result(scr):
    """结算页上刚打完的这一边赢没赢。标题输赢都写「挑战完成」，只能看第五颗星。不是结算页时为 None。"""
    path = scr.match(SIDE, PATH_TEXT)
    header = path and scr.first(path[1][0], HEADERS)
    # 两边的字都可能没读到，只认标题下面的那一行
    row = header and next((i for i in scr.find('第五试炼', LAST_TRIAL) if abs(i['x'] - header['x']) < COLUMN), None)
    if not row:
        return None
    x, y = row['x'] - STAR_LEFT, row['y']
    return scr.brightness(x - STAR_HALF, y - STAR_HALF, x + STAR_HALF, y + STAR_HALF) > STAR_LIT


class Menu(MissionControl):
    # 这里的菜单没有「放弃挑战」，和委托的认法不同
    def menu(self):
        found = buttons(self.dev, self.dev.frame())
        return {'settings': next((i for t, i in found.items() if SETTINGS in t), None)} if found else None


class Theatre(Level):
    results = ('theatre_win', 'theatre_fail')

    def __init__(self, dev, skills, keys, after_trial=RESET, forward=0, **more):
        """after_trial 是切换试炼后怎么移动角色，forward 是向前移动的秒数。"""
        super().__init__(dev, skills, keys, **more)
        self.after_trial, self.forward = after_trial, forward
        self.trials, self.read_at = Trials(), float('-inf')

    def approach(self):
        walker = MarkerWalk(self.dev, self.keys['dodge'], self.clock)
        # 有的关卡一开始就站在机关旁，从后面的试炼重新开始时不用再启动机关
        ready = lambda: self.at_device() or self.fighting()
        if not ready():
            if seen := walker.wait_for_marker(MARKER_WAIT):
                head_for(self.dev, walker, seen)
            if not nudge(self.dev, walker, ready):
                self.dev.log('未检测到机关的交互提示，可能未到达机关旁')
                return False
        return True

    def at_device(self):
        return prompted(self.dev.ocr_region(Screen(self.dev.frame(), []), *PROMPT_BOX, scale=1))

    def start_fight(self):
        end = self.clock() + FIGHT_WAIT
        while not self.fighting():
            if self.clock() >= end:
                self.dev.log('启动机关后未进入战斗')
                return False
            self.dev.key(self.keys['interact'], hold=0.1)
            self.dev.sleep(PRESS_EVERY)
        return True

    def between(self, fighting):
        now = self.clock()
        if now - self.read_at >= READ_EVERY:
            self.read_at = now
            if self.trials.read(self.trial(), now):
                self.casting = False
                self.next_trial()
                return True
        if self.trials.pending(now):
            self.casting = False
        return False

    def trial(self):
        items = self.dev.ocr_region(Screen(self.dev.frame(), []), *TRIAL_TEXT)
        found = TRIAL.search(''.join(i['t'] for i in sorted(items, key=lambda i: i['x'])))
        return found and (found[1] or '五')

    def next_trial(self):
        self.dev.log(f'已进入第{self.trials.now}试炼')
        # 菱形要等切换的动画放完才变红，动画期间按移动键不起作用
        self.until(lambda: self.fighting() or self.finished(), RED_WAIT)
        self.dev.sleep(SWITCH_SETTLE)
        if self.finished():
            return
        if self.after_trial == RESET:
            try:
                if not Menu(self.dev, {}, clock=self.clock).reset_position():
                    raise MissionStuck('未返回关卡画面')
            except MissionStuck as e:
                raise Failed(f'重置角色位置失败：{e}') from e
            # 复位点有时紧贴着墙
            self.dev.key('w', hold=0.5)
        elif self.forward > 0:
            self.dev.key('w', hold=self.forward)
