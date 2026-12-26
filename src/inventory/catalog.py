"""游戏里所有东西的名称和图标名，用来改正读错的字、找到图标。catalog.json 由 tools/catalog.py 生成。"""

import json
import os
import re
from difflib import SequenceMatcher
from functools import lru_cache
from typing import NamedTuple

from src.inventory.letters import same
from src.inventory.match import core

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'catalog.json')
# 像到这个程度，并且比第二像的多出这么多，才算是读错了字
ALIKE, CLEAR = 0.6, 0.1
# 条目里有名称的部分
NAMED = ('wedges', 'roster', 'characters', 'weapons', 'weapon_recipes', 'material_recipes', 'bag')


@lru_cache(1)
def catalog():
    with open(FILE, encoding='utf-8') as f:
        return json.load(f)


@lru_cache(1)
def icons():
    """{(部分, 名称, 属性): 图标}。同名的魔之楔属性不同时图标也不同，别的部分属性是 None。"""
    found = {('wedges', name, element): icon for name, _, _, element, icon in catalog()['wedges']}
    return found | {(part, name, None): icon for part in ('weapons', 'characters', 'materials') for name, icon in catalog()[part]}


def icon(part, name, kind=None):
    return icons().get((part, name, element(kind)))


def element(kind):
    found = re.search('([光暗水火雷风])属性', kind or '')
    return found[1] if found else None


def corrected(data, shop=True):
    """名称改成图鉴里的写法。对不上的保持原样，可能是图鉴更新以后才有的。

    shop 为假时，密函商店里的名称不改，因为购买密函时要按商店的写法去找。
    """
    data = {**data, **{part: {**data[part]} for part in NAMED if (data.get(part) or {}).get('items')}}
    held = {part for part in NAMED if (data.get(part) or {}).get('items')}
    if 'wedges' in held:
        data['wedges']['items'] = wedges(data['wedges']['items'])
    part = lambda item: 'characters' if item['kind'] == '角色' else 'weapons'
    if 'roster' in held:
        items = data['roster']['items']
        right = {p: match([i['name'] for i in items if part(i) == p], known(p)) for p in ('characters', 'weapons')}
        data['roster']['items'] = [{**i, 'name': right[part(i)].get(i['name'], i['name'])} for i in items]
    for p in held & {'characters', 'weapons'} if shop else ():
        right = match(list(data[p]['items']), known(p))
        data[p]['items'] = {right.get(name, name): facts for name, facts in data[p]['items'].items()}
    return recipes(data, held)


@lru_cache(256)
def listed(name):
    """密函名称在图鉴里的写法，对不上时是 None。"""
    every = [*known('characters'), *known('weapons'), *dict.fromkeys(name for name, *_ in catalog()['wedges'])]
    return match([name], every).get(name)


def letter_among(name, wanted):
    """读到的密函名称是 wanted 里的第几个，都不是时返回 -1，认不出是什么时返回 None。

    魔之楔的名称常常只差一个字，所以两边先各自对上图鉴再比。图鉴里还没有的只能比像不像。
    """
    real = listed(name)
    for n, w in enumerate(wanted):
        if real == listed(w) if real else not listed(w) and same(name, w):
            return n
    return -1 if real else None


class Recipe(NamedTuple):
    """一次铸造 batch 个，costs 是 ((材料名称, 个数), ...)，顺序和游戏里的一样。"""

    batch: int
    minutes: int
    coins: int
    costs: tuple


@lru_cache(1)
def every_recipe():
    return {name: Recipe(*rest, tuple(map(tuple, costs))) for name, *rest, costs in catalog()['recipes']}


def recipe(name):
    return every_recipe().get(name)


@lru_cache(256)
def material(name):
    """材料名称在图鉴里的写法，对不上时是 None。"""
    return match([name], known('materials')).get(name)


@lru_cache(256)
def weapon(name):
    return match([name], known('weapons')).get(name)


def known(part):
    return [name for name, _ in catalog()[part]]


def wedges(items):
    """颜色、分类和属性都一样的才互相比。"""
    groups = {}
    for i in items:
        groups.setdefault((i['tab'], i['color'], element(i['kind'])), []).append(i['name'])
    right = {}
    for group, names in groups.items():
        right[group] = match(names, [name for name, *rest in catalog()['wedges'] if tuple(rest[:3]) == group])
    return [{**i, 'name': right[i['tab'], i['color'], element(i['kind'])].get(i['name'], i['name'])} for i in items]


def recipes(data, held):
    crafts = [p for p in ('weapon_recipes', 'material_recipes') if p in held]
    used = [c.get('name') for p in crafts for r in data[p]['items'] for c in r['costs']]
    made = [i['name'] for p in ('material_recipes', 'bag') if p in held for i in data[p]['items']]
    materials = match([*made, *used], known('materials'))
    for p in crafts:
        own = materials if p == 'material_recipes' else match([r['name'] for r in data[p]['items']], known('weapons'))
        data[p]['items'] = [
            {
                **r,
                'name': own.get(r['name'], r['name']),
                'costs': [{**c, 'name': materials.get(c['name'], c['name'])} if c.get('name') else c for c in r['costs']],
            }
            for r in data[p]['items']
        ]
    if 'bag' in held:
        data['bag']['items'] = [{**i, 'name': materials.get(i['name'], i['name'])} for i in data['bag']['items']]
    return data


def match(names, entries):
    """{读到的名称: 图鉴里的名称}。先配字都一样的，剩下的要两边都是最像的，而且图鉴里那一项还没有配上，才算读错了字。"""
    names = [n for n in dict.fromkeys(names) if n and core(n)]
    plain = {core(e): e for e in entries}
    found = {n: plain[core(n)] for n in names if core(n) in plain}
    for n in names:
        # 「嗅盐·一」的「·一」常常读不出来
        whole = plain.get(core(n) + '一')
        if n not in found and whole and not n.endswith('·') and whole not in found.values():
            found[n] = whole
    names, taken = [n for n in names if n not in found], {*found.values()}
    for n in names:
        best = clearest(n, entries)
        if best and best not in taken and clearest(best, names) == n:
            found[n] = best
    return found


def clearest(name, others):
    """最像的那一个。有两个差不多像的，就不知道是哪一个。"""
    ranked = sorted(((likeness(name, o), o) for o in others), reverse=True)[:2]
    if not ranked or ranked[0][0] < ALIKE or len(ranked) > 1 and ranked[0][0] - ranked[1][0] < CLEAR:
        return None
    return ranked[0][1]


def likeness(a, b):
    a, b = core(a), core(b)
    # 「黎瑟」和「黎瑟·浴火」是两个角色
    return 0 if a.startswith(b) or b.startswith(a) else SequenceMatcher(None, a, b).ratio()
