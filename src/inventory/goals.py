"""按持有清单决定：还有什么没有完成、怎么获取、先刷夜航手册的哪个等级。只看数据，不碰画面。

结果都是能直接写成 JSON 的字典和列表。没读出来的数是 None，不能当成 0。

goals() 的每一项：
    kind    'character' | 'weapon' | 'wedge'
    name    名称。武器另有 kind_of（近战武器、远程武器）；魔之楔另有 tab、color、kind_of、stat、cap、seen，合起来才认得出是哪一个
    owned   现在有没有
    have, want, short    角色是溯源等级，武器是熔炼等级，魔之楔是个数
    usable, to_get       只有武器有：已有的副本现在能用掉几个；用完以后还要获取几把，没有的武器包括第一把。
                         副本数比等级读得早时可能已经用掉了，两个都是 None
    ways    获取方式，先做的在前。to_get 是 0，或者没有读到任何途径时为空

ways 的每一项按 do 区分：
    craft      ready 没读出来时是 None, count 现在能铸造几个（和别的配方共用的材料没有分开算）, lacking [{name, count, from, craft}]。lacking 里的 craft 是这种材料自己的铸造方式，只往下找一层
    letters    name 商店里的写法, held, sold 商店里有没有, needs 铸造下一把还差几样只有密函能给的东西
    nightbook  level 和任务选项的写法一样, enemy 没有写明时是 None
    shop, other    source 游戏里的写法
"""

import re
import time
import unicodedata
from collections import Counter

from src.inventory import craft
from src.inventory.match import alike, pair
from src.inventory.ranks import COSTS
from src.inventory.roster import CHARACTERS, KINDS
from src.inventory.wedges import TABS
from src.nav.screens import LEVELS
from src.nav.text_zh import han

ARMS = tuple(kind for kind in KINDS if kind != CHARACTERS)
MAX_LEVEL = {'character': 6, 'weapon': 5}
COLORS = ('金', '紫', '蓝', '绿', '白')
WEDGE_ID = ('tab', 'name', 'color', 'kind_of', 'stat')
SECTIONS = ('roster', 'characters', 'weapons', 'weapon_recipes', 'material_recipes', 'wedges', 'bag', 'clues')

# 手册最后两页的关卡和敌人的等级对不上：Lv.75 的敌人有一半在 Lv.80 那一页，Lv.80 的也有在 Lv.75 那一页的
PAGES = {
    75: '侵蚀帝皇之仁 复仇灼心秽兽 侵蚀野蜂利刃 霜狱玩具家 侵蚀钢拳铁卫 守护失序的应天侍 侵蚀疾冲秽兽 侵蚀暴徒秽兽'
    ' 侵蚀魁蕊秽兽 侵蚀失序的应天侍 侵蚀芳烬秽兽 侵蚀萼蚀秽兽',
    80: '侵蚀精锐士官 猩红飘浮秽兽 掠影蒙恩的神甫 侵蚀爆炸狂 霜狱欺诈师 侵蚀红衫铁卫 复仇萼蚀秽兽 浴血失序的应天侍'
    ' 霜狱失序的应天侍 复仇芳烬秽兽 猩红萼蚀秽兽 复仇魁蕊秽兽 爆破失序的应天侍',
}
SHOPS = ('命运纺锤', '商店')
# 后面跟着敌人的名称时也要去得掉，四个字里会读错或者丢掉一个
BOOK = re.compile('^(?:.{2,3}册|夜航手?)')
# L 会读成 I、l 或 1，v 会读成 y，0 会读成 O，点会丢掉
LEVEL = re.compile(r'[LlI1|][VvYy][.,:·。]?([0-9Oo]{2,3})$')


def goals(data, copies=1):
    """没有完成的角色、武器和魔之楔。copies 是金色魔之楔要几个，其他颜色只要一个。

    不知道完成了没有的也在里面，short 是 None，排在同类的最后。
    """
    return character_goals(data) + weapon_goals(data) + wedge_goals(data, copies)


