"""用户自己玩的时候在旁边帮忙：一个循环，每轮截一张图给选中的几项辅助共用，直到用户停止。

找图标用的都是很小的局部，直接在 Python 里比，一张图用到底。
"""

import re
import time

import cv2
from maa.custom_action import CustomAction
from steps import trace

from custom.message import say
from custom.mission import SETTINGS, reported
from custom.screen import look
from custom.settings import attach
from device import ContextDevice
from src.device.base import Screen
from src.device.maa import DeviceError, code
from src.dna_ui.Defs import SCREEN_BOX
from src.play import maze, roulette
from src.run.bindings import keys_from_game
from src.run.exploration import QUICK_SOLVE, QUICK_SOLVE_BOX
from src.run.job import Failed
from src.run.observe import IN_RUN, OTHER, in_team, observe
from src.run.skills import Skills
from src.run.waves import NO_WAVE, Waves
from src.session.limits import spending

IDLE, AWAY = 0.1, 0.5
CLEAR_EVERY = 60
MOUSE_BUTTONS = (1, 2, 4, 5, 6)
ZOOM = 2


class Interrupted(Exception):
    """用户切走了窗口，或者自己在操作，这一步不做了。"""


class AssistDevice(ContextDevice):
    """只在游戏位于前台、用户没按着鼠标和同一个键时操作。时间没往前走时，取到的都是同一张画面。"""

    shared = None

    def frame(self):
        if self.shared is None:
            self.shared = super().frame()
        return self.shared

    def pause(self, seconds):
        if seconds > 0:
            self.shared = None
        super().pause(seconds)

    def rest(self, seconds):
        """两轮之间的等待，窗口在后台时也能用。"""
        self.shared = None
        time.sleep(seconds)
        super().check_running()

    def check_running(self):
        super().check_running()
        if not self.window.in_front():
            raise Interrupted

    def before_input(self):
        super().before_input()
        if any(self.window.holding(button) for button in MOUSE_BUTTONS):
            raise Interrupted

    def key_down(self, name):
        if self.window.holding(code(name)):
            raise Interrupted
        super().key_down(name)

    def guard_early(self):
        """提前查一次反作弊，免得接下来要按准时机时停下来查。"""
        if self.clock() - self.guarded_at > 3:
            self.guarded_at = float('-inf')
            self.guard()

    def drag(self, path, pause):
        """按住左键沿 path 走。游戏里拖动只认真实的鼠标。"""
        self.guard()
        window, before = self.window, self.window.cursor()
        try:
            window.rest_mouse(*path[0])
            self.sleep(pause)
            self.before_input()
            window.left_button(True)
            try:
                self.sleep(pause)
                for spot in path[1:]:
                    window.rest_mouse(*spot)
                    self.sleep(pause)
            finally:
                window.left_button(False)
        finally:
            window.put_cursor(before)


def box(name):
    w, h, x0, y0, x1, y1, _ = getattr(SCREEN_BOX, name)
    return x0 / w, y0 / h, x1 / w, y1 / h


def around(area, x, y):
    return area[0] - x, area[1] - y, area[2] + x, area[3] + y


def crop(img, area):
    H, W = img.shape[:2]
    return img[round(area[1] * H) : round(area[3] * H), round(area[0] * W) : round(area[2] * W)]


def share(img, area, low, high):
    """area 里颜色在 low 和 high 之间的像素占多少，颜色是 BGR。"""
    return cv2.inRange(crop(img, area), low, high).mean() / 255


def reads(dev, img, area, word):
    return any(word.search(i['t']) for i in dev.ocr_region(Screen(img, []), *area, scale=3.0))


SPACE = re.compile('space', re.I)


class PickUp:
    """拾取提示：左边是按键，右边是一只手。按键的底色变黑以后才能按。"""

    name = '自动拾取'
    where = IN_RUN
    KEYS_BOX = (0.617, 0.381, 0.639, 0.589)
    LABELS = ('pick_up_f', 'pick_up_e')
    # 按键的图标在 720p 下只有 15 像素，边上会糊进背景。有没有手才决定按不按，这里放宽一些
    ALIKE = 0.72
    DARK = (55, 55, 55)

    def __init__(self, context, dev, common, keys):
        self.dev, self.key = dev, keys['interact']

    def act(self, img):
        found = [p for label in self.LABELS for p in self.dev.templates.places(img, label, self.KEYS_BOX, self.ALIKE, ZOOM)]
        if not found:
            return False
        x0, y0, x1, y1 = spot = max(found)[1]
        w, h = x1 - x0, y1 - y0
        hand = (x0 + 2.75 * w, y0 - 0.5 * h, x0 + 4.75 * w, y0 + 1.5 * h)
        if share(img, spot, (0, 0, 0), self.DARK) < 0.5 or not self.dev.templates.places(img, 'dialog_hand', hand, 0.6, ZOOM):
            return False
        self.dev.key(self.key)
        trace.log('拾取物品')
        self.dev.sleep(0.2)
        return True


