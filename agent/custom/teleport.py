"""传送。该做哪一步由 src/nav/teleport.py 决定，点击都在流水线里。"""

import time

from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition
from steps import trace

from custom.collect import Desk
from custom.message import say
from custom.mission import reported
from custom.screen import look
from custom.settings import attach
from src.nav import teleport
from src.run.job import Failed


class Route(Desk):
    def start(self, job):
        self.job, self.frame, self.page, self.away = job, None, None, None


# 秒
LOADING = 1.2

ROUTE = Route(None, None, teleport.read_page, None)


class StartTeleport(CustomAction):
    """按节点 attach 里的区域和传送点开始。"""

    @reported
    def run(self, context, argv):
        want = attach(context, argv.node_name)
        ROUTE.start(teleport.Trip(want['区域'], want['传送点'], now=ROUTE.clock.now))
        return True


class TeleportLoading(CustomRecognition):
    """正在加载。右下角的百分比太小，常常读不出来，所以看大世界和地图是不是都不见了。

    点击「传送」后会先回到原来的地方，切换时也有一瞬间什么都认不出，要持续一会儿才算。
    """

    def analyze(self, context, argv):
        name, _, scr = look.at(context, argv.image)
        page = teleport.read_page(scr)
        # 加载界面上的提示会被当成 choice
        if name != 'unknown' or (page and page.kind != 'choice'):
            ROUTE.away = None
            return None
        now = time.monotonic()
        ROUTE.away = ROUTE.away or now
        if now - ROUTE.away < LOADING:
            return None
        return self.AnalyzeResult(box=(0, 0, argv.image.shape[1], argv.image.shape[0]), detail={})


class Teleported(CustomAction):
    @reported
    def run(self, context, argv):
        trip = ROUTE.job
        ROUTE.start(None)
        say(context, f'已传送到「{trip.name}」（{trip.area}）')
        return True


class TeleportStop(CustomAction):
    @reported
    def run(self, context, argv):
        trip = ROUTE.job
        ROUTE.start(None)
        trace.line(f'传送点的位置：{trip.names}')
        raise Failed(f'{trip.problem}。任务已停止')
