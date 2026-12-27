"""把持有清单写成一个离线网页：有什么、缺什么、重复多少。只返回网页内容，不写文件。

数据格式见 store.py。没读出来的数显示「未读出」，不能当成 0。
"""

import time
from base64 import b64encode
from html import escape

from src.inventory.catalog import icon
from src.inventory.craft import lacking, unread
from src.inventory.goals import arms_of, read_at, still_wanted
from src.inventory.match import alike, exact, near, pair
from src.inventory.ranks import FULL, TOP

DAY = 24 * 3600
MAX_LEVEL = {'角色': 6, '武器': 5}
COLORS = '金紫蓝绿白'
TABS = {'people': '角色', 'weapons': '武器', 'wedges': '魔之楔', 'materials': '材料', 'recipes': '铸造'}
SUMMARY = '概览与建议'
UNREAD = '<span class="no">未读出</span>'
NONE = '<span class="dim">无</span>'
# 没有增幅的魔之楔，图标视图里不显示这一格
FLAT = '<span class="dim flat">无</span>'

HELD_STATES = [('owned', '已拥有'), ('lack', '未拥有')]
# 只在有这种项目时才列出来的筛选
UNREAD_STATE = ('unread', '未读出')


def page(data, now, goals=None, picture=lambda name: None):
    """data 是 inventory.json 的内容，now 是当前时间（秒）。goals 是 [(标题, [一行文字])]，有的话放在最前面的「建议」里。

    picture(图标名) 返回 WebP 图片的内容，没有的返回 None，页面上用名称的第一个字代替。
    """
    people, weapons = roster_rows(data, '角色'), roster_rows(data, '武器')
    wedges, materials, recipes = wedge_rows(data), material_rows(data), recipe_rows(data)
    stamp = lambda section, label: read_note(data, section, label, now)
    roster = stamp('roster', '角色与武器')
    panels = [
        panel('people', PEOPLE, people, [*HELD_STATES, ('growing', '未满级')], [roster, stamp('characters', '角色密函')]),
        panel(
            'weapons',
            WEAPONS,
            weapons,
            [*HELD_STATES, ('dup', '有重复'), ('growing', '未满级')],
            [roster, stamp('weapons', '武器密函'), stamp('weapon_recipes', '武器铸造')],
            '持有数来自铸造清单，包括正在使用的一把。「无配方」表示铸造清单中没有这把武器。',
        ),
        panel(
            'wedges',
            WEDGES,
            wedges,
            [*HELD_STATES, ('unseen', '未收集'), ('dup', '有重复'), ('growing', '增幅未满'), ('craft', '可铸造')],
            [stamp('wedges', '魔之楔'), stamp('wedge_ranks', '增幅')],
            '「曾收集」表示图鉴中已收集，但背包中没有。只有金色魔之楔可以升到 +10：+5 之后每级增幅一次，需要消耗同名魔之楔。「增幅」是已增幅的次数，同名的有多个时，取最高的一个。',
        ),
        panel(
            'materials',
            MATERIALS,
            materials,
            [*HELD_STATES, ('short', '不足')],
            [stamp('bag', '背包'), stamp('material_recipes', '材料铸造'), stamp('weapon_recipes', '武器铸造')],
            '「不足」表示持有数少于单次铸造所需。铸造清单只读取部分材料的名称，其余材料的铸造需要和获取途径显示为「未列出」。',
        ),
        panel(
            'recipes',
            RECIPES,
            recipes,
            [('craft', '可铸造'), ('short', '不可铸造'), *HELD_STATES],
            [stamp('weapon_recipes', '武器铸造'), stamp('material_recipes', '材料铸造')],
        ),
    ]
    drawn = sorted({r['icon'] for r in (*people, *weapons, *wedges, *materials, *recipes) if r['icon']})
    drawings = ''.join(drawing(name, picture(name)) for name in drawn)
    listed = {**TABS, 'summary': SUMMARY}
    tabs = ''.join(f'<button type="button" role="tab" id="tab-{k}" aria-controls="list-{k}">{name}</button>' for k, name in listed.items())
    latest = max((part['read_at'] for part in data.values() if isinstance(part, dict) and 'read_at' in part), default='')
    return f"""<!doctype html>
<html lang="zh-CN" data-read="{escape(str(latest))}">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>持有清单</title>
<style>{STYLE}{drawings}</style>
</head>
<body>
<header><h1>持有清单</h1><p class="dim">生成于 {clock(now)}</p></header>
<main>
<div class="bar"><div class="tabs" role="tablist" aria-label="分类">{tabs}</div>
<div class="choices" id="view" role="group" aria-label="显示方式" hidden><button type="button" value="grid">图标</button><button type="button" value="list">列表</button></div></div>
{''.join(panels)}<section class="panel" id="list-summary" role="tabpanel" aria-labelledby="tab-summary">
{advice(goals)}{overview(data, now, people, weapons, wedges, materials, recipes)}</section>
</main>
<div id="detail" popover tabindex="-1" autofocus role="dialog" aria-labelledby="detail-name"></div>
<script>{SCRIPT}</script>
</body>
</html>
"""


