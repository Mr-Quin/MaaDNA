"""铸造清单。该做哪一步由 src/inventory/survey.py 决定，点击都在流水线里。"""

import json
import os

import cv2
from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition
from steps import trace

from custom.message import progress, result, say
from custom.mission import reported
from custom.report import publish
from custom.screen import FrameClock, look
from custom.settings import attach, names_in
from device import Reader
from src.device import anticheat
from src.inventory import craft
from src.inventory import forge as F
from src.inventory.catalog import recipe
from src.inventory.smith import Smith
from src.inventory.store import RECIPES, Store
from src.inventory.survey import Survey
from src.inventory.tree import coins, minutes
from src.run.job import Failed

ZOOM = 3
# 日志里一次最多列出这么多个，其余的在清单文件里
LISTED = 20


class Bench:
    """正在进行的一次。"""

    def __init__(self):
        self.survey, self.store, self.clock = None, None, FrameClock()
        # 同一帧里各个节点都要问一遍，只读一次
        self.frame, self.page = None, None
        # 关掉材料说明后列表和刚才一样，读过的小块不用再读
        self.read = {}


bench = Bench()


class ForgeStep(CustomRecognition):
    """现在该做的正是参数 is 这一步时识别到，返回要点的位置。"""

    def analyze(self, context, argv):
        survey = bench.survey
        if anticheat.tripped.is_set() or not survey:
            return None
        h, w = argv.image.shape[:2]
        _, _, scr = look.at(context, argv.image)
        if anticheat.tripped.is_set():
            return None
        if bench.frame is not scr:
            bench.frame, bench.page = scr, F.read_page(scr, lambda region: enlarged(context, argv.image, region))
        page, clock = bench.page, bench.clock
        clock.look(scr, argv.node_name)
        found = survey.step(page)
        clock.looked()
        if not found or found[0] != json.loads(argv.custom_recognition_param)['is']:
            return None
        step, (x, y) = found
        # 「开始铸造」和确认窗口的按钮都在右边，只有铸造武器时能点
        if F.on_button(x, y) and not (step in ('open', 'pay', 'start', 'adjust') and isinstance(survey, Smith)):
            return None
        clock.acting()
        survey.take(step, (x, y), page)
        if parts := survey.progress():
            progress(context, parts)
        if step == 'tip':
            trace.line(f'{page.tip.name}：持有 {page.tip.held} 个，获取途径：{"、".join(page.tip.sources) or "未读出"}')
        return self.AnalyzeResult(box=(round(x * w) - 3, round(y * h) - 3, 6, 6), detail={'step': step})


def enlarged(context, image, region):
    h, w = image.shape[:2]
    x0, y0, x1, y1 = region
    crop = image[round(y0 * h) : round(y1 * h), round(x0 * w) : round(x1 * w)]
    key = crop.shape, crop.tobytes()
    if key not in bench.read:
        bench.read[key] = Reader(context).line(cv2.resize(crop, None, fx=ZOOM, fy=ZOOM, interpolation=cv2.INTER_CUBIC), 0.3)
    return bench.read[key]


class StartForge(CustomAction):
    def __init__(self, data):
        super().__init__()
        self.path = os.path.join(data, 'inventory', 'inventory.json')

    @reported
    def run(self, context, argv):
        bench.__init__()
        store = bench.store = Store(self.path)
        bench.survey = Survey(known=lambda tab, *which: store.told(RECIPES[tab], *which), now=bench.clock.now)
        return True


class ForgeRead(CustomAction):
    """一个分类看完了，存下来。"""

    @reported
    def run(self, context, argv):
        survey, store = bench.survey, bench.store
        for tab, entries in survey.found.items():
            if entries and tab not in survey.tabs:
                store.put(RECIPES[tab], items=survey.result(tab))
                survey.found[tab] = []
                say(context, counted(tab, store.items(RECIPES[tab])))
        return True


