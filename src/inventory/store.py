"""持有清单文件。各部分分开记读取时间，只有从头到尾读完的部分才会替换旧的。

    {"version": 1,
     "characters": {"read_at": 秒, "items": {"煜明": {"finished": false, "owned": true, "level": 6, "letters": 0}}},
     "weapons": 同上, "clues": {"read_at": 秒, "at_least": 12340}, "bought": [...]}

"weapon_recipes" 和 "material_recipes" 是「铸造」页的配方，items 是列表：
    {"name": "薄暮契约", "batch": 1, "plans": 设计稿数量或 "unlimited", "owned": 0, "coins": 280000, "ready": 能不能铸造,
     "making": true（只有正在铸造或待领取的才写）, "costs": [{"have": 6, "need": 1, "name": 材料名称, "from": [获取途径]}]}，材料名称只有不够的才会读。

"wedge_ranks" 是金色魔之楔的增幅，按适用类型分组读，几个同名的里记最高的，rank 是亮了几个菱形：
    {"group": "雷", "name": "契约者之炽灼·昂扬", "color": "金", "kind": "角色，雷属性", "rank": 5}

finished 是已达到最终根源或五级熔炼。读不出来的是 null。没有列出的是商店里没有密函的。read_at 是从头到尾读完的时间。
"""

import json
import os
import time

VERSION = 1
KEEP_BOUGHT = 200
# 铸造页的分类对应的部分
RECIPES = {'武器': 'weapon_recipes', '材料': 'material_recipes'}


class Store:
    def __init__(self, path, now=time.time):
        self.path, self.now = path, now
        self.data = self.load()

    def load(self):
        try:
            with open(self.path, encoding='utf-8') as f:
                data = json.load(f)
        except FileNotFoundError:
            return {'version': VERSION}
        except ValueError:
            data = {}
        # 认不出的文件留着，清单重新读一遍就有
        if not isinstance(data, dict) or data.get('version') != VERSION:
            os.replace(self.path, self.path + '.old')
            return {'version': VERSION}
        return data

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path + '.new', 'w', encoding='utf-8') as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)
        os.replace(self.path + '.new', self.path)

    def put(self, section, **what):
        self.data[section] = {'read_at': round(self.now()), **what}
        self.save()

    def put_part(self, section, field, part, total, items):
        """换掉一个分类的内容，field 是条目里记着分类的那一项。read_at 是最早读的那个分类的时间，total 没有时是 None。"""
        old = self.data.get(section, {})
        read = {**old.get('read', {}), part: round(self.now())}
        rest = [i for i in old.get('items', []) if i[field] != part]
        totals = {'totals': {**old.get('totals', {}), part: list(total)}} if total else {}
        self.put(section, read_at=min(read.values()), read=read, **totals, items=rest + items)

    def put_items(self, section, field, part, items):
        """只换掉一个分类里的几项：{第几个: 新的}。其他的没有重新读，读取时间不变。"""
        places = [k for k, i in enumerate(self.data[section]['items']) if i[field] == part]
        for n, item in items.items():
            self.data[section]['items'][places[n]] = item
        self.save()

    def names(self):
        """其他部分里读到过的角色和武器的名称。"""
        return {*self.items('characters'), *self.items('weapons'), *(r['name'] for r in self.items(RECIPES['武器']))}

    def items(self, section):
        return self.data.get(section, {}).get('items', [] if section in RECIPES.values() else {})

    def recent(self, section):
        """一天内读过的内容。更早的不能用来决定买什么。"""
        age = time.time() - self.data.get(section, {}).get('read_at', 0)
        return self.items(section) if age < 24 * 3600 else type(self.items(section))()

    def told(self, section, name, n, need):
        """以前读过的第 n 种材料的 {name, from}。配方变了就不算。"""
        costs = next((r['costs'] for r in self.items(section) if r['name'] == name), [])
        cost = costs[n] if n < len(costs) else {}
        return {'name': cost['name'], 'from': cost['from']} if 'from' in cost and cost['need'] == need else None

    def making(self, section, name, times=1):
        """开始铸造 times 次以后记下来，用掉的共用材料也从其他配方里减去。"""
        recipes = self.items(section)
        made = next((r for r in recipes if r['name'] == name), None)
        if not made:
            return
        used = {c['name']: c['need'] * times for c in made['costs'] if c.get('name') and (c['need'] or 0) > 1}
        for recipe in recipes:
            if recipe['name'] in used and recipe['owned'] is not None:
                recipe['owned'] = max(0, recipe['owned'] - used[recipe['name']])
            shared = [c for c in recipe['costs'] if c.get('name') in used and None not in (c['have'], c['need']) and recipe is not made]
            for cost in shared:
                cost['have'] = max(0, cost['have'] - used[cost['name']])
            if recipe['ready'] and any(c['have'] < c['need'] for c in shared):
                recipe['ready'] = False
        if isinstance(made['plans'], int):
            made['plans'] = max(0, made['plans'] - 1)
        made.update(ready=None, making=True)
        self.save()

    def grown(self, name, level):
        """解锁追忆或溯源以后，把两份清单里这个角色改成已拥有和新的等级。

        有第七根源的角色到第六还没有满级，所以 finished 以商店里的为准。
        """
        listed = [i for i in self.items('roster') if i['kind'] == '角色' and i['name'] == name]
        if offer := self.items('characters').get(name):
            listed.append(offer)
        for item in listed:
            item.update(owned=True, level=max(level, item['level'] or 0))
        if listed:
            self.save()

    def bought(self, section, name, count, clues, held, left):
        """买完并核对过持有数以后记下来。clues 是用掉的线索，left 是剩下的。"""
        if name in self.items(section):
            self.items(section)[name]['letters'] = held
        self.data['clues'] = {'read_at': round(self.now()), 'at_least': left}
        log = self.data.setdefault('bought', [])
        log.append({'at': round(self.now()), 'section': section, 'name': name, 'count': count, 'clues': clues})
        del log[:-KEEP_BOUGHT]
        self.save()
