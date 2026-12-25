"""同一样东西在不同界面读出来的名称常有出入，这里把两份清单对应起来。"""

import re
import unicodedata
from collections import Counter
from functools import lru_cache

from src.inventory.craft import one_off
from src.inventory.letters import same
from src.nav.text_zh import han


@lru_cache(4096)
def core(name):
    """名称里读得稳的字。末尾常多读出一个字母，比如「金砂D」；数字要留着，「Ⅰ」和「Ⅱ」是两种东西。"""
    return re.sub('[^一-鿿0-9IVX]', '', unicodedata.normalize('NFKC', name))


def exact(a, b):
    return a == b


def alike(a, b):
    return core(a) == core(b) != ''


def near(a, b):
    """差一个字，或者一边是全名：「耶尔」在别处叫「耶尔与奥利弗」。"""
    if not han(a) or not han(b):
        return False
    return one_off(a, b) or same(a, b) or a.startswith(f'{b}与') or b.startswith(f'{a}与')


def pair(names, items, rules=(exact, alike, near)):
    """{名称: items 里的同一项}。像的先配，每一步都要两边各只有一个相像的；不知道是哪一项的是 None，没有的不在里面。"""
    found, left, unsure = {}, list(dict.fromkeys(n for n in names if n)), set()
    for rule in rules:
        hits = [(name, k) for name in left for k, item in enumerate(items) if rule(name, item['name'])]
        by_name, by_item = Counter(name for name, _ in hits), Counter(k for _, k in hits)
        sure = {name: k for name, k in hits if by_name[name] == by_item[k] == 1}
        found.update({name: items[k] for name, k in sure.items()})
        unsure = {*unsure, *by_name} - {*found}
        left = [name for name in left if name not in sure]
        items = [item for k, item in enumerate(items) if k not in sure.values()]
    return {**found, **dict.fromkeys(unsure)}