def clock(at):
    return time.strftime('%Y-%m-%d %H:%M', time.localtime(at))


def text(value):
    return UNREAD if value is None or value == '' else escape(str(value))


def section(data, name):
    return data.get(name) or {}


def newest(*readings):
    """[(读取时间, 值)] 里最近一次读出来的值。"""
    known = [(at or 0, value) for at, value in readings if value is not None]
    return max(known, key=lambda k: k[0])[1] if known else None


def read_note(data, name, label, now):
    """这部分的读取时间。网页可能过几天才打开，所以是否过期在打开时还会再算一次。"""
    at = section(data, name).get('read_at')
    if at is None:
        return f'<span class="stamp"><span>{label}</span> <strong class="tag">尚未读取</strong></span>'
    late = '' if now - at > DAY else ' hidden'
    return (
        f'<span class="stamp"><span>{label}</span> <time data-at="{escape(str(at))}">{clock(at)}</time>'
        f' <strong class="tag"{late}>已超过一天</strong></span>'
    )


def drawing(name, content):
    if not content:
        return ''
    return f'.{name}{{--art:url(data:image/webp;base64,{b64encode(content).decode()})}}.{name}::before{{content:none}}\n'


def row(states, cells, category=None, color=None, part=None, name=None, kind=None):
    """第一格是名称。part、name 和 kind 用来找图标。"""
    drawn = icon(part, name, kind)
    first = escape(name[0]) if name else ''
    quality = f' q{COLORS.index(color)}' if color and color in COLORS else ''
    pic = f'<span aria-hidden="true" class="pic{quality}{f" {drawn}" if drawn else ""}" data-t="{first}"></span>'
    cells = [f'<button type="button" class="item">{pic}<span>{cells[0]}</span></button>', *cells[1:]]
    marks = f' data-s="{" ".join(states)}"'
    marks += f' data-c="{escape(category)}"' if category else ''
    marks += f' data-h="{escape(color)}"' if color else ''
    return {'states': set(states), 'category': category, 'marks': marks, 'cells': cells, 'icon': drawn}


def held_states(held):
    if held is None:
        return ['unread']
    return ['owned', 'dup'] if held > 1 else ['owned'] if held else ['lack']


def status(owned):
    return UNREAD if owned is None else '已拥有' if owned else '<span class="dim">未拥有</span>'


def named(items):
    """{名称: 信息} 和 [{"name": 名称}] 都变成后一种，没读出名称的去掉。"""
    if isinstance(items, dict):
        items = [{**facts, 'name': name} for name, facts in items.items()]
    return [i for i in items or [] if i.get('name')]


# key 是窄屏时和名称放在一行的，tile 是图标下面显示的
PEOPLE = [('名称', 'name'), ('状态', 'key'), ('溯源', 'tell tile'), ('密函', 'tell')]
WEAPONS = [('名称', 'name'), ('类型', ''), ('状态', ''), ('持有数', 'key num tile'), ('熔炼', 'tell tile'), ('密函', 'tell')]


def roster_rows(data, kind):
    """角色或武器。roster 没读过时，只能列出密函商店和铸造清单里有的。"""
    roster, shop = section(data, 'roster'), section(data, 'characters' if kind == '角色' else 'weapons')
    forge = section(data, 'weapon_recipes') if kind == '武器' else {}
    offers, recipes = named(shop.get('items')), named(forge.get('items'))
    items = [i for i in roster.get('items') or [] if (i.get('kind') == '角色') == (kind == '角色')]
    if not items:
        paired = [r['name'] for r in pair([o['name'] for o in offers], recipes).values() if r]
        items = [{'name': o['name']} for o in offers] + [{'name': r['name']} for r in recipes if r['name'] not in paired]
    names = [i.get('name') for i in items]
    sold, made = pair(names, offers), pair(names, recipes)
    of = lambda found, name: found.get(name, {}) if name else None
    # 数过副本以后又升了级的，副本可能已经用掉了
    used = {arm['name'] for arm in arms_of(data) if arm['spare'] is None} if kind == '武器' else set()
    rows = []
    for i in items:
        name, listed = i.get('name'), read_at(data, 'roster', i.get('kind'))
        rows.append(roster_row(i, kind, of(sold, name), of(made, name), listed, shop, forge, name in used))
    return rows


