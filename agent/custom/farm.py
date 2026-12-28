"""刷缺少的魔之楔。该做哪一步由 src/inventory/farm.py 里的 Farm 决定，核对持有数用的是更新魔之楔清单的流水线。"""

import json
import os

from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition

from custom.collect import WEDGES
from custom.message import result, say
from custom.mission import CheckSettings, PlayMission, reported
from custom.settings import attach, names_in
from src.device import anticheat
from src.inventory import advice
from src.inventory.catalog import corrected
from src.inventory.farm import Farm
from src.inventory.goals import section, unfinished_reading
from src.inventory.match import alike
from src.inventory.ranks import ranked
from src.inventory.store import Store
from src.nav import World
from src.run.job import Failed, Lost, Unplayable

LIST = advice.TASKS['wedges']


class Field:
    """正在进行的一次。"""

    farm = store = None

    def start(self, farm, store):
        self.farm, self.store = farm, store

    @property
    def data(self):
        return corrected(ranked(self.store.data))


NOW = Field()


def wanted(settings):
    names = names_in(settings['名称']) if settings['指定'] else []
    if settings['指定'] and not names:
        raise Failed('请展开「目标」，在「名称」中填写魔之楔的完整名称')
    return names


class CheckFarm(CheckSettings):
    """读取清单要十几分钟，先检查设置。"""

    @reported
    def run(self, context, argv):
        wanted(attach(context, 'FarmStart'))
        return super().run(context, argv)


class StartFarm(CustomAction):
    def __init__(self, data):
        super().__init__()
        self.path = os.path.join(data, 'inventory', 'inventory.json')

    @reported
    def run(self, context, argv):
        settings, store = attach(context, argv.node_name), Store(self.path)
        names = wanted(settings)
        if not section(store.data, 'wedges').get('items'):
            raise Failed(f'未能读取魔之楔清单。请单独运行「{LIST}」后重试')
        farm = Farm(settings['最多局数'], settings['金色魔之楔'], names, settings['最高等级'])
        NOW.start(farm, store)
        data = NOW.data
        if missing := unfinished_reading(data).get('wedges'):
            say(context, f'魔之楔清单中缺少以下分类：{"、".join(missing)}。仅刷取已读取分类中的魔之楔。要补全清单，请运行「{LIST}」')
        for name in names:
            if not any(alike(i['name'], name) for i in data['wedges']['items']):
                raise Failed(f'在魔之楔清单中未找到「{name}」。请填写游戏中的完整名称，多个名称用顿号隔开')
        for line in advice.unfarmed(data, farm.copies, names):
            say(context, line)
        return True


class NoWedgeList(CustomRecognition):
    """还没有保存过魔之楔清单，或者上次没有读完时识别到。"""

    def __init__(self, data):
        super().__init__()
        self.path = os.path.join(data, 'inventory', 'inventory.json')

    def analyze(self, context, argv):
        if anticheat.tripped.is_set():
            return None
        data = Store(self.path).data
        return (0, 0, 1, 1) if not section(data, 'wedges').get('items') or 'wedges' in unfinished_reading(data) else None


class FarmStep(CustomRecognition):
    """现在该做的正是参数 is 这一步时识别到。"""

    def analyze(self, context, argv):
        if anticheat.tripped.is_set() or not NOW.farm:
            return None
        step = NOW.farm.step(NOW.data)
        return (0, 0, 1, 1) if step == json.loads(argv.custom_recognition_param)['is'] else None


class StartFarmCheck(CustomAction):
    """只看正在刷的那几个。参数 reset 是要重新数次数的节点，一次任务里会核对很多次。"""

    @reported
    def run(self, context, argv):
        for name in json.loads(argv.custom_action_param)['reset']:
            context.clear_hit_count(name)
        wedges, visits = NOW.store.data['wedges'], NOW.farm.visits(NOW.data)
        known = {}
        for tab, places in visits.items():
            items = [i for i in wedges['items'] if i['tab'] == tab]
            known[tab] = tuple(wedges['totals'][tab]), items, places
        WEDGES.start(NOW.store, brief=True, tabs=list(visits), known=known)
        NOW.farm.checked()
        return True


class PlayFarm(PlayMission):
    def play(self, session, settings):
        farm, context = NOW.farm, session.context
        data, stage = NOW.data, farm.stage
        tell_news(context, data)
        farm.start(data)
        say(context, f'第 {farm.runs + 1}/{farm.most} 局：夜航手册 {advice.stage(stage)}')
        session.quiet, session.most = ('run1-done',), farm.most
        chosen = {'等级': stage['level'], '关卡': stage['enemy'], '第几个': farm.row, '刷几次': 1}
        try:
            session.call({**settings, **chosen}, before=farm.runs)
        except Unplayable as e:
            say(context, f'{e.why}，跳过该关卡')
            farm.refuse()
        except Lost as e:
            say(context, f'{e}')
            lower = farm.lost()
            say(context, f'后续仅挑战 Lv.{lower} 及以下的关卡' if lower else '没有更低等级的关卡可以挑战')
            session.nav.go(World())
        else:
            farm.played()
        return True


class FarmDone(CustomAction):
    @reported
    def run(self, context, argv):
        farm, data = NOW.farm, NOW.data
        NOW.start(None, None)
        tell_news(context, data, farm)
        left, blocked = farm.left(data)
        if farm.runs and (ready := farm.ready(data)):
            say(context, f'现在可以铸造：{listed(ready)}')
        if farm.runs and left:
            say(context, f'仍可刷取：{listed(left)}')
        if blocked:
            say(context, f'以下魔之楔的掉落关卡均无法挑战：{listed(blocked)}')
        if beyond := farm.beyond(data):
            say(context, f'以下魔之楔仅在更高等级的关卡掉落：{listed(beyond)}')
        # 运行记录和通知里只留最后一条，所以结果要最后说
        if not farm.runs:
            if farm.losses:
                raise Failed(f'挑战失败 {farm.losses} 局，没有更低等级的关卡可以挑战。请调整队伍后重试')
            if farm.refused:
                raise Failed('等级上限内可掉落目标魔之楔的关卡均无法挑战')
            say(context, f'{"等级上限内" if beyond else "夜航手册中"}无可刷取的目标魔之楔，任务结束')
            result(context, 'nothing')
            return True
        gained = [f'{name}（{color}）' for name, color, _ in farm.gained(data)]
        news = f'获得{"、".join(gained)}' if gained else '未获得目标魔之楔'
        lost = f'，另有 {farm.losses} 局挑战失败' if farm.losses else ''
        say(context, f'任务结束，共挑战 {farm.runs} 局{lost}，{news}')
        return True


def listed(wedges):
    return advice.names([{'name': advice.colored(w)} for w in wedges])


def tell_news(context, data, farm=None):
    for name, color, more in (farm or NOW.farm).news(data):
        say(context, f'已获得「{name}」（{color}）{more} 个')
