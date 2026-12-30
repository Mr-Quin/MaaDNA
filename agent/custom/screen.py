"""认出当前是哪个界面。

判据都在 src/nav/screens.py，流水线和战斗用的是同一份。一帧只读一次文字，同一轮 next 里的
其他节点直接用读好的结果；每次读完都看一眼有没有反作弊报错。
"""

import json
import os
import time
import traceback
import zlib

import cv2
import numpy as np
from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition
from steps import trace

from custom.message import say
from device import Reader
from src.device import anticheat
from src.device.base import Screen
from src.nav import screens
from src.session import view

ATLAS = screens.load_atlas()
# 这些信息是要点的那个字
TARGETS = ('enter', 'confirm', 'back')


# 左上角返回标记右边的界面标题
TITLE = (0.04, 0, 0.16, 0.055)

CRASHED = '程序内部错误，任务已停止。请将运行记录反馈给开发者，分享前先遮挡个人信息'


class Look:
    def __init__(self):
        self.key, self.seen = None, None
        # 正在启动游戏：看到过启动或标题界面，还没进到游戏里
        self.booting = False

    def at(self, context, image):
        """(界面, 信息, Screen)。"""
        key = zlib.crc32(image)
        if key != self.key:
            scr = Screen(image, Reader(context).read(image, image.shape[0]))
            try:
                anticheat.check(scr.items)
            except anticheat.AntiCheat:
                halt.lock()
            self.key, self.seen = key, (*screens.classify(scr, ATLAS), scr)
            if scr.items:
                trace.private = key, view.private(self.seen[0], scr.items)
            if self.seen[0] != 'unknown':
                self.booting = self.seen[0] in ('boot', 'title')
        return self.seen


look = Look()


class FrameClock:
    """now() 是正在看的这一帧最早可能是什么时候截的，用来判断点击或滚动以后过了多久。

    读一帧文字要大半秒。按读完的时间算，动作刚做完时截的画面也像是等了很久，会以为没有反应又做一次。
    截图的时间拿不到，只知道是在上一帧看完以后。
    """

    def __init__(self, clock=time.monotonic):
        self.clock, self.asked = clock, set()
        self.frame, self.at, self.idle = None, clock(), clock()

    def now(self):
        return self.at

    def look(self, frame, node):
        """画面完全没有变时 frame 也不变，但同一帧里一个节点只会问一次。"""
        if frame is not self.frame or node in self.asked:
            self.frame, self.asked, self.at = frame, set(), self.idle
        self.asked.add(node)

    def acting(self):
        self.at = self.clock()

    def looked(self):
        self.idle = self.clock()


def last_frame(context):
    """最后截的一张图，盖住账号信息。拿不到时为 None，不能影响说明原因。"""
    try:
        image = context.tasker.controller.cached_image
        name, _, scr = look.at(context, image)
    except Exception:
        return None
    # 一个字都没读到时不知道是什么界面，能盖的都盖上
    return view.cover(image, view.private(name, scr.items) if scr.items else (view.UID, view.CHAT, *view.PROFILE))


def failed(context, why):
    """说明失败的原因，附上最后的画面和运行记录的位置。"""
    say(context, why, extra=trace.evidence(last_frame(context)))