def farm(data, copies=1):
    """夜航手册各等级能掉落的没有完成的魔之楔，种类多的等级在前：[{level, count, wedges}]。

    wedges 的 craft 是现在能铸造几个，不能铸造的是 0，没读出来的是 None。只想刷铸造不了的可以按它去掉。
    """
    found = {}
    wanted = [(goal, [w for w in goal['ways'] if w['do'] == 'nightbook']) for goal in wedge_goals(data, copies)]
    spell = spelling(w for item in section(data, 'wedges').get('items') or [] for w in map(source, item['from'] or []))
    for goal, drops in wanted:
        if goal['short'] is None:
            continue
        for level in sorted({w['level'] for w in drops}):
            wedge = {key: goal[key] for key in (*WEDGE_ID, 'have', 'want', 'short')}
            wedge['enemies'] = sorted({spell[level, w['enemy']] for w in drops if w['level'] == level and w['enemy']})
            wedge['craft'] = craftable(goal)
            found.setdefault(level, []).append(wedge)
    ranked = [{'level': level, 'count': len(wedges), 'wedges': wedges} for level, wedges in found.items()]
    return sorted(ranked, key=lambda r: (-r['count'], -sum(w['color'] == '金' for w in r['wedges']), r['level']))


def craftable(goal):
    """现在能铸造几个。不能铸造的是 0，没读出来的是 None。"""
    return next((w['count'] for w in goal['ways'] if w['do'] == 'craft'), 0)


def wedge_id(wedge):
    return tuple(wedge[key] for key in WEDGE_ID)


def spelling(ways):
    """{(等级, 关卡名称): 这个名称最常见的写法}。同一个关卡写在很多魔之楔里，偶尔会读错一个字。"""
    seen = Counter((w['level'], w['enemy']) for w in ways if w['do'] == 'nightbook' and w['enemy'])
    spell, usual = {}, []
    for (level, enemy), _ in seen.most_common():
        same = (e for at, e in usual if at == level and (han(e) == han(enemy) or craft.one_off(e, enemy)))
        spell[level, enemy] = next(same, enemy)
        usual.append((level, spell[level, enemy]))
    return spell


def stages(data, copies=1, names=()):
    """夜航手册最值得刷的关卡，掉落种类多的在前：[{level, enemy, wedges}]，wedges 和 farm() 的一样。铸造就能补足的不算。

    names 不是空的时，只看叫这些名称的。

    enemy 是关卡的名称。只写了等级的掉落，这个等级的每个关卡都有；一个关卡名都没有写时 enemy 是 None，刷哪个都一样。
    """
    found = []
    for level in farm(data, copies):
        wedges = [w for w in level['wedges'] if (w['craft'] or 0) < w['short'] and (not names or any(alike(w['name'], n) for n in names))]
        for enemy in {e for w in wedges for e in w['enemies']} or {None}:
            dropped = [w for w in wedges if not w['enemies'] or enemy in w['enemies']]
            if dropped:
                found.append({'level': level['level'], 'enemy': enemy, 'wedges': dropped})
    return sorted(found, key=lambda s: (-len(s['wedges']), s['level'], s['enemy'] or ''))


