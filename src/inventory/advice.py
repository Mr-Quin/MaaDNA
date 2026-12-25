"""把 goals.py 的结果写成给用户看的几段话：[(标题, [一行文字])]。日志和持有清单页面用的是同一份。"""

from src.inventory import craft
from src.inventory import goals as G
from src.inventory.match import alike

DAY = 24 * 3600
WAYS = {'craft': '铸造', 'letters': '密函', 'nightbook': '夜航手册'}
# 一行里最多列出这么多个名称，一段最多这么多行
NAMES, LINES = 12, 8
# 每一部分由哪个任务读取
TASKS = {
    'roster': '更新角色和武器清单',
    'wedges': '更新魔之楔清单',
    'weapon_recipes': '更新铸造清单',
    'characters': '更新持有清单',
}


def advice(data, copies=1, now=None):
    wanted = G.goals(data, copies)
    parts = [
        ('可以铸造', [*craftable(wanted), *shared(data)]),
        ('夜航手册', [stage(s) for s in G.stages(data, copies)[:3]]),
        ('缺少材料', list(lacking(wanted))),
        ('需要密函', [*letters(wanted), *unsold(wanted)]),
        ('等级未读出', list(unknown(wanted))),
        ('清单需要更新', list(old(data, now))),
    ]
    return [(title, lines) for title, lines in parts if lines]


def names(goals):
    listed = list(dict.fromkeys(g['name'] or '未读出名称' for g in goals))
    return '、'.join(listed[:NAMES]) + (f' 等 {len(listed)} 种' if len(listed) > NAMES else '')


def way(goal, do):
    return next((w for w in goal['ways'] if w['do'] == do), None)


def craftable(goals):
    ready = [g for g in goals if (way(g, 'craft') or {}).get('ready')]
    for title, kind, owned in (
        ('未拥有的武器', 'weapon', False),
        ('未满级的武器', 'weapon', True),
        ('未持有的魔之楔', 'wedge', False),
        ('数量不足的魔之楔', 'wedge', True),
    ):
        if found := [g for g in ready if g['kind'] == kind and g['owned'] is owned and g['short'] is not None]:
            yield f'{title}：{names(found)}'


def shared(data):
    """每把单独看都够，但是一起铸造时材料不够分。铸造清单可能是旧的，已经拥有的不算。"""
    ready, _ = craft.unowned([arm['recipe'] for arm in G.arms_of(data) if arm['recipe'] and arm['owned'] is False])
    made, tight = craft.together(ready)
    if tight:
        yield f'未拥有的武器共用材料，现有数量最多可铸造其中 {made} 把（{"、".join(f"{name}持有 {have} 个，每把需要 {need} 个" for name, have, need in tight)}）'


def stage(found):
    where = f'「{found["enemy"]}」' if found['enemy'] else '任意关卡'
    return (
        f'{found["level"]} {where}，可能掉落 {len(found["wedges"])} 种所缺魔之楔：{names([{"name": colored(w)} for w in found["wedges"]])}'
    )


def colored(wedge):
    return f'{wedge["name"]}（{wedge["color"]}）'


def unfarmed(data, copies, wanted):
    """指定的名称里，夜航手册刷不到的那些为什么刷不到。清单里没有的不在这里。"""
    drops = [G.wedge_id(w) for s in G.stages(data, copies, wanted) for w in s['wedges']]
    goals = G.wedge_goals(data, copies)
    for name in wanted:
        ours = [g for g in goals if alike(g['name'], name)]
        if not ours:
            yield f'「{name}」的持有数已达到目标数量'
        found = {}
        for goal in ours:
            if G.wedge_id(goal) not in drops:
                found.setdefault((why(goal), goal['color']), []).append(goal)
        for (reason, color), same in found.items():
            title = f'「{same[0]["name"]}」（{color}）'
            if reason != 'elsewhere':
                yield f'{title}{reason}'
                continue
            ways = dict.fromkeys(WAYS.get(w['do']) or w['source'] for g in same for w in g['ways'])
            yield f'夜航手册关卡不掉落{title}' + (f'，获取途径：{"、".join(ways)}' if ways else '')


def why(goal):
    if goal['short'] is None:
        return f'的持有数读取失败，请重新运行「{TASKS["wedges"]}」'
    if (G.craftable(goal) or 0) >= goal['short']:
        return '可通过铸造补足，无需刷取'
    return 'elsewhere'


def lacking(goals):
    """离能铸造最近的未拥有武器。"""
    short = [(g, way(g, 'craft')) for g in goals if g['kind'] == 'weapon' and g['owned'] is False]
    short = [(g, w['lacking']) for g, w in short if w and w['ready'] is False and w['lacking']]
    for goal, missing in sorted(short, key=lambda s: len(s[1]))[:LINES]:
        yield f'{goal["name"]}：缺少{"、".join(material(m) for m in missing)}'


def material(missing):
    can = missing['craft'] and missing['craft']['ready']
    return f'{missing["name"] or "未读出名称的材料"} {missing["count"]} 个{"（可铸造）" if can else ""}'


def letters(goals):
    need = [(g, way(g, 'letters')) for g in goals if not (way(g, 'craft') or {}).get('ready')]
    need = [(g, w) for g, w in need if w and w['needs'] != 0 and g['short'] is not None]
    for title, kind in (('角色', 'character'), ('武器', 'weapon'), ('魔之楔', 'wedge')):
        ours = [(g, w) for g, w in need if g['kind'] == kind]
        if held := [g for g, w in ours if w['held']]:
            yield f'{title}，已持有密函：{names(held)}'
        if none := [g for g, w in ours if w['held'] == 0]:
            yield f'{title}，未持有密函：{names(none)}'


def unsold(goals):
    """委托密函商店没有出售密函的角色。商店里直接卖的思绪片段要用月石晶胚，不能推荐。"""
    if found := [g for g in goals if g['kind'] == 'character' and not g['ways']]:
        yield f'委托密函商店未出售密函的角色：{names(found)}'


def unknown(goals):
    for title, kind in (('角色', 'character'), ('武器', 'weapon')):
        if found := [g for g in goals if g['kind'] == kind and g['short'] is None]:
            yield f'{title}：{names(found)}'


def old(data, now):
    ages = G.stale(data, DAY, now, tuple(TASKS))
    never = [TASKS[s] for s, age in ages.items() if age is None]
    late = [TASKS[s] for s, age in ages.items() if age is not None]
    if never:
        yield f'尚未运行：{"、".join(never)}'
    for name, left in G.unfinished_reading(data).items():
        yield f'{TASKS[name]}：未读取{"、".join(left)}'
    if late:
        yield f'超过 24 小时未更新：{"、".join(late)}'
