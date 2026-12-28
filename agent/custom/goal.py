"""获取角色和武器。该做哪一步由 src/inventory/pursuit.py 里的 Pursuit 决定，铸造、解锁和买密函用的是各自任务的流水线。"""

import json
import os

from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition

from custom.forge import bench, listed
from custom.inventory import desk
from custom.message import progress, result, say
from custom.mission import ONCE, CheckSettings, PlayMission, only, reported, wait_for_refresh
from custom.settings import attach, names_in
from custom.unlock import DESK
from src.device import anticheat
from src.inventory.errand import SECTIONS
from src.inventory.pursuit import CHARACTERS, WEAPONS, Commission, Pursuit, Unknown, targets
from src.inventory.store import Store
from src.inventory.tree import coins
from src.run.job import Failed

LABELS = {CHARACTERS: '角色', WEAPONS: '武器'}


class Aim:
    """正在进行的一次。"""

    pursuit = store = None

    def start(self, pursuit, store):
        self.pursuit, self.store = pursuit, store


NOW = Aim()


def wanted(settings):
    names = names_in(settings['名称']) if settings['指定'] else []
    if settings['指定'] and not names:
        raise Failed('请先展开「目标」，在「名称」中填写角色或武器的名称')
    return names


class CheckGoal(CheckSettings):
    @reported
    def run(self, context, argv):
        NOW.start(None, None)
        wanted(attach(context, 'GoalStart'))
        return super().run(context, argv)


class LettersUnlisted(CustomRecognition):
    """还没有读过密函清单时识别到。没有清单就不知道哪些有密函、在商店里叫什么。"""

    def __init__(self, data):
        super().__init__()
        self.path = os.path.join(data, 'inventory', 'inventory.json')

    def analyze(self, context, argv):
        if anticheat.tripped.is_set():
            return None
        store = Store(self.path)
        return None if all(store.items(section) for section in LABELS) else (0, 0, 1, 1)


class StartGoal(CustomAction):
    def __init__(self, data):
        super().__init__()
        self.path = os.path.join(data, 'inventory', 'inventory.json')

    @reported
    def run(self, context, argv):
        want, store = attach(context, argv.node_name), Store(self.path)
        names = wanted(want)
        try:
            found, finished = targets(store.data, [s for s, label in LABELS.items() if want[label]], names)
        except Unknown as e:
            raise Failed(f'在角色和武器清单中未找到「{e}」。请填写游戏中的完整名称，多个名称用顿号隔开') from None
        for name in finished:
            say(context, f'「{name}」已满级，或持有的数量已足够升到满级，已跳过')
        pursuit = Pursuit(
            found,
            named=bool(names),
            real=want['执行'],
            most=want['最多完成'],
            runs=want['最多局数'],
            rounds=want['每局轮次'],
            clues=want['最多使用线索'],
            reserve=want['保留线索'],
            patient=want['没有委托时'] == ONCE,
        )
        NOW.start(pursuit, store)
        if pursuit.real and found:
            progress(context, [(0, pursuit.most_runs, '局')])
        return True


class GoalStep(CustomRecognition):
    """现在该做的正是参数 is 这一步时识别到。"""

    def analyze(self, context, argv):
        if anticheat.tripped.is_set() or not NOW.pursuit:
            return None
        return (0, 0, 1, 1) if NOW.pursuit.step() == json.loads(argv.custom_recognition_param)['is'] else None


class Visit(CustomAction):
    """打开了要核对的界面。参数 reset 是要重新数次数的节点，一次任务里会来很多次。"""

    @reported
    def run(self, context, argv):
        for name in json.loads(argv.custom_action_param)['reset']:
            context.clear_hit_count(name)
        self.start(NOW.pursuit, NOW.store)
        return True


class StartGoalForge(Visit):
    def start(self, pursuit, store):
        names = [t.name for t in pursuit.pending(WEAPONS)]
        settings = {'names': names, 'unowned': not pursuit.named, 'most': pursuit.most - len(pursuit.done), 'started': pursuit.waiting}
        then = lambda context, smith: pursuit.forged(smith)
        bench.start(store, Commission, brief=True, then=then, rehearse=not pursuit.real, materials=True, **settings)


class StartGoalLoadout(Visit):
    def start(self, pursuit, store):
        names = [t.name for t in pursuit.pending(CHARACTERS)]
        then = lambda context, job: pursuit.unlocked(job)
        DESK.start(store, brief=True, then=then, rehearse=not pursuit.real, names=names, most=pursuit.left)