def summary(data):
    """{'character' | 'weapon' | 'wedge': {owned, total, missing, duplicates, unread, complete, tabs} 或 None（没有读过）}。

    魔之楔的 owned 和游戏一样按收集过算，现在一个都没有的也算，goals() 里的 owned 是现在有没有。
    duplicates 是多出来的个数，不算第一个；unread 是没读出来或者已经过时的有几个，不是 0 时 duplicates 只是下限。
    读过铸造清单、里面却没有的武器，不知道有几把，也没有算进 unread：再读一遍也不会有。
    complete 为 False 时还有分类没有读过，不知道一共有多少，其他数也都是下限。
    """
    totals = section(data, 'roster').get('totals') or {}
    people, _ = people_of(data)
    wedges = section(data, 'wedges')
    seen = {}
    for item in wedges.get('items') or []:
        owned = holding(item) if item['seen'] is None else item['seen']
        spare = None if item['held'] is None else max(0, item['held'] - 1)
        seen.setdefault(item['tab'], []).append({'owned': owned, 'spare': spare, 'unread': None in (owned, spare)})
    known = parts(data, 'roster', 'kind')
    return {
        'character': count_up({CHARACTERS: people}, totals, known, (CHARACTERS,)),
        'weapon': count_up(by_kind(arms_of(data)), totals, known, ARMS),
        'wedge': count_up(seen, wedges.get('totals') or {}, parts(data, 'wedges', 'tab'), tuple(TABS)),
    }


def stale(data, age, now=None, sections=SECTIONS):
    """读取时间超过 age 秒的部分：{部分: 已经过了几秒}。没有读过或者不知道什么时候读的是 None。"""
    now = time.time() if now is None else now
    ages = {name: section(data, name).get('read_at') for name in sections}
    ages = {name: None if at is None else round(now - at) for name, at in ages.items()}
    return {name: past for name, past in ages.items() if past is None or past > age}


def source(text):
    """魔之楔的一条获取途径。游戏里的「浴血 精锐士官 Lv.70」读出来常常没有空格，「Lv」也会读成「LV」。"""
    plain = ''.join(unicodedata.normalize('NFKC', text).split())
    level = LEVEL.search(plain)
    where = (plain[: level.start()] if level else plain).strip('·.,:-')
    enemy = BOOK.sub('', where)
    number = int(re.sub('[Oo]', '0', level[1])) if level else None
    # 手册里最低的一页还有更低等级的关卡
    number = LEVELS[0] if number and number < LEVELS[0] else number
    if number in PAGES:
        number = next((page for page, names in PAGES.items() if on_page(enemy, names.split())), number)
    if number in LEVELS and not re.search('委托|密函', where):
        return {'do': 'nightbook', 'level': f'Lv.{number}', 'enemy': enemy or None}
    return {'do': 'shop' if any(shop in where for shop in SHOPS) else 'other', 'source': text}


def on_page(enemy, names):
    return any(han(enemy) == name or craft.one_off(enemy, name) for name in names)


def section(data, name):
    return data.get(name) or {}


def unfinished_reading(data):
    """读过、但是还有分类没有读到的部分：{部分: [没读到的分类]}。"""
    wanted = {'roster': ('kind', KINDS), 'wedges': ('tab', TABS)}
    left = {name: [p for p in every if p not in parts(data, name, field)] for name, (field, every) in wanted.items() if data.get(name)}
    return {name: missing for name, missing in left.items() if missing}


def parts(data, name, field):
    """这一部分里读过的分类。每读完一个分类就会存一次，所以可能只有几个。"""
    found = section(data, name)
    return {*(found.get('read') or {}), *(found.get('totals') or {}), *(i[field] for i in found.get('items') or [])}


def read_at(data, name, part=None):
    found = section(data, name)
    return (found.get('read') or {}).get(part) or found.get('read_at') or 0


def roster(data, characters):
    return [i for i in section(data, 'roster').get('items') or [] if (i['kind'] == CHARACTERS) == characters]


def offers(data, name):
    """商店里有密函的角色或武器，写成和配方一样的列表。没有读过时是 None。"""
    items = section(data, name).get('items')
    return None if not items else [{'name': n, **facts} for n, facts in items.items()]


def names_of(rows):
    return [r['name'] for r in rows or []]