def roster_row(item, kind, offer, recipe, listed, shop, forge, used):
    """offer 和 recipe 是 {} 时没有，是 None 时不知道是哪一项。listed 是这个分类的读取时间，used 是副本数已经过时。"""
    unlisted, unmade = offer == {} and 'read_at' in shop, recipe == {} and 'read_at' in forge
    offer, recipe = offer or {}, recipe or {}
    most, copies = MAX_LEVEL[kind], recipe.get('owned')
    made = None if copies is None else copies > 0
    owned = newest((listed, item.get('owned')), (shop.get('read_at'), offer.get('owned')), (forge.get('read_at'), made))
    reached = most if offer.get('finished') else offer.get('level')
    level = newest((listed, item.get('level')), (shop.get('read_at'), reached))
    # 几次读取之间得到或者分解过时，铸造清单里的旧数字和现在的状态对不上
    held = 0 if owned is False else copies if made == owned else None
    held = None if used and held and held > 1 else held
    uncounted = kind == '武器' and held is None and not unmade
    states = ['unread' if owned is None else 'owned' if owned else 'lack']
    states += ['dup'] if held is not None and held > 1 else []
    states += ['unread'] if owned is not None and not item.get('name') or owned and (level is None or uncounted) else []
    states += ['growing'] if owned and level is not None and level < most else []
    grown = NONE if owned is False else reached_of(level, most)
    letters = '<span class="dim">未列出</span>' if unlisted else text(offer.get('letters'))
    if offer.get('finished') and offer.get('letters') is None:
        letters = '<span class="dim">已满级</span>'
    if kind == '角色':
        return row(states, [text(item.get('name')), status(owned), grown, letters], part='characters', name=item.get('name'))
    count = '<span class="dim">无配方</span>' if held is None and unmade else copies_cell(held)
    cells = [text(item.get('name')), text(item.get('kind')), status(owned), count, grown, letters]
    return row(states, cells, item.get('kind'), part='weapons', name=item.get('name'))


def reached_of(level, most):
    dots = '' if level is None else f'<span class="dots" style="--n:{level};--of:{most}"></span>'
    return f'{text(level)}<span class="dim"> / {most}</span>{dots}'


def copies_cell(held):
    extra = f' <span class="more">重复 {held - 1}</span>' if held is not None and held > 1 else ''
    return f'<b>{text(held)}</b>{extra}'


WEDGES = [
    ('名称', 'name'),
    ('颜色', ''),
    ('类型', ''),
    ('词条', ''),
    ('持有数', 'key num tile'),
    ('增幅', 'tell tile'),
    ('可铸造', 'tell num'),
    ('获取途径', 'tell wide'),
]


def wedge_rows(data):
    rows, scanned = [], 'read_at' in section(data, 'wedge_ranks')
    for w in section(data, 'wedges').get('items') or []:
        held, craft, color = w.get('held'), w.get('craft'), w.get('color')
        states = held_states(held) + (['unseen'] if w.get('seen') is False else []) + (['craft'] if craft else [])
        states += ['unread'] if None in (w.get('name'), color, w.get('kind'), w.get('stat')) else []
        count = copies_cell(held)
        if held == 0 and w.get('seen'):
            count += ' <span class="more">曾收集</span>'
        swatch = f'<i class="c{COLORS.index(color)}"></i>{color}' if color and color in COLORS else text(color)
        # 只有持有的金色魔之楔有增幅
        ranks = color == '金' and held != 0
        rank = w.get('rank') if ranks else None
        states += ['growing'] if rank is not None and rank < TOP else ['unread'] if ranks and rank is None and scanned else []
        grown = reached_of(rank, TOP) if ranks else UNREAD if color is None and held != 0 else FLAT
        if rank is not None and held is not None and (short := still_wanted(FULL, rank) - held) > 0:
            grown += f' <span class="more">满级还缺 {short} 个</span>'
        made = NONE if craft is None and '铸造' not in (w.get('from') or []) else text(craft)
        states += ['unread'] if made == UNREAD else []
        cells = [text(w.get('name')), swatch, text(w.get('kind')), text(w.get('stat')), count, grown, made, sources(w)]
        rows.append(row(states, cells, w.get('tab'), color, 'wedges', w.get('name'), w.get('kind')))
    return rows


def sources(wedge):
    if wedge.get('from') is None:
        return UNREAD
    # 有这两种途径但没读出数字时，from 里只有「铸造」或「密函」
    found = [escape(str(s)) for s in wedge['from'] if s not in ('铸造', '密函')]
    if wedge.get('craft') is not None or '铸造' in wedge['from']:
        found.insert(0, '铸造')
    if wedge.get('letters') is not None or '密函' in wedge['from']:
        found.append(f'委托密函（持有 {text(wedge.get("letters"))}）')
    return '、'.join(found) or NONE


MATERIALS = [
    ('名称', 'name'),
    ('分类', ''),
    ('持有数', 'key num tile'),
    ('铸造需要', 'tell'),
    ('铸造', ''),
    ('获取途径', 'tell wide'),
]


