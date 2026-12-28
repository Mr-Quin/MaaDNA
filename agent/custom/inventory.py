"""持有清单和购买密函。该做哪一步由 src/inventory/errand.py 决定，点击都在流水线里。"""

import os

import cv2
from maa.custom_action import CustomAction
from steps import trace

from custom.collect import Desk
from custom.message import progress, result, say
from custom.mission import reported
from custom.report import publish
from custom.settings import attach, names_in
from device import Reader
from src.inventory import craft
from src.inventory import letters as L
from src.inventory.errand import SECTIONS, Errand
from src.inventory.needs import Limits, plan
from src.inventory.store import RECIPES, Store
from src.run.job import Failed

LABELS = {'characters': '角色', 'weapons': '武器'}
# 购买窗口里的数字只有十来个像素高，放大后再认一次
ZOOM = 3


class Letters(Desk):
    """密函商店。page 是 (列表, 购买窗口)。"""

    new_only = ()

    def __init__(self):
        super().__init__(None, None, None, Errand)

    def read_page(self, scr, context, image):
        offer = L.read_offer(scr, lambda region: zoomed(context, image, region), lambda: level_icon(context, image))
        return L.read_page(scr), offer

    def step(self, page):
        return self.job.step(*(page or (None, None)))

    def take(self, step, spot, page):
        self.job.take(step, spot, *(page or (None, None)))
        if step == 'read':
            trace.line(described(page[1]))


desk = Letters()


def described(offer):
    level = '未拥有' if offer.owned is False else f'等级 {show(offer.level)}'
    return f'{offer.name}：持有 {show(offer.held)} 张，{level}，最多可兑换 {show(offer.most)} 张'


def show(value):
    return '未读出' if value is None else value


def level_icon(context, image):
    for level in (0, 1, 2, 5, 6):
        found = context.run_recognition(f'LetterLevel{level}', image)
        if found and found.hit:
            return level
    return None


def zoomed(context, image, region):
    h, w = image.shape[:2]
    x0, y0, x1, y1 = region
    crop = image[round(y0 * h) : round(y1 * h), round(x0 * w) : round(x1 * w)]
    crop = cv2.resize(crop, None, fx=ZOOM, fy=ZOOM, interpolation=cv2.INTER_CUBIC)
    return ''.join(i['t'] for i in sorted(Reader(context).read(crop, h), key=lambda i: i['x']))


class StartLetters(CustomAction):
    """按节点 attach 里的设置开始。"""

    def __init__(self, data):
        super().__init__()
        self.path = os.path.join(data, 'inventory', 'inventory.json')

    @reported
    def run(self, context, argv):
        want = attach(context, argv.node_name)
        tabs = [tab for tab in SECTIONS if tab in want['种类']]
        limits, names, desk.new_only = None, [], ()
        if '购买' in want:
            limits = Limits(want['每种补到'], want['最多使用线索'], want['保留线索'])
            desk.new_only = ['weapons'] if want['仅未拥有的武器'] else []
            if want['指定']:
                names = names_in(want['名称'])
                if not names:
                    raise Failed('请先展开「目标」，在「名称」中填写角色或武器的名称')
        desk.start(Store(self.path), tabs=tabs, limits=limits, names=names, rehearse=not want.get('购买'))
        return True