class StartMaking(CustomAction):
    """按节点 attach 里的设置开始铸造武器。"""

    def __init__(self, data):
        super().__init__()
        self.path = os.path.join(data, 'inventory', 'inventory.json')

    @reported
    def run(self, context, argv):
        want = attach(context, argv.node_name)
        names = names_in(want['名称']) if want['指定'] else []
        if want['指定'] and not names:
            raise Failed('请先展开「目标」，在「名称」中填写武器的名称')
        bench.__init__()
        store = bench.store = Store(self.path)
        known = lambda tab, *which: store.told(RECIPES[tab], *which)
        bench.survey = Smith(names, want['最多铸造'], not want['铸造'], known, bench.clock.now, want['补齐材料'])
        return True


class MaterialsRead(CustomAction):
    """看完了一个分类。算出要铸造的材料时，把读到的材料配方存下来。"""

    @reported
    def run(self, context, argv):
        smith = bench.survey
        if smith.starts and not smith.batches:
            bench.store.put(RECIPES[F.MATERIALS], items=smith.material_recipes)
            say(context, f'需要先铸造材料：{listed(smith.starts)}')
        return True


class WeaponMade(CustomAction):
    """开始铸造了一把武器或一批材料，游戏里已显示为正在铸造。"""

    @reported
    def run(self, context, argv):
        smith = bench.survey
        if smith.batches:
            name, times = list(smith.batches.items())[-1]
            bench.store.making(RECIPES[F.MATERIALS], name, times)
            say(context, f'已开始铸造{listed({name: times})}')
            return True
        name = smith.made[-1].name
        bench.store.making(RECIPES[F.WEAPONS], name)
        say(context, f'已开始铸造「{name}」')
        return True


class MakingDone(CustomAction):
    @reported
    def run(self, context, argv):
        smith = bench.survey
        bench.survey = None
        context.tasker.clear_cache()
        for line in outcome(smith):
            say(context, line)
        if smith.problem:
            raise Failed(f'{smith.problem}。任务已停止，请在游戏中确认')
        if smith.rehearse and (smith.made or smith.batches):
            result(context, 'plan')
        elif not smith.made and not smith.batches and not smith.starts:
            # 数字没有读出或铜币不足时，不能说没有可铸造的
            if smith.waiting:
                result(context, 'waiting')
            elif not smith.poor and not any(map(smith.unclear, smith.weapon_rows)):
                result(context, 'nothing')
        return True


def outcome(smith):
    names = '、'.join(r.name for r in smith.made)
    if names and smith.rehearse:
        yield f'可以铸造：{names}。当前执行方式为「只列出计划」，未铸造'
        able, tight = craft.together([smith.recipe(F.WEAPONS, e) for e in smith.found[F.WEAPONS] if smith.done(e.row)])
        if able is None and len(smith.made) > 1:
            yield '部分共用材料的名称未知，无法判断能否同时铸造。可先运行「更新铸造清单」'
        if tight:
            yield f'这些武器共用{"、".join(name for name, _, _ in tight)}，现有数量最多可铸造其中 {able} 把'
    elif names:
        yield f'共开始铸造 {len(smith.made)} 把武器：{names}。完成后可通过「领取奖励」领取'
    elif not smith.problem:
        yield '没有可以铸造的指定武器' if smith.names else '没有可以铸造的未拥有武器'
    if smith.batches:
        verb = '需要铸造的材料已核对，未铸造' if smith.rehearse else '共开始铸造材料'
        time = '' if smith.rehearse else f'。全部完成约需{lasting(minutes(smith.batches))}'
        yield f'{verb}：{listed(smith.batches)}，共需铜币 {coins(smith.batches):,}{time}'
    if smith.problem:
        return
    if smith.poor:
        yield '有材料齐全但不能铸造的配方，可能是铜币不足，未铸造共用材料'
    if missed := {name: n for name, n in (smith.starts or {}).items() if name not in smith.batches}:
        yield f'未能开始铸造{listed(missed)}，请在游戏中确认'
    later = {name: n - smith.batches.get(name, 0) for name, n in smith.orders.items() if n > smith.batches.get(name, 0)}
    if smith.waiting:
        yield f'等待共用材料的武器：{"、".join(smith.waiting)}。{then(smith, later)}'
    if smith.unclaimed:
        yield f'「{"」「".join(smith.unclaimed)}」已铸造完成但尚未领取，未计入本次计划。领取后可再次运行'
    if smith.lacking:
        yield f'缺少的材料无法通过铸造补齐，已跳过：{some(f"{name}（{lacks(what)}）" for name, what in smith.lacking)}'
    for name, why in smith.skipped():
        yield f'「{name}」{why}，已跳过'
    if len(smith.made) < smith.most:
        for name in smith.unfound():
            yield f'在铸造列表中没有找到「{name}」，已跳过'


