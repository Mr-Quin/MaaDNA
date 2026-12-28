"""魔之楔清单、魔之楔的增幅和角色、武器清单。该做哪一步由 src/inventory/ 里的 Collection、Ranks 和 Gallery 决定，点击都在流水线里。"""

import json
import os
import traceback
from dataclasses import replace

import cv2
import numpy as np
from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition
from steps import trace

from custom.message import progress, say
from custom.mission import reported
from custom.report import publish
from custom.screen import FrameClock, look
from device import Reader
from src.device import anticheat
from src.inventory import ranks, roster, wedges
from src.inventory.collection import Collection
from src.inventory.farm import filled
from src.inventory.gallery import Gallery
from src.inventory.store import Store
from src.run.job import Failed

ZOOM = 3
# 日志里一次最多列出这么多个，其余的在清单文件里
LISTED = 20


class Desk:
    """正在进行的一次。read(画面, line) 读出一页，job 用 step(page) 回答现在该做哪一步，take(step, page) 记下马上要做的。

    读法或参数不同的任务改写 read_page、step 和 take。已经有 problem 时 page 是 None，step 要回答 stop。
    section 是存到清单文件的哪一部分，field 是条目里记着分类的那一项，不存清单的写 None。
    """

    def __init__(self, section, field, read, job):
        self.section, self.field, self.read, self.new_job = section, field, read, job
        self.clock = FrameClock()
        self.start(None)

    def start(self, store, brief=False, then=None, **options):
        """options 交给 job。brief 是只看几个，不报进度。then(context, job) 在顺利结束时代替平时的结果说明。"""
        # 沿用上一次的时钟，第一帧会像是等了很久
        self.clock = FrameClock()
        self.job, self.store, self.said = store and self.new_job(now=self.clock.now, **options), store, set()
        self.brief, self.then = brief, then
        self.known = store.names() if store else set()
        # 同一帧里各个节点都要问一遍，只读一次
        self.frame, self.page = None, None

    def look(self, scr, context, image):
        if self.frame is not scr:
            self.frame, self.page = scr, self.read_page(scr, context, image)
        return self.page

    def read_page(self, scr, context, image):
        return self.read(scr, lambda *regions: enlarged(context, image, *regions))

    def step(self, page):
        return self.job.step(page)

    def take(self, step, spot, page):
        self.job.take(step, page)


WEDGES = Desk('wedges', 'tab', wedges.read_page, Collection)
ROSTER = Desk('roster', 'kind', lambda scr, line: roster.read_page(scr, line, ROSTER.known), Gallery)
RANKS = Desk('wedge_ranks', 'group', ranks.read_page, ranks.Ranks)


class ScanStep(CustomRecognition):
    """现在该做的正是参数 is 这一步时识别到，返回要点的位置。"""

    def __init__(self, desk):
        super().__init__()
        self.desk = desk

    def analyze(self, context, argv):
        desk, job = self.desk, self.desk.job
        if anticheat.tripped.is_set() or not job:
            return None
        h, w = argv.image.shape[:2]
        _, _, scr = look.at(context, argv.image)
        if anticheat.tripped.is_set():
            return None
        try:
            page = None if job.problem else desk.look(scr, context, argv.image)
            desk.clock.look(scr, argv.node_name)
            found = desk.step(page)
            desk.clock.looked()
            if not found or found[0] != json.loads(argv.custom_recognition_param)['is']:
                return None
            step, (x, y) = found
            desk.clock.acting()
            desk.take(step, (x, y), page)
            if hasattr(job, 'progress') and not desk.brief and (parts := job.progress()):
                progress(context, parts)
        except Exception:
            # 框架把识别里的异常当作没有识别到，会一直等到超时
            trace.log(traceback.format_exc())
            job.problem = '程序内部错误'
            return None
        return self.AnalyzeResult(box=(round(x * w) - 3, round(y * h) - 3, 6, 6), detail={'step': step})


def enlarged(context, image, *regions):
    h, w = image.shape[:2]
    crops = [image[round(y0 * h) : round(y1 * h), round(x0 * w) : round(x1 * w)] for x0, y0, x1, y1 in regions]
    low = min(len(c) for c in crops)
    strip = np.hstack([c[:low] for c in crops])
    return Reader(context).line(cv2.resize(strip, None, fx=ZOOM, fy=ZOOM, interpolation=cv2.INTER_CUBIC), 0.3)


