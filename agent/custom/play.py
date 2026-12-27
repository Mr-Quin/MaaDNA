"""沉浸式戏剧、狩月人和钓鱼。菜单在流水线里点，这里是一局里的操作、找图标和计数。"""

import json
import time

from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition
from steps import trace

from custom.message import progress, say
from custom.mission import Session, reported
from custom.screen import look
from custom.settings import attach
from device import TEMPLATES, ContextDevice
from src.device import anticheat
from src.play.fishing import find_bar, reel_in
from src.play.moon_hunter import MoonHunter
from src.play.theatre import Theatre, result
from src.run.skills import Skills


class Mark(CustomRecognition):
    """仓库 assets 里标注的小图，is 是模板名的列表，找到其中一个就算。

    节点不写 roi 时在截取的位置附近找，threshold 不写时是 0.8。
    """

    def analyze(self, context, argv):
        if anticheat.tripped.is_set():
            return None
        want = json.loads(argv.custom_recognition_param)
        h, w = argv.image.shape[:2]
        x, y, rw, rh = argv.roi
        region = None if rw >= w and rh >= h else (x / w, y / h, (x + rw) / w, (y + rh) / h)
        for label in want['is']:
            if box := TEMPLATES.locate(argv.image, label, region, want.get('threshold')):
                return self.AnalyzeResult(box=box, detail={'mark': label})
        return None


class TheatreResult(CustomRecognition):
    """沉浸式戏剧的结算页，参数 won 是要赢的还是输的。"""

    def analyze(self, context, argv):
        _, _, scr = look.at(context, argv.image)
        won = json.loads(argv.custom_recognition_param)['won']
        return self.AnalyzeResult(box=argv.roi, detail={}) if result(scr) is won else None


class Tally:
    """这次任务完成了几局。换任务时清空。"""

    def __init__(self):
        self.job, self.done, self.goal, self.taken_back = None, 0, 0, False

    def at(self, context):
        job = context.get_task_job().job_id
        if job != self.job:
            self.job, self.done, self.goal, self.taken_back = job, 0, 0, False
        return self


tally = Tally()


class CountRun(CustomAction):
    """完成一局。目标写在节点的 attach 里，名字是「局数」这样的单位加「数」，0 是不限。

    参数 name 和 unit 用在日志里；reset 是命中次数要重新数的节点；back 为 true 时改为减掉一局。
    """

    def run(self, context, argv):
        want, score = json.loads(argv.custom_action_param), tally.at(context)
        if want.get('back'):
            # 没按上时会再来一次，同一条鱼只减一次
            if not score.taken_back:
                score.done, score.taken_back = max(0, score.done - 1), True
                progress(context, [(score.done, score.goal or None, want['unit'])])
            return True
        score.taken_back = False
        score.done, score.goal = score.done + 1, attach(context, argv.node_name)[want['unit'] + '数']
        for name in want.get('reset', ()):
            context.clear_hit_count(name)
        whole = f'{score.done}/{score.goal}' if score.goal else score.done
        say(context, f'{want["name"]}：已完成 {whole} {want["unit"]}')
        progress(context, [(score.done, score.goal or None, want['unit'])])
        return True


class Enough(CustomRecognition):
    """已达到目标局数。"""

    def analyze(self, context, argv):
        score = tally.at(context)
        return self.AnalyzeResult(box=argv.roi, detail={}) if score.goal and score.done >= score.goal else None


class PlayLevel(CustomAction):
    """打一局。结束后停在什么界面由流水线去认，所以没进入战斗也算成功。

    参数 reset 是进关卡时点过的按钮，下一局要重新数次数。
    """

    def __init__(self, data):
        super().__init__()
        self.data = data

    @reported
    def run(self, context, argv):
        for name in json.loads(argv.custom_action_param)['reset']:
            context.clear_hit_count(name)
        session = Session(context, self.data)
        skills = Skills(session.dev, session.common, session.keys, time.time)
        try:
            self.level(session, skills, attach(context, argv.node_name)).play()
        finally:
            context.tasker.clear_cache()
        return True


class PlayTheatre(PlayLevel):
    def level(self, session, skills, settings):
        return Theatre(session.dev, skills, session.keys, settings['切换试炼后'], settings['向前移动秒数'])


class PlayMoonHunter(PlayLevel):
    def level(self, session, skills, settings):
        return MoonHunter(session.dev, skills, session.keys)


class FishBar(CustomRecognition):
    """溜鱼的进度条还在。"""

    def analyze(self, context, argv):
        return self.AnalyzeResult(box=argv.roi, detail={}) if find_bar(argv.image) else None


class ReelIn(CustomAction):
    """溜鱼。太久没结束时进度条还在画面上，由流水线去认。"""

    @reported
    def run(self, context, argv):
        try:
            reel_in(ContextDevice(context, trace.log))
        finally:
            context.tasker.clear_cache()
        return True
