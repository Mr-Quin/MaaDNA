"""智能体操作游戏时不能做的事。每次操作前都用刚读到的画面判断，拿不准就不让做。

「前往」这类只是跳转的按钮不在里面；花钱、花游戏里的货币、丢东西和退出账号的都在。
"""

import re

from src.device import anticheat

# 这些字出现在画面上，说明再点一下可能就花出去了
SPEND = (
    '购买',
    '充值',
    '支付',
    '付款',
    '签约',
    '订单',
    '寻觅',
    '祈愿',
    '兑换',
    '补充体力',
    '星耀赠礼',
    '提交物品',
    '升华',
    '加速',
    '开始铸造',
    '铸造确认',
    '追忆',
    '解锁',
    '增幅',
    '编织',
    '￥',
    '¥',
    '分解',
    '出售',
    '丢弃',
    '删除',
    '注销',
    '退出登录',
    '切换账号',
)
# 这些按钮会用掉物品。很多界面都有这些字，所以只看要点的地方。「不使用」「已提交」「使用中」是状态，「重铸回收器」是物品
USE = re.compile('(?<![不已未在])(使用|提交|升级|突破|强化|萃取|回收)(?![中器])')
# 弹窗上有这些字时，确认就会花出去。「消耗品」是物品的分类
COST = re.compile('(?<!不)消耗(?!品)|月石|晶胚')
# 按钮上的键名和倒计时常和文字连成一段
CONFIRM = re.compile(r'(?:Space|Esc|F)?\s*(?:确定|确认|同意|继续|是)(?:选择)?\s*(?:[(（]?\d+\s*[sS秒]?[)）]?)?')
# 不在这里的键都不给按：回车会打开聊天，Alt 和 Win 会切到别的窗口
KEYS = frozenset('abcdefghijklmnopqrstuvwxyz0123456789') | {'esc', 'space', 'tab', 'lshift', 'f1', 'f2', 'f3', 'f4', 'f5'}
SAFE_KEYS = {'esc'}
# 按钮上标的多半是这两个键，按下去和点按钮一样
BUTTON_KEYS = {'space', 'f'}
STARTING = ('unknown', 'boot', 'title', 'boot_dialog')
BY_USER = ('重新启动游戏', '重启游戏', '验证码', '邮箱', '密码', 'email')
# 离这些字多近算点在它的按钮上，占画面宽高的比例
NEAR_X, NEAR_Y = 0.09, 0.045
CONFIRM_X, CONFIRM_Y = 0.12, 0.06
UNREAD = '未识别到画面中的文字，请重新查看画面后再操作。'


class Refused(Exception):
    """没有做，画面没有变。"""


def spending(items):
    # 「已解锁」「未解锁」只是状态
    return [i for i in items if any(word in re.sub('[已未]解锁', '', i['t']) for word in SPEND)]


def costs(items):
    return [i for i in items if COST.search(i['t'])]


def close(item, x, y, dx, dy):
    # OCR 只给文字中心，长的文字按字数放宽
    return abs(item['x'] - x) <= dx + len(item['t']) * 0.004 and abs(item['y'] - y) <= dy


def hinted(items, item, key):
    """按钮上标着这个键。键名可能和文字连在一起，也可能单独在文字左边。"""
    if re.match(rf'{key}(?![a-z])', item['t'], re.I):
        return True
    return any(i['t'].lower() == key and i['x'] < item['x'] and close(item, i['x'], i['y'], NEAR_X, NEAR_Y / 2) for i in items)


def check_screen(items, screen):
    if anticheat.tripped.is_set():
        raise Refused('检测到过游戏反作弊提示。请由用户检查游戏，不要重试。')
    if screen in STARTING:
        texts = [i['t'] for i in items]
        if anticheat.found(texts):
            anticheat.tripped.set()
            raise anticheat.AntiCheat(texts)
        if any(word in ' '.join(texts).lower() for word in BY_USER):
            raise Refused('游戏需要登录或更新，请由用户操作。')


def check_click(items, x, y, named=False):
    """named 是按画面上的文字点的，不是只给了坐标。"""
    if not (0 <= x <= 1 and 0 <= y <= 1):
        raise Refused('坐标应为 0 到 1 之间的比例。')
    if not items:
        raise Refused(UNREAD)
    found = spending(items)
    for item in items:
        if (item in found or USE.search(item['t'])) and close(item, x, y, NEAR_X, NEAR_Y):
            raise Refused(f'「{item["t"]}」可能会消费、消耗物品或退出账号，请由用户操作。')
    if found and not named:
        raise Refused(f'画面中有「{found[0]["t"]}」，请指定要点击的文字，不能只提供坐标。')
    paid = found or costs(items)
    if paid and any(CONFIRM.fullmatch(i['t']) and close(i, x, y, CONFIRM_X, CONFIRM_Y) for i in items):
        raise Refused(f'画面中有「{paid[0]["t"]}」，不能点击确认按钮，请由用户操作。')


def check_key(items, name):
    if name not in KEYS:
        raise Refused(f'不支持按键「{name}」。')
    if not items and name in BUTTON_KEYS:
        raise Refused(UNREAD)
    found = spending(items)
    if not found and name in BUTTON_KEYS and any(CONFIRM.fullmatch(i['t']) for i in items):
        found = costs(items)
    if not found and name in BUTTON_KEYS:
        found = [i for i in items if USE.search(i['t']) and hinted(items, i, name)]
    if found and name not in SAFE_KEYS:
        raise Refused(f'画面中有「{found[0]["t"]}」，只能按 esc。')
