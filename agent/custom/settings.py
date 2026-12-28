"""读任务选项写进节点 attach 的设置。界面只标红不拦截，填错的数字也会传过来，在这里统一检查。"""

import re
from typing import NamedTuple

from src.run.job import Failed

UNLIMITED = '不限'
ROUNDS = '委托手册指定轮次'
# 填文字的输入框
WORDS = (ROUNDS, '名称', '通知地址')


class Number(NamedTuple):
    label: str
    low: int
    high: float
    kind: type = int
    may_be_unlimited: bool = False


NUMBERS = {
    '第几个': Number('「关卡序号」', 1, 99),
    '每局轮次': Number('「每局轮次」', 1, 99),
    '刷几次': Number('「局数」', 1, 999, may_be_unlimited=True),
    '最多局数': Number('「最多局数」', 1, 999),
    '局数': Number('「局数」', 1, 999, may_be_unlimited=True),
    '层数': Number('「层数」', 1, 999, may_be_unlimited=True),
    '次数': Number('「次数」', 1, 999),
    '向前移动秒数': Number('「移动时间（秒）」', 0, 99),
    '金色魔之楔': Number('「金色魔之楔」', 1, 10),
    '每种补到': Number('「每种补到（张）」', 1, 99),
    '最多使用线索': Number('「最多使用线索」', 1, 99999),
    '保留线索': Number('「保留线索」', 0, 99999),
    '最多铸造': Number('「最多铸造（把）」', 1, 99),
    '最多完成': Number('「最多完成（项）」', 1, 99),
    '重击长按时间': Number('「按住时间（秒）」', 0, 9.9, float),
}
for n in range(1, 5):
    NUMBERS[f'技能{n}_释放频率'] = Number(f'「自动技能 {n}」的「释放间隔（秒）」', 0, 999)
    NUMBERS[f'技能{n}_释放后等待'] = Number(f'「自动技能 {n}」的「释放后等待（秒）」', 0, 99.9, float)


def number(name, value):
    """不限时返回 0。"""
    want = NUMBERS[name]
    if want.may_be_unlimited and value == UNLIMITED:
        return 0
    try:
        found = want.kind(value)
    except ValueError:
        found = None
    if found is None or not want.low <= found <= want.high:
        what = '整数' if want.kind is int else '数字'
        raise Failed(f'{want.label}应为 {want.low} 到 {want.high} 的{what}，请修改设置后重试')
    return found


def checked(name, value):
    if name in NUMBERS:
        return number(name, value)
    if name == ROUNDS and not re.fullmatch(r'(\d+([、,， ]+\d+)*)?', value.strip()):
        raise Failed('委托手册的「轮次」应为用顿号隔开的数字，例如 3、5、8，请修改设置后重试')
    return value


def names_in(text):
    return list(dict.fromkeys(n for n in re.split(r'[、,，;；/\s]+', text) if n))


def attach(context, node):
    """节点 attach 里的设置，数字已经检查过。界面把清空的输入框传成空字符串，这时用资源里写的默认值。"""
    read = lambda source: dict((source.get_node_data(node) or {}).get('attach') or {})
    given = read(context)
    if '' in given.values():
        usual = read(context.tasker.resource)
        given = {k: usual.get(k, v) if v == '' else v for k, v in given.items()}
    return {k: checked(k, v) for k, v in given.items()}