def material_rows(data):
    """背包里的，加上铸造清单里提到的。很多材料的名称本来就只差一个字，所以差一个字的不能当成同一种。"""
    bag, forge = section(data, 'bag'), section(data, 'material_recipes')
    items = list(bag.get('items') or [])
    recipes = pair([i.get('name') for i in items], named(forge.get('items')), (exact, alike))
    rows = {r['name']: name for name, r in recipes.items() if r}
    recipes.update({r['name']: r for r in named(forge.get('items')) if r['name'] not in rows})
    rows.update({name: name for name in [*recipes, *(i['name'] for i in named(items))]})
    costs = {}
    for part in ('weapon_recipes', 'material_recipes'):
        at = section(data, part).get('read_at')
        for cost in (c for r in section(data, part).get('items') or [] for c in named(r['costs'])):
            name = rows.setdefault(cost['name'], row_of(cost['name'], rows))
            costs.setdefault(name, []).append((at, cost))
    listed = {i.get('name') for i in items}
    # 背包里还没对上的，可能就是名称读错了的那一种
    loose = [n for n in listed if not n or not recipes.get(n) and n not in costs]
    for name in dict.fromkeys(rows.values()):
        if name not in listed:
            gone = 'read_at' in bag and all(n and not near(n, name) for n in loose)
            items.append({'name': name, 'count': 0 if gone else None, 'gone': gone})
    return [material_row(i, bag, recipes.get(i.get('name'), {}), costs.get(i.get('name'), []), forge) for i in items]


def row_of(name, rows):
    """铸造需要的材料是哪一行的。rows 是 {读到的名称: 那一行的名称}。"""
    found = {row for known, row in rows.items() if alike(known, name)}
    return found.pop() if len(found) == 1 else name


def material_row(item, bag, recipe, costs, forge):
    """recipe 是 {} 时没有配方，是 None 时不知道是哪一个。"""
    made = '<span class="dim">无配方</span>' if recipe == {} and 'read_at' in forge else ready_text(recipe or {})
    seen = [(at, c['have']) for at, c in costs]
    held = newest((bag.get('read_at'), item.get('count')), (forge.get('read_at'), (recipe or {}).get('owned')), *seen)
    need = max((c['need'] for _, c in costs if c['need'] is not None), default=None)
    short = None if None in (held, need) else max(0, need - held)
    places = list(dict.fromkeys(place for _, c in costs for place in c.get('from') or []))
    if costs and short is None:
        needs = UNREAD
    elif costs:
        needs = f'单次 {need}，{f"还差 {short}" if short else "足够"}'
    else:
        needs = '<span class="dim">未列出</span>'
    cells = [
        text(item.get('name')),
        '<span class="dim">不在背包</span>' if item.get('gone') and not held else text(item.get('tab')),
        f'<b>{text(held)}</b>',
        needs,
        made,
        '、'.join(map(escape, places)) or '<span class="dim">未列出</span>',
    ]
    states = [s for s in held_states(held) if s != 'dup'] + (['short'] if short else [])
    return row(states, cells, item.get('tab'), part='materials', name=item.get('name'))


RECIPES = [('名称', 'name'), ('分类', ''), ('已拥有', 'tell num'), ('设计稿', 'tell num'), ('状态', 'key tile'), ('还差', 'tell wide')]


def ready_text(recipe):
    if recipe.get('making'):
        return '正在铸造或待领取'
    return UNREAD if recipe.get('ready') is None else '可铸造' if recipe['ready'] else '<span class="dim">不可铸造</span>'


def recipe_rows(data):
    rows = []
    for name, category in (('weapon_recipes', '武器'), ('material_recipes', '材料')):
        for r in section(data, name).get('items') or []:
            states = [s for s in held_states(r['owned']) if s != 'dup']
            states += [] if r.get('making') else ['unread' if r['ready'] is None else 'craft' if r['ready'] else 'short']
            plans = '无限' if r['plans'] == 'unlimited' else text(r['plans'])
            cells = [text(r['name']), category, text(r['owned']), plans, ready_text(r), missing(r, category)]
            rows.append(row(states, cells, category, part='weapons' if category == '武器' else 'materials', name=r['name']))
    return rows


def missing(recipe, category):
    """还差什么。材料的配方里需要一个的不是专用部件，只是没有读名称。"""
    if unread(recipe):
        return UNREAD
    places = {c['name']: c.get('from') or [] for c in named(recipe['costs'])}
    lines = []
    for name, count in lacking(recipe):
        name = '未识别的材料' if name == '专用部件' and category == '材料' else name
        where = f'<span class="dim">（{escape("、".join(places[name]))}）</span>' if places.get(name) else ''
        lines.append(f'{escape(name)} {count}{where}')
    if not lines:
        # 铜币不够时也不能铸造，而清单里没有持有的铜币数
        return '<span class="dim">材料足够，铜币可能不足</span>' if recipe['ready'] is False else NONE
    return '；'.join(lines)