def merged(item, offer, most):
    """(有没有, 等级)。角色和武器界面、商店各读各的，先后不一定。拥有和等级都只增不减，以多的为准。"""
    offer = offer or {}
    if offer.get('finished'):
        return True, most
    owned = [facts.get('owned') for facts in (item, offer)]
    # 没有的写成 0 级，不能当成另一边没读出来的等级
    levels = [facts['level'] for facts in (item, offer) if facts.get('level') or facts.get('level') == 0 and facts.get('owned')]
    level = max(levels, default=None)
    if level or True in owned:
        return True, level
    return (False, 0) if False in owned else (None, level)


def letters(name, offer, rows, needs=None):
    """密函这条路。商店里没有这种密函时返回 None，没有读过商店或者名称对不准时 sold 是 None。"""
    if offer:
        return {'do': 'letters', 'name': offer['name'], 'held': offer['letters'], 'sold': True, 'needs': needs}
    if rows is not None and name and not any(craft.same(name, r['name']) for r in rows):
        return None
    return {'do': 'letters', 'name': name, 'held': None, 'sold': None, 'needs': needs}


def people_of(data):
    rows = offers(data, 'characters')
    items = roster(data, True) or [{'name': r['name']} for r in rows or []]
    people, sold = [], pair(names_of(items), rows or [])
    for item in items:
        offer = sold.get(item['name'])
        owned, level = merged(item, offer, MAX_LEVEL['character'])
        people.append({'name': item['name'], 'owned': owned, 'level': level, 'offer': offer, 'spare': 0, 'unread': owned is None})
    return people, rows


def character_goals(data):
    people, rows = people_of(data)
    found = []
    for p in people:
        goal = {'kind': 'character', 'name': p['name'], 'owned': p['owned'], **progress(p['level'], MAX_LEVEL['character'])}
        if goal['short'] != 0:
            way = letters(p['name'], p['offer'], rows)
            found.append({**goal, 'ways': [way] if way else []})
    return sorted(found, key=lambda g: (g['short'] is None, g['owned'] is not False, g['short'] or 0))


def arms_of(data):
    """每把武器的 {name, kind_of, owned, level, spare, unread, offer, recipe}。spare 是正在用的那把以外的副本。

    近战武器和远程武器没有都读过时，用铸造清单和商店里的补上，补上的不知道是哪一种。
    """
    rows, recipes = offers(data, 'weapons'), section(data, 'weapon_recipes').get('items') or []
    items = roster(data, False)
    if not parts(data, 'roster', 'kind').issuperset(ARMS):
        for more in (recipes, rows or []):
            listed = pair(names_of(more), [i for i in items if i['name']])
            items = items + [{'name': r['name']} for r in more if r['name'] not in listed]
    counted, arms = read_at(data, 'weapon_recipes'), []
    sold, made = pair(names_of(items), rows or []), pair(names_of(items), [r for r in recipes if r['name']])
    for item in items:
        kind = item.get('kind')
        listed = read_at(data, 'roster', kind) if kind else 0
        offer, recipe = sold.get(item['name']), made.get(item['name'])
        held = recipe['owned'] if recipe else None
        owned, level = merged(item, offer, MAX_LEVEL['weapon'])
        if owned is None and held is not None:
            owned, level = held > 0, level if held else 0
        # 读完角色和武器界面以后才铸造的
        if owned is False and held and counted > listed:
            owned = True
        spare = 0 if owned is False else None if held is None else max(0, held - 1)
        # 数副本以前没见过现在这个等级，副本可能已经用来升级了
        sightings = [(item, listed), (offer or {}, read_at(data, 'weapons'))]
        if spare and level is not None and min((at for facts, at in sightings if facts.get('level') == level), default=0) > counted:
            spare = None
        arm = {'name': item['name'], 'kind_of': kind, 'owned': owned, 'level': level, 'spare': spare}
        unread = owned is None or spare is None and not (recipes and item['name'] and item['name'] not in made)
        arms.append({**arm, 'unread': unread, 'offer': offer, 'recipe': recipe})
    return arms


