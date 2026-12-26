"""更新 src/inventory/catalog.json：游戏里所有魔之楔、武器、角色和铸造材料的名称和图标名，以及武器和材料的配方。

用法：python tools/catalog.py <DNA Builder 仓库的提交> <游戏版本>
数据来自 https://github.com/pa001024/dna-builder （MIT）。图标由 tools/icons.py 下载，不放进仓库。
"""

import argparse
import json
import re
import urllib.request
from pathlib import Path

RAW = 'https://raw.githubusercontent.com/pa001024/dna-builder/{commit}/packages/data/d/{kind}.data.ts'
OUT = Path(__file__).resolve().parent.parent / 'src' / 'inventory' / 'catalog.json'
TABS = {'角色': '角色', '近战': '近战武器', '远程': '远程武器', '同律近战': '近战同律武器', '同律远程': '远程同律武器'}
COST = re.compile(r'id: \d+,\s+n: "([^"]*)",\s+c: (\d+),')
FIELD = re.compile(r'^        ([\w一-鿿]+): (?:"((?:[^"\\]|\\.)*)"|(\d+)),?$', re.M)


def fetch(commit, kind):
    with urllib.request.urlopen(RAW.format(commit=commit, kind=kind), timeout=60) as r:
        text = r.read().decode('utf-8')
    return re.split(r'\n    \{\n', text[re.search(r'\w+\[\] = \[', text).end() :])[1:]


def number(version):
    return [int(n) for n in version.split('.')]


def fields(record):
    return {name: number or word for name, word, number in FIELD.findall(record)}


def recipe(record):
    """[名称, 一次做几个, 分钟, 铜币, [[材料, 个数], ...]]，材料的顺序和游戏里的一样。"""
    r = fields(record)
    return [r['n'], int(r['c']), int(r['d']), int(r['m']), [[name, int(count)] for name, count in COST.findall(record)]]


def main():
    args = argparse.ArgumentParser()
    args.add_argument('commit')
    args.add_argument('game', type=number, help='游戏版本，例如 1.8')
    args = args.parse_args()
    commit, version = args.commit, '.'.join(map(str, args.game))
    known = lambda r: number(r['版本']) <= args.game
    wedges, weapons, people, items = ([fields(r) for r in fetch(commit, k)] for k in ('mod', 'weapon', 'char', 'resource'))
    # 铸造用到的和铸造出来的材料
    crafted = set()
    drafts = fetch(commit, 'draft')
    for draft in drafts:
        crafted.update(re.findall(r'id: (\d+),\s+n: "[^"]*",\s+c: \d+,\s+t: "Resource"', draft))
        if fields(draft)['t'] == 'Resource':
            crafted.add(fields(draft)['p'])
    # 没有 s 的不在游戏的铸造列表里
    listed = [d for d in drafts if fields(d)['t'] in ('Resource', 'Weapon') and 's' in fields(d) and number(fields(d)['v']) <= args.game]
    parts = {
        'wedges': [
            [f'{w["系列"]}之{w["名称"]}', TABS[w['类型']], w['品质'], w.get('属性'), f'T_Mod_{w["icon"]}'] for w in wedges if known(w)
        ],
        'weapons': [[w['名称'], f'T_Head_{w["icon"]}'] for w in weapons if known(w)],
        'characters': [[p['名称'], f'T_Head_{p["icon"]}'] for p in people if known(p)],
        'materials': [[i['name'], i['icon']] for i in items if i['id'] in crafted],
        'recipes': [recipe(d) for d in listed],
    }
    lines = [
        f'"source": {json.dumps(f"https://github.com/pa001024/dna-builder/tree/{commit}")}',
        f'"commit": "{commit}"',
        f'"game": "{version}"',
    ]
    for name, rows in parts.items():
        rows = list(dict.fromkeys(json.dumps(row, ensure_ascii=False) for row in rows))
        print(name, len(rows))
        lines.append(f'"{name}": [\n' + ',\n'.join(rows) + '\n]')
    OUT.write_text('{\n' + ',\n'.join(lines) + '\n}\n', encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main()