def panel(key, columns, rows, states, stamps, note=''):
    """一个分类：筛选、搜索和表格。"""
    name = TABS[key]
    states = [('', '全部'), *states, *([UNREAD_STATE] if any('unread' in r['states'] for r in rows) else [])]
    groups = [('s', '状态', states)]
    categories = list(dict.fromkeys(r['category'] for r in rows if r['category']))
    if len(categories) > 1:
        groups.append(('c', '分类', [('', '全部'), *((c, c) for c in categories)]))
    if key == 'wedges':
        groups.append(('h', '颜色', [('', '全部'), *((c, c) for c in COLORS)]))
    top = f'<h2>{name}</h2><p class="stamps">{"".join(stamps)}</p>' + (f'<p class="dim">{note}</p>' if note else '')
    start = f'<section class="panel" id="list-{key}" role="tabpanel" aria-labelledby="tab-{key}">{top}'
    if not rows:
        return f'{start}<p class="empty">没有可显示的内容。</p></section>\n'
    head = ''.join(f'<th scope="col" class="{css}">{title}</th>' for title, css in columns)
    body = '\n'.join(f'<tr{r["marks"]}>{cells(columns, r["cells"])}</tr>' for r in rows)
    return f"""{start}
<div class="filters">
<input type="search" placeholder="搜索" aria-label="搜索{name}" autocomplete="off">
{''.join(choices(*g) for g in groups)}
</div>
<p class="count dim" role="status">共 {len(rows)} 项</p>
<table class="list {key}"><thead><tr>{head}</tr></thead><tbody>
{body}
</tbody></table>
<p class="empty" hidden>没有符合条件的项目。</p></section>
"""


def cells(columns, values):
    marks = [f'class="{css}"' + ('' if 'name' in css or 'key' in css else f' data-l="{title}"') for title, css in columns]
    return ''.join(f'<td {mark}>{value}</td>' for mark, value in zip(marks, values))


def choices(group, label, options):
    buttons = ''.join(
        f'<button type="button" value="{escape(value)}" aria-pressed="{"false" if value else "true"}">{escape(name)}</button>'
        for value, name in options
    )
    return f'<div class="choices" role="group" aria-label="{label}" data-g="{group}"><span class="dim">{label}</span>{buttons}</div>'


def advice(goals):
    if not goals:
        return ''
    parts = ''.join(f'<h3>{escape(head)}</h3><ul>{"".join(f"<li>{escape(line)}</li>" for line in lines)}</ul>' for head, lines in goals)
    return f'<details class="advice" open><summary>建议</summary>{parts}</details>\n'


def overview(data, now, people, weapons, wedges, materials, recipes):
    stamp = lambda name, label: read_note(data, name, label, now)
    totals = section(data, 'roster').get('totals') or {}
    kinds = [('角色', people), *((k, [r for r in weapons if r['category'] == k]) for k in ('近战武器', '远程武器'))]
    roster = [total_line(k, totals.get(k), rows) for k, rows in kinds]
    found = section(data, 'wedges').get('totals') or {}
    tabs = list(dict.fromkeys([*found, *(r['category'] for r in wedges if r['category'])]))
    collected = [total_line(t, found.get(t), [r for r in wedges if r['category'] == t], '未收集') for t in tabs]
    rest = []
    if 'read_at' in section(data, 'bag'):
        rest.append(('背包物品', f'<b>{len(section(data, "bag").get("items") or [])}</b> 种', count(materials, 'short', '材料不足')))
    for name, label in (('weapon_recipes', '武器'), ('material_recipes', '材料')):
        if 'read_at' in section(data, name):
            rows = [r for r in recipes if r['category'] == label]
            rest.append((f'{label}铸造', f'<b>{len(having(rows, "craft"))}</b> / {len(rows)}', '可铸造'))
    if 'read_at' in section(data, 'clues'):
        rest.append(('密函线索', f'至少 <b>{text(section(data, "clues").get("at_least"))}</b>', ''))
    return (
        '<section class="overview"><h2 class="off">概览</h2>'
        + ''.join(
            [
                card('角色与武器', '已拥有 / 总数', [stamp('roster', '读取时间')], roster if 'read_at' in section(data, 'roster') else []),
                card('魔之楔', '已收集 / 总数', [stamp('wedges', '读取时间')], collected),
                card(
                    '材料与铸造',
                    '数量',
                    [
                        stamp('bag', '背包'),
                        stamp('weapon_recipes', '武器铸造'),
                        stamp('material_recipes', '材料铸造'),
                        stamp('clues', '密函线索'),
                    ],
                    rest,
                ),
            ]
        )
        + '</section>'
    )


def having(rows, state):
    return [r for r in rows if state in r['states']]


def count(rows, state, label):
    found = len(having(rows, state))
    return f'{label} {found}' if found else ''


def total_line(label, numbers, rows, lack='未拥有'):
    have, total = numbers or (None, None)
    known = have is not None and total is not None
    details = [f'{lack} {total - have}' if known and total > have else '', count(rows, 'dup', '有重复'), count(rows, 'unread', '未读出')]
    return escape(label), f'<b>{text(have)}</b> / {text(total)}', '，'.join(f'<span>{d}</span>' for d in details if d)