class ScreenIs(CustomRecognition):
    """参数 is 是界面名的列表：src/nav/screens.py 里各判据返回的名字，加上 anticheat。

    untitled 要求左上角的标题里没有这几个字，用来认从一个界面点进去的下一层。
    where 可以再要求信息里的某一项等于某个值，比如 {"login": true}。
    识别到时返回要点的按钮的位置，没有按钮的是整个画面；button 为 true 时没读到按钮就不算识别到。
    """

    def analyze(self, context, argv):
        want = json.loads(argv.custom_recognition_param)
        h, w = argv.image.shape[:2]
        name, info, scr = 'anticheat', {}, None
        if not anticheat.tripped.is_set():
            try:
                name, info, scr = look.at(context, argv.image)
            except Exception:
                trace.log(traceback.format_exc())
                # 看不了画面就不知道有没有反作弊提示，交给 StopEverything 结束任务
                return self.AnalyzeResult(box=(0, 0, w, h), detail={}) if 'anticheat' in want['is'] else None
            if anticheat.tripped.is_set():
                name, info = 'anticheat', {}
        if name not in want['is'] or any(info.get(k) != v for k, v in want.get('where', {}).items()):
            return None
        if want.get('untitled') and scr.find(want['untitled'], TITLE):
            return None
        spot = next((info[t] for t in TARGETS if info.get(t)), None)
        if want.get('button') and not spot:
            return None
        box = (round(spot['x'] * w) - 5, round(spot['y'] * h) - 5, 10, 10) if spot else (0, 0, w, h)
        return self.AnalyzeResult(box=box, detail={'screen': name})


class StuckOn(CustomRecognition):
    """一直停在认不出的画面上。加载和切换时的黑屏不算，启动游戏时也不算，那时按 Esc 会退出游戏。参数 seconds 是停多久才算。"""

    def __init__(self):
        super().__init__()
        self.before, self.since, self.seen = None, 0, 0

    def analyze(self, context, argv):
        name, _, _ = look.at(context, argv.image)
        now, small = time.monotonic(), cv2.resize(argv.image, (32, 18), interpolation=cv2.INTER_AREA).astype(np.int16)
        # 前面的节点命中时轮不到这里，中间隔久了就不算一直停着
        still = self.before is not None and now - self.seen < 3 and np.abs(small - self.before).mean() < 6
        self.seen = now
        if name != 'unknown' or look.booting or small.mean() < 12 or not still:
            self.before, self.since = small if name == 'unknown' else None, now
            return None
        if now - self.since < json.loads(argv.custom_recognition_param)['seconds']:
            return None
        self.before = None
        return self.AnalyzeResult(box=argv.roi, detail={})


ANTICHEAT = (
    '检测到游戏的反作弊提示，已停止并锁定所有任务。请先检查游戏是否正常。确认无误后，点击窗口顶部的「解除锁定」，或在「工具」中解除。'
)


class Halt:
    """反作弊报错的锁定标记。界面每次开始都会新开一个 agent 进程，所以要存成文件。"""

    def __init__(self):
        self.path = None

    def set_up(self, data):
        self.path = os.path.join(data, 'config', 'anticheat_stop')
        if os.path.exists(self.path):
            anticheat.tripped.set()

    def lock(self):
        anticheat.tripped.set()
        if self.path:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, 'w', encoding='utf-8') as f:
                f.write(time.strftime('%Y-%m-%d %H:%M:%S'))

    def now(self, context):
        """锁定并停止。停止以后界面不再收到消息，也随时可能关掉这个进程，所以别的都要先做完。"""
        try:
            self.lock()
            say(context, ANTICHEAT, display=['log', 'dialog'])
        finally:
            context.tasker.post_stop()

    def lift(self):
        if self.path and os.path.exists(self.path):
            os.remove(self.path)
        anticheat.tripped.clear()


halt = Halt()


class StopEverything(CustomAction):
    """反作弊报错后停下，用户解除之前，后面的任务一开始也会走到这里。只是看不了画面时不锁定。"""

    def run(self, context, argv):
        if anticheat.tripped.is_set():
            halt.now(context)
        else:
            failed(context, CRASHED)
        return False


class Fail(CustomAction):
    """让任务失败，附上最后的画面。原因写在节点的 focus 里。内置的 StopTask 会让界面显示任务成功。"""

    def run(self, context, argv):
        failed(context, '任务失败时的画面：')
        return False


class LiftStop(CustomAction):
    def run(self, context, argv):
        halt.lift()
        return True


class StopQueue(CustomAction):
    """取消列表里还没跑的任务。内置的 StopTask 只结束当前这个。"""

    def run(self, context, argv):
        context.tasker.post_stop()
        return True