def weapon_goals(data):
    rows, materials = offers(data, 'weapons'), section(data, 'material_recipes').get('items') or []
    found = []
    for arm in arms_of(data):
        goal = {'kind': 'weapon', **{k: arm[k] for k in ('name', 'kind_of', 'owned')}, **progress(arm['level'], MAX_LEVEL['weapon'])}
        if goal['short'] == 0:
            continue
        spare, short = arm['spare'], goal['short']
        goal['usable'] = spare if None in (spare, short) else min(spare, short)
        goal['to_get'] = None if None in (spare, short, arm['owned']) else max(0, short + (not arm['owned']) - spare)
        found.append({**goal, 'ways': [] if goal['to_get'] == 0 else weapon_ways(arm, rows, materials)})
    return sorted(found, key=weapon_order)


def weapon_order(goal):
    """没有的在前。其次是现在就能铸造的，再次是密函要补的东西少的。"""
    first = goal['ways'][0] if goal['ways'] else {}
    needs = next((w['needs'] for w in goal['ways'] if w['do'] == 'letters' and w['needs'] is not None), 99)
    return goal['owned'] is not False, goal['short'] is None, not first.get('ready'), needs, goal['short'] or 0


def weapon_ways(arm, rows, materials):
    recipe = arm['recipe']
    needs = craft.letters_left(recipe['name'], [recipe]) if recipe else None
    buy = letters(arm['name'], arm['offer'], rows, needs)
    # 没有专用部件的武器用的是活动材料，没有密函
    if recipe and not craft.parts(recipe) and not arm['offer']:
        buy = None
    make = craft_way(recipe, 1, materials) if recipe else None
    ways = [make, buy] if make and (make['ready'] or needs == 0) else [buy, make]
    return [w for w in ways if w]


