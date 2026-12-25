"""沉浸式戏剧和狩月人共用的一局：按录好的路线走位开战，之后放技能直到出现结算界面。"""

import time

from src.device.base import Device, Screen, release
from src.dna_ui.Defs import REF_HEIGHT, REF_WIDTH
from src.run.job import Failed

# 左上角目标栏的菱形，金色是还没开战，红色是已开战。两种形状一样，用模板分不开
MARKER = (45 / REF_WIDTH, 273 / REF_HEIGHT, 51 / REF_WIDTH, 286 / REF_HEIGHT)
MARKER_RED = 0.15
# 刚进关卡时角色还在落地，这时按键不起作用
SETTLE = 1
FIGHT_WAIT = 10
NO_COMBAT = 30
# 菱形会闪。消失这么久才停手，切换关卡和加载时按下的技能会留到下一局开场，打断走位
STOP_CASTING = 2
LONGEST = 30 * 60

# 局内菜单右下角一排按钮的文字。不同玩法的菜单按钮不一样，「继续游戏」都有
MENU_TEXT = (0.58, 0.92, 0.98, 0.965)
RESUME = '继续游戏'
READ_EVERY = 1


def is_red(img, box=MARKER):
    H, W = img.shape[:2]
    x0, y0, x1, y1 = box
    crop = img[round(y0 * H) : round(y1 * H), round(x0 * W) : round(x1 * W)]
    b, g, r = crop[..., 0], crop[..., 1], crop[..., 2]
    return bool(((r >= 185) & (g <= 120) & (b <= 120)).mean() > MARKER_RED)


def walk(dev: Device, route, clock=time.monotonic):
    """route 是 [(离上一步多少秒, 按键, 按下还是松开)]。左 Alt 一直按住，动鼠标就不会转视角。"""
    # 按键时设备每隔几秒会先检查反作弊提示，要花不少时间。走之前查一次，路上就不会查
    dev.read()
    held = ['lalt']
    try:
        dev.key_down('lalt')
        at = clock()
        for wait, key, down in route:
            at += wait
            dev.sleep(max(0, at - clock()))
            if down:
                held.append(key)
                dev.key_down(key)
            else:
                dev.key_up(key)
                held.remove(key)
    finally:
        release(dev, held[::-1])


def buttons(dev, img):
    """局内菜单上的按钮，菜单没开时是空的。"""
    items = dev.ocr_region(Screen(img, []), *MENU_TEXT)
    return {i['t']: i for i in items} if any(RESUME in i['t'] for i in items) else {}


class Level:
    results = ()

    def __init__(self, dev, skills, keys, clock=time.monotonic):
        self.dev, self.skills, self.keys, self.clock = dev, skills, keys, clock
        self.casting, self.menu_at = False, float('-inf')

    def route(self):
        raise NotImplementedError

    def approach(self):
        """走到开战的位置，返回是否走到了。"""
        walk(self.dev, self.route(), self.clock)
        return True

    def menu_open(self, img):
        now = self.clock()
        if now - self.menu_at < READ_EVERY:
            return False
        self.menu_at = now
        return bool(buttons(self.dev, img))

    def start_fight(self):
        """走到位以后开战，返回是否已开战。"""
        return self.until(self.fighting, FIGHT_WAIT)

    def between(self, fighting):
        """打的时候每一轮叫一次。返回 True 表示挪动过角色，这一轮不放技能。"""
        return False

    def play(self):
        """出现结算界面时返回 True；没能进入战斗、要重新开始时返回 False。"""
        self.skills.reset()
        self.casting = False
        self.dev.sleep(SETTLE)
        return self.approach() and self.start_fight() and self.fight()

    def fight(self):
        seen = began = self.clock()
        while self.clock() - began < LONGEST:
            img = self.dev.frame()
            if self.finished(img):
                return True
            if self.menu_open(img):
                self.casting = False
                self.dev.key('esc')
                self.dev.sleep(0.5)
                continue
            fighting = is_red(img)
            if fighting:
                seen, self.casting = self.clock(), True
            elif self.clock() - seen > NO_COMBAT:
                self.dev.log(f'连续 {NO_COMBAT} 秒未检测到战斗')
                return False
            elif self.clock() - seen > STOP_CASTING:
                self.casting = False
            if self.between(fighting):
                seen = self.clock()
            elif self.casting:
                self.skills.tick()
            self.dev.sleep(0.2)
        raise Failed(f'单局挑战超过 {LONGEST // 60} 分钟，任务已停止')

    def fighting(self):
        return is_red(self.dev.frame())

    def finished(self, img=None):
        img = self.dev.frame() if img is None else img
        return any(self.dev.find(img, label) for label in self.results)

    def until(self, cond, timeout):
        end = self.clock() + timeout
        while not cond():
            if self.clock() >= end:
                return False
            self.dev.sleep(0.2)
        return True