class Dialog:
    """肉鸽对话：只有一个选项时点它，能长按空格跳过时就跳过。有礼物可选时留给用户选。"""

    name = '自动跳过肉鸽对话'
    where = OTHER
    OPTIONS_BOX = box('ROGUE_DIALOG')
    SPACE_BOX = around(box('ROGUE_SPACE_TEXT'), 0.015, 0.012)
    HOLD = 3.5
    # 别的菜单同样的位置也会有空格键，按下去可能就确认了
    SCREENS = ('unknown', 'other_menu')

    def __init__(self, context, dev, common, keys):
        self.context, self.dev = context, dev

    def act(self, img):
        dev, places = self.dev, self.dev.templates.places
        options = places(img, 'rogue_dialog', self.OPTIONS_BOX, zoom=ZOOM)
        if len(options) == 1 and not places(img, 'rogue_gift', self.OPTIONS_BOX, zoom=ZOOM):
            x0, y0, x1, y1 = options[0][1]
            dev.log('选择唯一的对话选项')
            dev.click((x0 + x1) / 2, (y0 + y1) / 2)
            dev.sleep(0.3)
            return True
        if not reads(dev, img, self.SPACE_BOX, SPACE):
            return False
        screen, _, scr = look.at(self.context, img)
        if screen not in self.SCREENS or spending(scr.items):
            return False
        dev.log('长按空格跳过对话')
        dev.key('space', hold=self.HOLD)
        return True


class Puzzle:
    """机关。能快速破解时按 F，不能时自己解；同一个机关解几次都不成就交给用户。"""

    where = OTHER
    TRIES = 3
    FORGET = 3

    def __init__(self, context, dev, common, keys):
        self.context, self.dev = context, dev
        self.tries, self.seen = 0, float('-inf')

    def act(self, img):
        if not self.shown(img):
            return False
        now = self.dev.clock()
        if now - self.seen > self.FORGET:
            self.tries = 0
        self.seen = now
        if self.tries >= self.TRIES:
            return False
        if self.quick(img):
            self.dev.log(f'{self.what}：快速破解')
            self.dev.sleep(0.5)
            self.dev.key('f')
            self.dev.sleep(1)
        else:
            self.solve(img)
        self.seen = self.dev.clock()
        self.tries += 1
        if self.tries == self.TRIES and self.shown(self.dev.frame()):
            say(self.context, f'未能自动解锁{self.what}，请手动操作')
        return True

    def quick(self, img):
        return reads(self.dev, img, QUICK_SOLVE_BOX, re.compile(QUICK_SOLVE))


class Maze(Puzzle):
    name = '自动解锁迷宫机关'
    what = '迷宫机关'
    # 有「快速破解」时，重试按钮在它上面一行
    RETRY_BOXES = (box('MAZE_MECH_RETRY_A'), box('MAZE_MECH_RETRY_B'))
    PAUSE = 0.1

    def shown(self, img):
        return any(self.dev.templates.places(img, 'mech_retry', area, 0.65, ZOOM) for area in self.RETRY_BOXES)

    def solve(self, img):
        def score(name):
            return max((s for s, _ in self.dev.templates.places(img, name, maze.PUZZLE_BOX, maze.THRESHOLD)), default=0)

        name = maze.identify(score)
        self.dev.log(f'迷宫机关：{name or "未识别到图案"}')
        if name:
            self.dev.drag(maze.path(name), self.PAUSE)
        self.dev.sleep(1)


