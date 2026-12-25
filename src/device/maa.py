"""MaaFramework 上的 Device：用它截图和输入，模板自己找；reader 认文字，由 agent 给。

控制器由界面按 interface.json 里的输入方式建好。不要改用「鼠标锁定跟随」或 WithWindowPos 输入：
它们会反复挂起游戏进程，可能触发反作弊。游戏处理点击时会看真实鼠标在哪，所以鼠标输入要用 WithCursorPos。
"""

import logging
import time

from src.device import anticheat
from src.device.base import Device, DeviceError, Screen
from src.device.recognise import Templates

GUARD_EVERY = 5
# 滚轮一格
NOTCH = 120
TAP, CLICK = 0.02, 0.05
KEYS = {'esc': 0x1B, 'space': 0x20, 'tab': 0x09, 'enter': 0x0D, 'lshift': 0xA0, 'rshift': 0xA1}
KEYS.update({'lcontrol': 0xA2, 'lctrl': 0xA2, 'control': 0xA2, 'rctrl': 0xA3, 'lalt': 0xA4, 'ralt': 0xA5})
KEYS.update({f'f{n}': 0x6F + n for n in range(1, 13)})

log = logging.getLogger(__name__)


def code(name):
    name = str(name).lower()
    if name in KEYS:
        return KEYS[name]
    if len(name) == 1 and name.isascii() and name.isalnum():
        return ord(name.upper())
    raise ValueError(f'不认识的按键「{name}」')


# 光标停在这里不会悬停到任何按钮
PARK = (0.97, 0.5)


class MaaDevice(Device):
    def __init__(self, controller, window, reader, templates=None, sleep=time.sleep, clock=time.monotonic):
        self.controller, self.window, self.wait, self.clock = controller, window, sleep, clock
        self.reader, self.templates = reader, templates or Templates()
        self.height, self.width = 0, 0
        self.guarded_at = float('-inf')

    def done(self, job, what):
        if not job.wait().succeeded:
            raise DeviceError(f'{what}失败，请确认游戏窗口仍然打开。')
        return job

    def frame(self):
        self.sleep(0)
        img = self.done(self.controller.post_screencap(), '截图').get()
        self.height, self.width = img.shape[:2]
        return img

    def ocr(self, img, threshold=None):
        return self.reader.read(img, self.height or img.shape[0], threshold)

    def line(self, img, threshold=0.6):
        return self.reader.line(img, threshold)

    def read(self):
        scr = super().read()
        self.guarded_at = self.clock()
        return scr

    def guard(self):
        if self.clock() - self.guarded_at >= GUARD_EVERY:
            img = self.frame()
            anticheat.check(self.ocr_region(Screen(img, []), *anticheat.REGION, scale=1.0))
            self.guarded_at = self.clock()
        self.before_input()

    def at(self, x, y):
        if not self.width:
            self.frame()
        return round(x * (self.width - 1)), round(y * (self.height - 1))

    def press(self, x, y, seconds):
        spot = self.at(x, y)
        self.done(self.controller.post_touch_down(*spot), '点击')
        try:
            self.sleep(seconds)
        finally:
            # 任务被停止时也要松开
            self.done(self.controller.post_touch_up(), '松开鼠标')

    def click(self, x, y):
        self.guard()
        self.press(x, y, CLICK)
        self.sleep(0.15)

    def attack(self, hold=None):
        self.guard()
        self.press(0.5, 0.5, CLICK if hold is None else max(0.0, float(hold)))

    def key(self, name, hold=None):
        self.key_down(name)
        try:
            self.sleep(TAP if hold is None else float(hold))
        finally:
            self.key_up(name)

    def key_down(self, name):
        self.guard()
        self.done(self.controller.post_key_down(code(name)), f'按下 {name} ')

    def key_up(self, name):
        self.done(self.controller.post_key_up(code(name)), f'松开 {name} ')

    def turn(self, dx, dy):
        self.guard()
        # 游戏只在前台时才读鼠标的相对移动
        if not self.window.bring_to_front():
            raise DeviceError('无法将游戏窗口切换到前台，不能转动视角。')
        # 切到前台要等一会儿，这期间可能点了停止
        self.before_input()
        self.window.move_mouse(round(dx), round(dy))

    def park(self):
        self.before_input()
        self.window.rest_mouse(*PARK)

    def scroll(self, x, y, notches):
        self.guard()
        self.before_input()
        self.wheel(*self.at(x, y), int(notches) * NOTCH)

    def wheel(self, x, y, amount):
        """在画面上的 (x, y) 滚动。controller.post_scroll 不能指定位置，总是滚在窗口左上角，要用流水线的 Scroll 动作。"""
        raise NotImplementedError

    def find(self, img, label, region=None, threshold=None):
        return self.templates.find(img, label, region, threshold)

    def log(self, msg):
        log.info(msg)

    def sleep(self, seconds):
        """wait 由外面给，任务被停止时从里面抛异常。"""
        self.wait(seconds)