def card(title, heading, stamps, lines):
    body = ''.join(
        f'<tr><th scope="row">{label}</th><td class="num">{value}</td><td class="dim">{more}</td></tr>' for label, value, more in lines
    )
    head = f'<thead class="off"><tr><th scope="col">类别</th><th scope="col">{heading}</th><th scope="col">说明</th></tr></thead>'
    table = f'<table>{head}<tbody>{body}</tbody></table>' if lines else '<p class="dim">没有可显示的内容。</p>'
    return f'<div class="card"><h3>{title}<span class="dim">{heading}</span></h3>{table}<p class="stamps">{"".join(stamps)}</p></div>'


STYLE = """
:root{color-scheme:light dark;--bg:light-dark(#fafbfa,#1b1f1f);--card:light-dark(#fff,#242929);--ink:light-dark(#1a1e1e,#eceeef)
;--dim:light-dark(#5a6363,#a2acac);--line:light-dark(#dde1e0,#343b3b);--accent:light-dark(#166e69,#5fc9bf);--on:light-dark(#fff,#0b2422)}
[data-app]{scrollbar-width:thin}[data-app] header,[data-app] .panel>h2{display:none}[data-app] main{padding:6px 24px 48px;margin:0}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.6 system-ui,"Microsoft YaHei","PingFang SC",sans-serif}
header,main{max-width:1240px;margin:0 auto;padding:0 20px}
header{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 16px;padding-top:24px}
main{padding-bottom:64px}
h1,h2,h3,p,ul{margin:0}
h1{font-size:22px}h2{font-size:17px}h3{font-size:15px}
.dim,.more{color:var(--dim)}.more{font-size:12px;font-weight:400}
.no{color:var(--dim);font-style:normal;border-bottom:1px dashed var(--dim);font-weight:400}
.off{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
.advice,.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 16px}
.advice{margin-top:16px}.advice summary{font-size:17px;font-weight:600;cursor:pointer}.advice h3{margin-top:10px}.advice ul{padding-left:20px}
.overview{position:relative;display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px;margin:16px 0 24px}
.card{position:relative;display:flex;flex-direction:column;gap:8px}
.card h3{display:flex;justify-content:space-between;align-items:baseline}.card h3 .dim{font-size:12px;font-weight:400}
.card table{width:100%;border-collapse:collapse}.card tbody th{text-align:left;font-weight:400}
.card tbody :is(th,td){padding:3px 0}.card tbody :is(th,.num){white-space:nowrap}.card tbody td:last-child{padding-left:12px}.card tbody td:last-child span{white-space:nowrap}.card tbody td:last-child{text-align:right;font-size:12px}
.card .stamps{margin-top:auto;padding-top:8px;border-top:1px solid var(--line)}
.num{text-align:right;font-variant-numeric:tabular-nums}
.stamps{display:flex;flex-wrap:wrap;gap:2px 16px;font-size:12px;color:var(--dim)}
.stamp{white-space:nowrap}.stamp time{font-variant-numeric:tabular-nums}
.tag{color:var(--ink);border:1px solid var(--dim);border-radius:4px;padding:0 5px;font-weight:600}
button,input{font:inherit;color:inherit}
button{cursor:pointer;background:none;border:1px solid transparent;border-radius:6px;padding:3px 10px;min-height:32px}
button:hover{border-color:var(--dim)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.bar{display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px 16px;border-bottom:1px solid var(--line);margin-bottom:16px}
.tabs{display:flex;gap:4px}
.tabs button{font-size:15px;padding:8px 14px;border:0;border-bottom:3px solid transparent;border-radius:6px 6px 0 0;white-space:nowrap}
.tabs button:hover{color:var(--accent)}
.tabs [aria-selected=true]{color:var(--accent);border-bottom-color:var(--accent);font-weight:600}
.panel{margin-bottom:40px}.panel>h2{margin-bottom:4px}
.filters{display:flex;flex-wrap:wrap;align-items:center;gap:8px 20px;margin:12px 0 8px}
.filters input{background:var(--card);border:1px solid var(--dim);border-radius:6px;padding:4px 10px;min-height:34px;width:240px}
.choices{display:flex;flex-wrap:wrap;align-items:center;gap:4px}.choices>span{margin-right:4px}
.choices [aria-pressed=true]{background:var(--accent);color:var(--on)}
.count{font-size:12px;margin-bottom:4px}
.list{width:100%;border-collapse:collapse;background:var(--card);table-layout:fixed}
.list :is(th,td){padding:7px 10px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
.list .num{text-align:right}
.list th{position:sticky;top:0;z-index:1;background:var(--card);font-weight:600;color:var(--dim);box-shadow:0 1px var(--line)}
.list .name{font-weight:600}.list .wide{width:32%}.list.materials .wide{width:34%}.list.recipes .wide{width:40%}
.list i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;border:1px solid var(--dim)}
.c0{background:#d9a520}.c1{background:#9259c4}.c2{background:#3c82d6}.c3{background:#45a05a}.c4{background:#f4f4f4}
.dots{display:none;height:4px;width:calc(var(--of)*9px - 3px);margin:4px auto 0;background:linear-gradient(90deg,var(--accent) calc(var(--n)*9px),var(--line) 0);mask:repeating-linear-gradient(90deg,#000 0 6px,#0000 6px 9px)}
.empty{padding:32px 0;text-align:center;color:var(--dim)}
.list .item{display:flex;align-items:center;gap:8px;width:100%;min-height:0;padding:0;border:0;font-weight:600;text-align:left}
.list .item>span:last-child{min-width:0}
.pic{--q:#7d8790;flex:none;display:grid;place-items:center;width:36px;height:36px;border-radius:6px;border:1px solid color-mix(in srgb,var(--q) 70%,transparent)
;background:var(--art,none) center/contain no-repeat,linear-gradient(#2b3138 25%,color-mix(in srgb,var(--q) 65%,#2b3138));color:#fff;font-weight:600}
.pic::before{content:attr(data-t)}
.q0{--q:#d9a520}.q1{--q:#9259c4}.q2{--q:#3c82d6}.q3{--q:#45a05a}.q4{--q:#c9ced2}
[data-s~=lack] .pic{filter:grayscale(1);opacity:.45}
#detail{width:min(420px,calc(100vw - 28px));padding:20px;background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:10px;box-shadow:0 12px 40px #0006}
#detail::backdrop{background:#0006}
#detail .head{display:flex;align-items:center;gap:14px;font-size:17px;font-weight:600}
#detail .pic{width:88px;height:88px;font-size:32px}
#detail dl{display:grid;grid-template-columns:auto 1fr;gap:6px 18px;margin:16px 0 0}#detail dt{color:var(--dim)}#detail dd{margin:0}
#detail i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;border:1px solid var(--dim)}
@media (min-width:721px){
.list th.name{width:20%}
.list.wedges th:nth-child(2){width:72px}.list.wedges th:nth-child(5){width:120px}.list.wedges th:nth-child(6),.list.wedges th:nth-child(7){width:76px}.list.wedges th:nth-child(3){width:64px}.list.wedges .wide{width:24%}
}
@media (max-width:720px){
header,main{padding-left:14px;padding-right:14px}
.tabs button{flex:1;padding:8px 2px}
.filters input{width:100%;font-size:16px}
.filters button{padding:3px 8px}
.list thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.list,.list tbody{display:block}
.list tr{display:flex;flex-wrap:wrap;gap:0 14px;padding:9px 12px;border-bottom:1px solid var(--line)}
.list td,.list .num{border:0;padding:0;text-align:left;color:var(--dim);width:auto}
.list tr::before{content:"";order:-1;flex:0 0 100%}
.list .name{order:-3;flex:1 1 55%;color:var(--ink)}
.list .key{order:-2;flex:0 0 auto;color:var(--ink);text-align:right}
.list td.wide{flex:1 1 100%;width:100%}
.list .tell::before,.list [data-l]:has(.no)::before{content:attr(data-l) " "}
}
@media screen{
[data-view=grid]{
.list{display:block;background:none}
.list thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.list tbody{display:grid;grid-template-columns:repeat(auto-fill,minmax(112px,1fr));gap:10px}
.list tr{position:relative;display:flex;flex-direction:column;padding:10px 6px 8px;background:var(--card);border:1px solid var(--line);border-radius:8px}
.list tr:hover{border-color:var(--accent)}
.list tr::before,.list td:not(.name,.tile),.list .tile .more,.list .tile::before{display:none}
.list td{order:0;flex:none;width:auto;padding:0;border:0;text-align:center;color:var(--ink)}
.list .item{flex-direction:column;gap:6px;font-size:13px;line-height:1.35;text-align:center}
.list .item::after{content:"";position:absolute;inset:0}
.list .item>span:last-child{min-height:2.7em}
.list .pic{width:72px;height:72px;font-size:26px}
.list .tile{margin-top:auto;font-size:13px}.list .dots{display:block}
:is(.weapons,.wedges) tr{display:grid;grid-template-columns:auto auto;justify-content:center;align-content:space-between;gap:0 8px}
:is(.weapons,.wedges) .name,.weapons [data-s~=lack] .key,.wedges tr:has(.flat) .key{grid-column:1/-1}
:is(.weapons,.wedges) .key{order:1}:is(.weapons,.wedges) .key:has(b)::before{display:inline;content:"共 "}:is(.weapons,.wedges) .key,:is(.weapons,.wedges) .key b{color:var(--dim);font-weight:400}
.weapons [data-s~=lack] .tell,.wedges .tile:has(.flat){display:none}
}
}
@media print{.bar,.filters,.pic{display:none}.panel{display:block!important}}
"""