def craft_way(recipe, count=1, materials=()):
    """铸造 count 个这种东西还差什么。材料在 materials 里有配方时，写明它自己能不能铸造。"""
    times = -(-count // (recipe['batch'] or 1))
    costs = [{**c, 'need': c['need'] and c['need'] * times} for c in recipe['costs']]
    missing = craft.lacking({**recipe, 'costs': costs})
    if missing is not None and recipe['plans'] != 'unlimited' and 0 < recipe['plans'] < times:
        missing = [('设计稿', times - recipe['plans']), *missing]
    ready = verdict(recipe['ready'], missing, times)
    return {
        'do': 'craft',
        'ready': ready,
        'count': makeable(recipe),
        'lacking': None if missing is None else [lack(name, n, costs, materials) for name, n in missing],
    }


def verdict(button, missing, times):
    """数字和铸造页的按钮对得上才算数。按钮只说明能不能铸造一次。"""
    if missing is None:
        return button if times == 1 or button is False else None
    if missing:
        return False if button is False or (button and times > 1) else None
    return button or None


def makeable(recipe):
    if recipe['ready'] is None or craft.unread(recipe):
        return 0 if recipe['ready'] is False else None
    limits = [c['have'] // c['need'] for c in recipe['costs']] + ([] if recipe['plans'] == 'unlimited' else [recipe['plans']])
    times = min(limits, default=0)
    return times * (recipe['batch'] or 1) if (times > 0) == recipe['ready'] else None


def lack(name, count, costs, materials):
    cost = next((c for c in costs if c.get('name') == name), {})
    # 「高级武器部件·枪身」和「中级武器部件·枪身」只差一个字，材料的名称不能用相近的代替
    recipe = next((r for r in materials if r['name'] and han(r['name']) == han(name)), None) if cost else None
    return {'name': name, 'count': count, 'from': cost.get('from') or [], 'craft': craft_way(recipe, count) if recipe else None}


def wedge_goals(data, copies=1):
    found = []
    for item in section(data, 'wedges').get('items') or []:
        # 颜色没读出来时不知道用不用得上更多，只要一个
        want = copies if item['color'] == '金' else 1
        count = progress(item['held'], still_wanted(want, item.get('rank')))
        if count['short'] == 0:
            continue
        goal = {'kind': 'wedge', **{k: item['kind' if k == 'kind_of' else k] for k in WEDGE_ID}, 'cap': item['cap'], 'seen': item['seen']}
        found.append({**goal, 'owned': holding(item), **count, 'ways': wedge_ways(item)})
    color = lambda g: COLORS.index(g['color']) if g['color'] in COLORS else len(COLORS)
    return sorted(found, key=lambda g: (g['short'] is None, g['owned'] is not False, color(g), g['short'] or 0))


def still_wanted(copies, rank):
    """增幅用掉的不在持有数里，所以增幅越高，要持有的越少。"""
    return max(1, copies - sum(COSTS[: rank or 0]))


def holding(item):
    return None if item['held'] is None else item['held'] > 0


def wedge_ways(item):
    ways, sources = [], item['from'] or []
    # 有这种途径但是没读出数字的，from 里只有途径的名称
    if item['craft'] is not None or '铸造' in sources:
        ready = None if item['craft'] is None else item['craft'] > 0
        ways.append({'do': 'craft', 'ready': ready, 'count': item['craft'], 'lacking': [] if ready else None})
    if item['letters'] is not None or '密函' in sources:
        ways.append({'do': 'letters', 'name': item['name'], 'held': item['letters'], 'sold': None, 'needs': None})
    for text in sources:
        if text in ('铸造', '密函'):
            continue
        way = source(text)
        if way not in ways:
            ways.append(way)
    named = {w['level'] for w in ways if w['do'] == 'nightbook' and w['enemy']}
    return sorted((w for w in ways if w['do'] != 'nightbook' or w['enemy'] or w['level'] not in named), key=way_order)


def way_order(way):
    """现在就能做的在前，刷得到的其次，还差东西的、没读出来的和靠运气的在后。"""
    if way['do'] == 'craft':
        return (0 if way['ready'] else 6), ''
    if way['do'] == 'letters':
        return (1 if way['held'] else 4), ''
    return {'nightbook': 2, 'shop': 5, 'other': 7}[way['do']], way.get('level') or ''


def progress(have, want):
    return {'have': have, 'want': want, 'short': None if have is None else max(0, want - have)}


def by_kind(arms):
    kinds = {}
    for arm in arms:
        kinds.setdefault(arm['kind_of'], []).append(arm)
    return kinds


def count_up(rows, totals, known, every):
    """rows 是 {分类: [{owned, spare, unread}]}，totals 是游戏里显示的 {分类: [已有, 全部]}，known 是读过的分类，every 是全部分类。"""
    shown = {tab: totals.get(tab) or (None, None) for tab in {**dict.fromkeys(every), **rows}}
    tabs = {tab: count_tab(rows.get(tab, []), numbers, tab in known) for tab, numbers in shown.items()}
    tabs = {tab: numbers for tab, numbers in tabs.items() if rows.get(tab) or numbers['total']}
    if not tabs:
        return None
    complete = known.issuperset(every)
    whole = {key: total(t[key] for t in tabs.values()) for key in ('owned', 'total', 'missing', 'duplicates', 'unread')}
    whole['total'] = whole['total'] if complete else None
    return {**whole, 'complete': complete, 'tabs': {tab: numbers for tab, numbers in tabs.items() if tab}}


def count_tab(rows, shown, complete):
    known = [r['owned'] for r in rows if r['owned'] is not None]
    spare = [r['spare'] for r in rows if r['spare'] is not None]
    owned, every = shown
    if owned is None and (len(known) == len(rows) or not complete):
        owned = sum(known)
    if every is None and complete:
        every = len(rows)
    missing = every - owned if None not in (owned, every) else None if complete else known.count(False)
    unread = sum(r['unread'] for r in rows)
    return {'owned': owned, 'total': every, 'missing': missing, 'duplicates': sum(spare) if spare else None, 'unread': unread}


def total(numbers):
    numbers = list(numbers)
    return None if None in numbers else sum(numbers)
