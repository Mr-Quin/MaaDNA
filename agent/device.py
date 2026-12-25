"""把正在跑的 MaaFramework 任务包成 src 里游戏逻辑用的 Device。"""

import re
import time

from steps import record

from src.device import anticheat
from src.device.maa import DeviceError, MaaDevice
from src.device.recognise import Templates
from src.device.window import Window

TEMPLATES = Templates()


class Stopped(Exception):
    """用户点了停止。"""


# 右下角的按键提示，模型读出来大小写不定
ESC = re.compile(r'\besc\b', re.I)


class Reader:
    """用框架自己的 OCR，模型和日志都和流水线共用一份。"""

    def __init__(self, context):
        self.context = context

    def read(self, img, window_height, threshold=None):
        from maa.pipeline import JOCR, JRecognitionType

        h, w = img.shape[:2]
        # 识别的区域不能超出图片，不给就是整张
        found = self.context.run_recognition_direct(JRecognitionType.OCR, JOCR(threshold=0.5 if threshold is None else threshold), img)
        items = []
        for hit in found.all_results if found else ():
            if hit.score >= (0.5 if threshold is None else threshold) and hit.text.strip():
                x, y, bw, bh = hit.box
                items.append({'t': ESC.sub('ESC', hit.text.strip()), 'x': (x + bw / 2) / w, 'y': (y + bh / 2) / h})
        return sorted(items, key=lambda i: (i['y'], i['x']))

    def line(self, img, threshold):
        from maa.pipeline import JOCR, JRecognitionType

        found = self.context.run_recognition_direct(JRecognitionType.OCR, JOCR(threshold=threshold, only_rec=True), img)
        hits = [hit for hit in (found.all_results if found else ()) if hit.score >= threshold]
        return hits[0].text.strip() if hits else ''


class ContextDevice(MaaDevice):
    def __init__(self, context, log):
        controller = context.tasker.controller
        super().__init__(controller, Window(controller.info['hwnd']), reader=Reader(context), templates=TEMPLATES, sleep=self.pause)
        self.context, self.say = context, log
        self.latest = None
        # 智能体操作时，每次输入前再问一次会话还在不在
        self.allow = None

    def frame(self):
        self.latest = super().frame()
        return self.latest

    def before_input(self):
        self.check_running()
        if self.allow:
            self.allow()

    def check_running(self):
        if anticheat.tripped.is_set():
            raise anticheat.AntiCheat([])
        if record.asked_to_stop():
            self.context.tasker.post_stop()
            raise Stopped
        if self.context.tasker.stopping:
            raise Stopped

    def wheel(self, x, y, amount):
        from maa.pipeline import JActionType, JScroll

        done = self.context.run_action_direct(JActionType.Scroll, JScroll(target=(x, y, 1, 1), dy=amount))
        if not done or not done.success:
            raise DeviceError('滚动失败，请确认游戏窗口仍然打开。')

    def pause(self, seconds):
        end = time.monotonic() + seconds
        while True:
            self.check_running()
            left = end - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(left, 0.1))

    def log(self, msg):
        self.say(msg, self.latest)

    def snapshot(self, name, frame=None):
        self.say(name, self.latest if frame is None else frame)