class StartScan(CustomAction):
    def __init__(self, desk, data):
        super().__init__()
        self.desk, self.path = desk, os.path.join(data, 'inventory', 'inventory.json')

    @reported
    def run(self, context, argv):
        self.desk.start(Store(self.path))
        return True


class ScanRead(CustomAction):
    """一个分类看完了，存下来。"""

    def __init__(self, desk):
        super().__init__()
        self.desk = desk

    @reported
    def run(self, context, argv):
        desk = self.desk
        for part, (total, items) in desk.job.done.items():
            if part not in desk.said:
                if desk.brief:
                    items = filled(items, desk.store.data[desk.section]['items'])
                desk.store.put_part(desk.section, desk.field, part, total, items)
                desk.said.add(part)
                say(context, f'{part}：已收集 {total[0]}/{total[1]}' if desk is WEDGES else f'{part}：已拥有 {total[0]}/{total[1]}')
        for part, items in getattr(desk.job, 'partly', {}).items():
            if part not in desk.said:
                desk.store.put_items(desk.section, desk.field, part, items)
                desk.said.add(part)
        return True


class ScanDone(CustomAction):
    def __init__(self, desk):
        super().__init__()
        self.desk = desk

    @reported
    def run(self, context, argv):
        job, store, brief = self.desk.job, self.desk.store, self.desk.brief
        self.desk.start(None)
        context.tasker.clear_cache()
        for title, found in getattr(job, 'doubts', ()):
            trace.line(f'「{title}」的说明存疑：{replace(found, look=None)}')
        if job.problem:
            raise Failed(f'{job.problem}。任务已停止，请在游戏中确认')
        if not brief:
            for line in summary(self.desk, store.data[self.desk.section]['items']):
                say(context, line)
        publish(store)
        return True


class StartRanks(CustomAction):
    def __init__(self, data):
        super().__init__()
        self.path = os.path.join(data, 'inventory', 'inventory.json')

    @reported
    def run(self, context, argv):
        store = Store(self.path)
        if not store.items('wedges'):
            raise Failed('还没有魔之楔清单。请将「范围」设为「全部」后重新运行')
        RANKS.start(store, items=store.items('wedges'))
        return True


class RanksDone(CustomAction):
    @reported
    def run(self, context, argv):
        job, store = RANKS.job, RANKS.store
        RANKS.start(None)
        context.tasker.clear_cache()
        for panel in job.doubts:
            trace.line(f'未能确认是哪一个魔之楔：{replace(panel, look=None)}')
        found = job.found()
        for group, items in found:
            store.put_part('wedge_ranks', 'group', group, None, items)
        if job.problem:
            raise Failed(f'{job.problem}。任务已停止，请在游戏中确认')
        if json.loads(argv.custom_action_param or 'null') == 'lost':
            raise Failed('在整备界面长时间没有进展，任务已停止。请返回大世界后重试')
        grown = [i for _, items in found for i in items if i['rank']]
        full = sum(i['rank'] == ranks.TOP for i in grown)
        say(context, f'已增幅的金色魔之楔 {len(grown)} 种，其中满级 {full} 种')
        if missed := sorted(job.wanted - job.done):
            say(context, f'以下类型的增幅未能读取：{"、".join(ranks.title(g) for g in missed)}')
        publish(store)
        return True


def summary(desk, items):
    if desk is ROSTER:
        for kind in roster.KINDS:
            missing = [i['name'] for i in items if i['kind'] == kind and not i['owned']]
            yield f'未拥有的{kind} {len(missing)} 个' + (f'：{some(missing)}' if missing else '')
        return
    unseen, spare = [i for i in items if not i['seen']], [i for i in items if (i['held'] or 0) > 1]
    yield f'未收集的魔之楔 {len(unseen)} 个，持有多个的 {len(spare)} 个'
    if ready := [i['name'] for i in unseen if i['craft']]:
        yield f'可以铸造的未收集魔之楔 {len(ready)} 个：{some(ready)}'


def some(names):
    return '、'.join(names[:LISTED]) + (f' 等 {len(names)} 个' if len(names) > LISTED else '')