class Roulette(Puzzle):
    name = '自动解锁轮盘机关'
    what = '轮盘机关'
    # 「Space」写在轮盘正中间
    SPACE_BOX = around(box('ROULETTE_SPACE_TEXT'), 0.015, 0.012)
    TURNING = 20

    def shown(self, img):
        return reads(self.dev, img, self.SPACE_BOX, SPACE)

    def solve(self, img):
        dev, wheel = self.dev, roulette.read(img)
        nodes = roulette.solve(wheel) if wheel else None
        if wheel:
            dev.log(f'轮盘机关：已点亮 {sum(wheel.lit)}/{len(wheel.lit)} 个节点，触角间隔 {wheel.arms}，需要在 {nodes} 处按键')
        else:
            dev.log('轮盘机关：未识别到轮盘')
        if not nodes:
            dev.sleep(1)
            return
        readings, end = [], dev.clock() + self.TURNING
        while nodes and dev.clock() < end:
            dev.guard_early()
            # 上一张可能是查反作弊之前截的
            dev.sleep(0.005)
            pointing = roulette.arm_angles(dev.frame())
            if len(pointing) != len(wheel.arms):
                continue
            readings.append(f'{dev.clock():.3f}:{pointing[0]:.0f}')
            node = roulette.aimed(pointing[0], wheel, nodes)
            if node is not None:
                dev.key('space')
                nodes.remove(node)
        trace.log(f'触角角度 {" ".join(readings[-40:])}')
        end = dev.clock() + 2
        while dev.clock() < end and not in_team(dev, dev.frame()):
            dev.sleep(0.2)


class Cast:
    """按全局设置放技能，只在关卡里打起来以后放。"""

    name = '自动释放技能'
    where = IN_RUN
    # 任务栏里目标前面的菱形：要击败敌人时是红的，其他目标是金的
    TARGET_BOX = box('SYR_HUD_MARKER')
    RED = (0, 0, 185), (120, 120, 255)
    # 勘察目标的血条
    HEALTH_BOX = box('HEALTH_BAR')
    HEALTH = (150, 200, 135), (165, 215, 150)

    def __init__(self, context, dev, common, keys):
        self.dev = dev
        self.skills = Skills(dev, common, keys, time.time)
        self.waves = Waves(dev, dev.clock)

    def act(self, img):
        if self.fighting(img):
            self.skills.tick()
        # 放过技能，这张图就旧了
        return self.dev.shared is not img

    def fighting(self, img):
        return (
            share(img, self.TARGET_BOX, *self.RED) > 0.15
            or self.dev.find(img, 'serum_icon', box('SERUM_ICON'), 0.7)
            or self.health(img)
            or self.waves.read() != NO_WAVE
        )

    def health(self, img):
        green = cv2.inRange(crop(img, self.HEALTH_BOX), *self.HEALTH)
        return ((green > 0).sum(axis=0) >= 2).sum() >= img.shape[1] * 100 / 2560


HELPERS = (PickUp, Dialog, Maze, Roulette, Cast)
KEYS_USED = {PickUp: ('interact',), Cast: ('combat', 'ultimate', 'geniemon')}


class Assist(CustomAction):
    """选了哪几项写在节点的 attach 里，名字就是各项的 name。"""

    @reported
    def run(self, context, argv):
        settings = attach(context, argv.node_name)
        chosen = [helper for helper in HELPERS if settings.get(helper.name)]
        if not chosen:
            raise Failed('请至少选择一项辅助功能')
        dev = AssistDevice(context, trace.log)
        keys = keys_from_game(dev.window.exe_path())
        for helper in chosen:
            for name in KEYS_USED.get(helper, ()):
                try:
                    code(keys[name])
                except ValueError:
                    raise Failed(f'不支持游戏中设置的按键「{keys[name]}」，请在游戏设置中改为键盘按键') from None
        common = attach(context, SETTINGS)
        say(context, f'实时辅助已启动：{"、".join(helper.name for helper in chosen)}')
        self.serve(context, dev, [helper(context, dev, common, keys) for helper in chosen])

    def serve(self, context, dev, helpers):
        cleared = dev.clock()
        while True:
            # 每次认文字框架都留一份结果，开得久了会一直涨
            if dev.clock() - cleared >= CLEAR_EVERY:
                context.tasker.clear_cache()
                cleared = dev.clock()
            if not dev.window.in_front():
                if not dev.window.is_open():
                    raise Failed('游戏已关闭，实时辅助已停止')
                dev.rest(AWAY)
                continue
            try:
                acted = self.once(dev, helpers)
            except Interrupted:
                acted = False
            except DeviceError:
                # 最小化的瞬间会截不到图
                if dev.window.in_front():
                    raise
                acted = False
            dev.rest(0 if acted else IDLE)

    def once(self, dev, helpers):
        dev.shared = None
        phase, img = observe(dev), dev.frame()
        if phase != IN_RUN:
            for helper in helpers:
                if isinstance(helper, Cast):
                    helper.waves.reset()
        return any(helper.act(img) for helper in helpers if helper.where == phase)