def then(smith, later):
    if smith.rehearse:
        return f'以上材料完成后还需铸造：{listed(later)}' if later else '共用材料完成后即可铸造'
    if later:
        return f'材料完成并领取后再次运行「铸造武器」，将继续铸造{listed(later)}'
    return '材料完成后再次运行「铸造武器」即可铸造'


def listed(batches):
    """{材料名称: 铸造几次} 说成「爆弹」×7。"""
    return '、'.join(f'「{name}」×{times * recipe(name).batch}' for name, times in batches.items())


def lacks(what):
    return '、'.join(f'{name}数量无法确定' if n is None else f'{name} {n} 个' for name, n in what.items())


def lasting(total):
    hours, rest = divmod(total, 60)
    return (f' {hours} 小时' if hours else '') + (f' {rest} 分钟' if rest else '')


def counted(tab, recipes):
    making = sum(r.get('making', False) for r in recipes)
    ready, unread = sum(r['ready'] is True for r in recipes), sum(r['ready'] is None for r in recipes) - making
    return (
        f'{tab}配方 {len(recipes)} 个，可铸造 {ready} 个'
        + (f'，正在铸造或待领取 {making} 个' if making else '')
        + (f'，{unread} 个未读全' if unread else '')
    )


class ForgeDone(CustomAction):
    @reported
    def run(self, context, argv):
        survey, store = bench.survey, bench.store
        bench.survey = None
        context.tasker.clear_cache()
        if survey.problem:
            raise Failed(f'{survey.problem}。任务已停止，请在游戏中确认')
        for line in advice(store.items(RECIPES[F.WEAPONS]), store.items(RECIPES[F.MATERIALS])):
            say(context, line)
        publish(store)
        return True


def advice(weapons, materials):
    can, rest = craft.unowned(weapons)
    if can:
        yield f'可以铸造的未拥有武器 {len(can)} 把：{some(r["name"] for r in can)}'
        made, tight = craft.together(can)
        if made is None:
            yield '部分共用材料的名称未能读取，无法判断能否同时铸造'
        if tight:
            held = '、'.join(f'{name}持有 {have} 个，每把需要 {need} 个' for name, have, need in tight)
            yield f'这些武器共用材料，现有数量最多可铸造其中 {made} 把（{held}）'
            if more := [name for name, _, _ in tight if any(r['name'] == name and r['ready'] for r in materials)]:
                yield f'可以先铸造：{"、".join(more)}'
    else:
        yield '没有可以铸造的未拥有武器'
    if rest:
        yield f'尚不能铸造的未拥有武器 {len(rest)} 把：{some(needs(r) for r in rest)}'
    if short := [r for r in materials if r['ready'] is False and craft.lacking(r)]:
        yield f'材料不足的配方 {len(short)} 个：{some(needs(r) for r in short)}'


def needs(recipe):
    missing = '、'.join(f'{name} {count} 个' for name, count in craft.lacking(recipe))
    return f'{recipe["name"]}（{"缺" + missing if missing else "材料已齐，可能是铜币不足"}）'


def some(names):
    names = list(names)
    return '、'.join(names[:LISTED]) + (f' 等 {len(names)} 个' if len(names) > LISTED else '')