class StartGoalBuy(Visit):
    def start(self, pursuit, store):
        target = pursuit.target
        tab = next(tab for tab, section in SECTIONS.items() if section == target.section)
        options = {'tabs': [tab], 'limits': pursuit.order(), 'names': [target.letter], 'rehearse': not pursuit.real}
        desk.start(store, brief=True, then=lambda context, errand: pursuit.stocked(errand), **options)


class PlayGoal(PlayMission):
    def play(self, session, settings):
        pursuit, context = NOW.pursuit, session.context
        target, names = pursuit.target, [pursuit.target.letter]
        say(context, f'第 {pursuit.runs + 1}/{pursuit.most_runs} 局：使用「{target.name}」的密函')
        session.quiet, session.most = ('run1-done',), pursuit.most_runs
        session.letter_only = only(names)
        session.letter_rank = lambda name: 0 if session.letter_only(name) else 1
        chosen = {'密函': LABELS[target.section], '每局轮次': pursuit.rounds, '刷几次': 1}
        played = session.call({**settings, **chosen}, before=pursuit.runs)
        if not played.skipped:
            pursuit.played(max(1, played.spent))
            progress(context, [(pursuit.runs, pursuit.most_runs, '局')])
            return True
        say(context, played.note)
        if played.letters_left:
            pursuit.no_mission()
        else:
            pursuit.unusable()
        return True


class WaitGoal(PlayMission):
    def play(self, session, settings):
        pursuit = NOW.pursuit
        wait_for_refresh(session, '当前没有合适的委托', pursuit.runs, pursuit.most_runs)
        pursuit.refreshed()
        return True


class GoalDone(CustomAction):
    @reported
    def run(self, context, argv):
        pursuit = NOW.pursuit
        NOW.start(None, None)
        for line in outcome(pursuit):
            say(context, line)
        report(context, pursuit)
        return True


def outcome(pursuit):
    if blocked := pursuit.blocked():
        yield '以下目标无法继续：' + '、'.join(f'{name}（{why}）' for name, why in blocked)
    if pursuit.why == 'unfound':
        yield '连续多种密函未在商店中找到，已停止查找其他目标'
    if pursuit.busy:
        yield f'正在铸造或待领取：{"、".join(pursuit.busy)}'
    if pursuit.waiting and not (pursuit.batches and not pursuit.real):
        yield f'等待共用材料的武器：{"、".join(pursuit.waiting)}。材料完成后再次运行本任务即可铸造'
    if pursuit.short:
        yield '线索不足，或已达到「最多使用线索」「保留线索」的限制，无法补充密函'
    if pursuit.closed:
        yield f'没有合适的{"或".join(LABELS[s] for s in LABELS if s in pursuit.closed)}委托'
    # 运行记录和通知里只留最后一条，所以结果要最后说
    did = '、'.join(pursuit.done)
    if not pursuit.real:
        plan = [did] if did else []
        if pursuit.batches:
            plan.append(f'为「{"、".join(pursuit.waiting)}」铸造共用材料{listed(pursuit.batches)}，共需铜币 {coins(pursuit.batches):,}')
        plan += [f'为「{pursuit.target.name}」购买密函 {pursuit.bought} 张并挑战委托'] if pursuit.target and pursuit.bought else []
        plan += [f'使用持有的 {pursuit.held} 张密函挑战「{pursuit.target.name}」的委托'] if pursuit.target and not pursuit.bought else []
        yield f'计划：{"；".join(plan) or "没有可执行的内容"}。当前执行方式为「只列出计划」，未执行'
        return
    used = f'共挑战 {pursuit.runs} 局，使用线索 {pursuit.spent} 个'
    yield f'任务结束，{used}。{did or "没有新获得的角色、溯源或武器"}'


def report(context, pursuit):
    if not pursuit.real and (pursuit.done or pursuit.batches or pursuit.target):
        result(context, 'plan')
    elif pursuit.done:
        return
    elif pursuit.waiting or pursuit.busy:
        result(context, 'waiting')
    elif pursuit.why == 'limit':
        result(context, 'limit')
    elif pursuit.short:
        result(context, 'short')
    elif pursuit.closed:
        result(context, 'no_mission')
    elif pursuit.blocked():
        result(context, 'stuck')
    else:
        result(context, 'nothing')