class LettersRead(CustomAction):
    """看完了列表的一遍。需要的都读完后保存，再排要买的。"""

    @reported
    def run(self, context, argv):
        errand, store = desk.job, desk.store
        if errand.passes or errand.planned:
            return True
        for section, items in errand.found.items():
            if errand.limits:
                # 购买前只看没升满的，已经升满的沿用上次的
                items = {n: f for n, f in store.items(section).items() if f['finished'] and n not in items} | items
            store.put(section, items=items)
        if errand.clues is not None:
            store.put('clues', at_least=errand.clues)
        say(context, summary(errand))
        if errand.limits:
            recipes = store.recent(RECIPES['武器'])
            unowned = [n for n, f in errand.found.get('weapons', {}).items() if f['owned'] is False]
            missing = {n: left for n in unowned if (left := craft.letters_left(n, recipes)) is not None}
            if done := [n for n, left in missing.items() if left == 0]:
                say(context, f'设计稿和专用部件已齐，或正在铸造、待领取，不再购买密函：{"、".join(done)}')
            rules = {'new_only': desk.new_only, 'missing': missing}
            orders = plan(errand.found, errand.limits, errand.clues, **rules)
            errand.buy(orders)
            if orders:
                say(context, '计划购买：' + '、'.join(f'{o.name} {o.count} 张' for o in orders))
                progress(context, errand.progress())
            elif plan(errand.found, Limits(errand.limits.stock, 10**9), 10**9, **rules):
                errand.short = True
                say(context, '有需要购买的密函，但线索不足，或受「最多使用线索」「保留线索」限制，未购买')
            elif plan(unread(errand.found), Limits(errand.limits.stock, 10**9), 10**9, **rules):
                errand.unsure = True
                say(context, '部分密函的持有数未能读取，无法确定是否需要购买，未购买')
            else:
                say(context, '没有需要购买的密函')
        else:
            publish(store)
        return True


def unread(found):
    """没有读出持有数的，当作一张都没有。"""
    return {
        section: {name: item | {'letters': 0} for name, item in items.items() if item['letters'] is None}
        for section, items in found.items()
    }


def summary(errand):
    parts = []
    for section, items in errand.found.items():
        open_ones = [i for i in items.values() if not i['finished']]
        unread = sum(i['letters'] is None for i in open_ones)
        new = sum(i['owned'] is False for i in open_ones)
        text = f'{LABELS[section]}未满级 {len(open_ones)} 个，其中未拥有 {new} 个'
        if len(items) > len(open_ones):
            text += f'，已满级 {len(items) - len(open_ones)} 个'
        parts.append(text + (f'（{unread} 个的持有数未读出）' if unread else ''))
    if errand.clues is not None:
        parts.append(f'委托密函线索约 {errand.clues} 个')
    return '；'.join(parts)


class LetterBought(CustomAction):
    """买好一种，持有数已核对。"""

    @reported
    def run(self, context, argv):
        section, name, count, held = desk.job.bought[-1]
        desk.store.bought(section, name, count, count * L.PRICE, held, desk.job.clues)
        say(context, f'已购买「{name}」密函 {count} 张，现持有 {held} 张')
        return True


class LettersDone(CustomAction):
    """结束时说明结果。数字对不上时让任务失败。"""

    @reported
    def run(self, context, argv):
        errand, then = desk.job, desk.then
        desk.start(None)
        context.tasker.clear_cache()
        if errand.problem:
            raise Failed(f'{errand.problem}。任务已停止，请在游戏中确认')
        if then:
            then(context, errand)
            return True
        kinds = '、'.join(LABELS[section] for section in errand.found)
        for name in errand.unfound:
            say(context, f'在{kinds}密函中没有找到未满级的「{name}」，已跳过')
        for name, why in errand.skipped:
            say(context, f'「{name}」{why}')
        if errand.rehearsed:
            listed = '、'.join(f'{name} {count} 张' for _, name, count in errand.rehearsed)
            say(context, f'可以购买：{listed}，共需线索 {errand.spent} 个。当前执行方式为「只列出计划」，未购买')
        if errand.limits and errand.bought:
            say(context, f'密函购买完成，共 {sum(b[2] for b in errand.bought)} 张，使用线索 {errand.spent} 个，剩余约 {errand.clues} 个')
        elif errand.limits and (errand.rehearsed or errand.short or not errand.unsure):
            result(context, 'plan' if errand.rehearsed else 'short' if errand.short else 'nothing')
        return True
