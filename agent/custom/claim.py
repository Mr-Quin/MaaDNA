"""领奖用的红点。

红点只有十来个像素，还要避开旁边写着「购买」「前往」的，内置的找色做不到这两点。
"""

import json
import re

import cv2
from maa.custom_action import CustomAction
from maa.custom_recognition import CustomRecognition

from custom.message import say
from device import Reader
from src.device import anticheat
from src.device.base import Screen
from src.run.marks import badges, nearest_text, red_dots

BANNED = ('前往', '购买', '解锁', '充值', '寻觅', '签约', '商店', '编织', '兑换', '赠礼', '升华天赋', '自选', '心意')
# 选中的那一行会变大，红点跟着挪
SAME_SPOT = 0.02
# 压在图上的小字原样认常常漏掉或认错，放大后再认
ZOOM = 3
COUNT = re.compile(r'[\d\s/]+')

# 这次任务里点过的位置：{节点名: [(x, y)]}，换任务时清空
tapped = {}
# 参数里写了 once 的节点点过的字，滚动以后也不清空
read = {}
# 最近一次点开的界面，和最后一次没能打开的界面。界面名是 TapDot 的参数 page
opening, missed = [None], []
current = [None]


def start_over(context):
    job = context.get_task_job().job_id
    if current[0] != job:
        current[0] = job
        tapped.clear()
        read.clear()
        missed.clear()


def known(text, names):
    """选中的那一行名字可能显示不全，比如「星耀纪念·I」只剩「星耀纪念」。"""
    return any(text in name or name in text for name in names)


class RedDot(CustomRecognition):
    """roi 里第一个还能点的红点，返回的框是该点的地方。

    参数：
      offset  红点在图标右上角，往里挪多少像素才点得到，默认 [-10, 9]
      times   同一个位置最多点几次，默认 2
      same    差多远（占画面的比例）以内算同一个位置，默认 0.02
      once    旁边是同样的字的只点一次，没有字的不点，用在会滚动的列表里
      badge   只要中间有白色「!」的
      need    要点的地方旁边得有的字，没有就不点；不写就不检查
    """

    def analyze(self, context, argv):
        if anticheat.tripped.is_set():
            return None
        start_over(context)
        want = json.loads(argv.custom_recognition_param or 'null') or {}
        dx, dy = want.get('offset', (-10, 9))
        h, w = argv.image.shape[:2]
        rx, ry, rw, rh = argv.roi
        region = (rx / w, ry / h, (rx + rw) / w, (ry + rh) / h)
        look = badges if want.get('badge') else red_dots
        dots = look(Screen(argv.image, []), region)
        before = tapped.get(argv.node_name, [])
        same = want.get('same', SAME_SPOT)
        for x, y in dots:
            if sum(abs(x - a) < same and abs(y - b) < same for a, b in before) >= want.get('times', 2):
                continue
            tx, ty = x + dx / w, y + dy / h
            beside, target = self.words(context, argv.image, x, y, tx, ty)
            if any(word in beside + target for word in BANNED):
                continue
            if want.get('need') and not any(word in target for word in want['need']):
                continue
            if want.get('once') and (not target or known(target, read.get(argv.node_name, ()))):
                continue
            return self.AnalyzeResult(box=(round(tx * w) - 2, round(ty * h) - 2, 4, 4), detail={'dot': [x, y], 'text': target})
        return None

    @staticmethod
    def words(context, image, *spots):
        """每个位置旁边最近的字。"""
        h, w = image.shape[:2]
        xs, ys = spots[::2], spots[1::2]
        x0, x1 = max(0, int((min(xs) - 0.16) * w)), min(w, int((max(xs) + 0.1) * w))
        y0, y1 = max(0, int((min(ys) - 0.06) * h)), min(h, int((max(ys) + 0.06) * h))
        crop = cv2.resize(image[y0:y1, x0:x1], None, fx=ZOOM, fy=ZOOM, interpolation=cv2.INTER_CUBIC)
        items = [dict(i, x=(x0 + i['x'] * (x1 - x0)) / w, y=(y0 + i['y'] * (y1 - y0)) / h) for i in Reader(context).read(crop, h)]
        scr = Screen(image, items)
        return [label(scr, x, y) for x, y in zip(xs, ys)]


def label(scr, x, y):
    """旁边最近的字。最近的是进度数字，例如「190/100」时，取同一行左边的名称。"""
    text = nearest_text(scr, x, y)
    if not COUNT.fullmatch(text):
        return text
    number = min((i for i in scr.items if i['t'] == text), key=lambda i: (i['x'] - x) ** 2 + (i['y'] - y) ** 2)
    names = [i for i in scr.items if i['x'] < number['x'] and abs(i['y'] - number['y']) < SAME_SPOT and not COUNT.fullmatch(i['t'])]
    return max(names, key=lambda i: i['x'])['t'] if names else text


class TapDot(CustomAction):
    """点红点并记一次。

    换到新的一页内容时，参数 forget 是可以重新点的红点节点，reset 是命中次数要重新数的节点，
    不然 max_hit 会被前一页用完。page 是点开的界面的名称。
    """

    def run(self, context, argv):
        want = json.loads(argv.custom_action_param or 'null') or {}
        found = argv.reco_detail.best_result.detail if argv.reco_detail and argv.reco_detail.best_result else None
        x, y, w, h = argv.box
        if page := want.get('page'):
            opening[0] = page
            if page in missed:
                missed.remove(page)
        if not context.tasker.controller.post_click(x + w // 2, y + h // 2).wait().succeeded:
            return False
        found = json.loads(found) if isinstance(found, str) else found
        if found:
            tapped.setdefault(argv.node_name, []).append(tuple(found['dot']))
            if found.get('text'):
                read.setdefault(argv.node_name, set()).add(found['text'])
        forget(want)
        for name in want.get('reset', ()):
            context.clear_hit_count(name)
        return True


class Forget(CustomAction):
    """页面滚动以后，同样的位置是别的东西，可以重新点。参数同 TapDot 的 forget。"""

    def run(self, context, argv):
        forget(json.loads(argv.custom_action_param))
        return True


class PageMissed(Forget):
    """记下没能打开的界面，参数同 Forget。再次点开时 TapDot 会去掉。"""

    def run(self, context, argv):
        missed.append(opening[0])
        return super().run(context, argv)


class ClaimDone(CustomAction):
    def run(self, context, argv):
        start_over(context)
        if missed:
            say(context, f'以下界面未能打开，请手动领取：{"、".join(missed)}。其他所选界面可领取的奖励均已领取')
        else:
            say(context, '已检查所选界面，可领取的奖励均已领取')
        return True


def forget(want):
    for name in want.get('forget', ()):
        tapped.pop(name, None)