SCRIPT = """
for (const t of document.querySelectorAll('time[data-at]'))
  if (Date.now() / 1000 - t.dataset.at > 86400) t.nextElementSibling.hidden = false;

const tabs = [...document.querySelectorAll('[role=tab]')];
const show = (tab) => {
  for (const t of tabs) {
    t.setAttribute('aria-selected', t === tab);
    t.tabIndex = t === tab ? 0 : -1;
    document.getElementById(t.getAttribute('aria-controls')).hidden = t !== tab;
  }
};
// 应用在任务结束后会重新载入页面，window.name 在同一个框架里会留下来，用它回到原来的位置
const app = 'app' in document.documentElement.dataset;
const kept = (() => { try { return app && JSON.parse(name) || {}; } catch { return {}; } })();
const go = (tab) => {
  show(tab);
  // 在应用里显示时没有自己的地址
  if (!app) history.replaceState(null, '', '#' + tab.id.slice(4));
};
tabs.forEach((tab, n) => {
  tab.onclick = () => go(tab);
  tab.onkeydown = (e) => {
    const to = {ArrowRight: n + 1, ArrowLeft: n - 1, Home: 0, End: -1}[e.key];
    if (to === undefined) return;
    e.preventDefault();
    const next = tabs.at(to % tabs.length);
    next.focus();
    go(next);
  };
});
show(tabs.find((t) => t.id === kept.tab || '#' + t.id.slice(4) === location.hash) || tabs[0]);

const view = document.getElementById('view');
const look = (as) => {
  document.body.dataset.view = as;
  for (const b of view.children) b.setAttribute('aria-pressed', b.value === as);
};
view.onclick = (e) => e.target.value && look(e.target.value);
view.hidden = false;
look(kept.view || 'grid');

const detail = document.getElementById('detail');
const make = (tag, nodes, set) => {
  const el = Object.assign(document.createElement(tag), set);
  el.append(...nodes);
  return el;
};
const copy = (el) => [...el.cloneNode(true).childNodes];
document.querySelector('main').addEventListener('click', (e) => {
  const item = e.target.closest('.item');
  if (!item) return;
  const cells = [...item.closest('tr').cells].slice(1);
  const heads = [...item.closest('table').tHead.rows[0].cells].slice(1);
  const [pic, name] = copy(item);
  name.id = 'detail-name';
  detail.replaceChildren(
    make('div', [pic, name], {className: 'head'}),
    make('dl', cells.flatMap((c, n) => [make('dt', copy(heads[n])), make('dd', copy(c))])),
  );
  detail.showPopover();
});

const plain = (s) => s.normalize('NFKC').toLowerCase();
const states = {};
for (const panel of document.querySelectorAll('.panel')) {
  const search = panel.querySelector('input');
  if (!search) continue;
  const rows = [...panel.querySelectorAll('tbody tr')].map((el) => ({
    el, text: plain([...el.cells].map((c) => c.textContent).join(' ')),
    s: (el.dataset.s || '').split(' '), c: [el.dataset.c], h: [el.dataset.h],
  }));
  const picked = {};
  const apply = () => {
    const words = plain(search.value).split(/\\s+/).filter(Boolean);
    let left = 0;
    for (const r of rows) {
      const ok = Object.entries(picked).every(([g, v]) => !v || r[g].includes(v)) && words.every((w) => r.text.includes(w));
      r.el.hidden = !ok;
      left += ok;
    }
    panel.querySelector('.count').textContent = left === rows.length ? `共 ${left} 项` : `显示 ${left} / ${rows.length} 项`;
    panel.querySelector('.empty').hidden = left > 0;
    panel.querySelector('table').hidden = !left;
  };
  search.oninput = apply;
  for (const group of panel.querySelectorAll('[data-g]'))
    group.onclick = (e) => {
      const button = e.target.closest('button');
      if (!button) return;
      for (const b of group.querySelectorAll('button')) b.setAttribute('aria-pressed', b === button);
      picked[group.dataset.g] = button.value;
      apply();
    };
  const before = kept.panels?.[panel.id];
  if (before) {
    search.value = before.search;
    for (const group of panel.querySelectorAll('[data-g]'))
      [...group.querySelectorAll('button')].find((b) => b.value && b.value === before.picked[group.dataset.g])?.click();
  }
  states[panel.id] = () => ({search: search.value, picked});
  apply();
}

if (app) {
  const keep = () => {
    name = JSON.stringify({
      tab: tabs.find((t) => t.tabIndex === 0).id, view: document.body.dataset.view, scroll: scrollY,
      panels: Object.fromEntries(Object.entries(states).map(([id, now]) => [id, now()])),
    });
  };
  scrollTo(0, kept.scroll || 0);
  addEventListener('click', () => setTimeout(keep));
  for (const change of ['input', 'keyup', 'scrollend']) addEventListener(change, keep);
}
"""
