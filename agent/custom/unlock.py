"""解锁角色和溯源。该做哪一步由 src/inventory/unlock.py 决定，点击都在流水线里。"""

import os

from maa.custom_action import CustomAction

from custom.collect import Desk
from custom.message import result, say
from custom.mission import reported
from custom.settings import attach
from src.inventory import unlock
from src.inventory.store import Store
from src.run.job import Failed

DESK = Desk(None, None, unlock.read_page, unlock.Unlock)


class StartUnlock(CustomAction):
    """按节点 attach 里的设置开始。"""

    def __init__(self, data):
        super().__init__()
        self.path = os.path.join(data, 'inventory', 'inventory.json')

    @reported
    def run(self, context, argv):
        want = attach(context, argv.node_name)
        kinds = [kind for kind, name in ((unlock.STATS, '追忆'), (unlock.SOURCE, '溯源')) if want[name]]
        DESK.start(Store(self.path), kinds=kinds, rehearse=not want['解锁'])
        return True


class Unlocked(CustomAction):
    """解锁了一项，游戏里已显示为已解锁。"""

    @reported
    def run(self, context, argv):
        kind, name, *number = DESK.job.paid_last
        if kind == 'recall':
            DESK.store.grown(name, 0)
            say(context, f'已解锁角色「{name}」')
        else:
            DESK.store.grown(name, number[0])
            say(context, f'已解锁「{name}」的{unlock.title(number[0])}')
        return True


class UnlockDone(CustomAction):
    @reported
    def run(self, context, argv):
        job, then = DESK.job, DESK.then
        DESK.start(None)
        context.tasker.clear_cache()
        if then and not job.problem:
            then(context, job)
            return True
        for line in outcome(job):
            say(context, line)
        if job.problem:
            raise Failed(f'{job.problem}。任务已停止，请在游戏中确认')
        if job.rehearse and (job.recalled or job.grown):
            result(context, 'plan')
        elif not job.recalled and not job.grown and not job.unread:
            result(context, 'nothing')
        return True


def outcome(job):
    people = [name for name, _ in job.recalled]
    grown = {}
    for name, number in job.grown:
        grown.setdefault(name, []).append(unlock.title(number))
    levels = [f'{name}（{"、".join(titles)}）' for name, titles in grown.items()]
    verb = '可以解锁' if job.rehearse else '共解锁'
    if people:
        yield f'{verb}角色 {len(people)} 个：{"、".join(people)}'
    if levels:
        yield f'{verb}溯源 {len(job.grown)} 个：{"、".join(levels)}'
    if job.rehearse and (people or levels):
        yield '当前执行方式为「只列出计划」，未解锁'
    for name in job.unread:
        yield f'未能读取「{name}」的思绪片段数量，已跳过'
    if not people and not levels and not job.unread and not job.problem:
        what = [name for kind, name in ((unlock.STATS, '角色'), (unlock.SOURCE, '溯源')) if kind in job.kinds]
        yield f'没有可以解锁的{"或".join(what)}'
