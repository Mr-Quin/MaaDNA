"""武器缺少共用材料时，沿配方一层层算出要先铸造哪些材料、各铸造几次。只看数据，不碰画面。

一把武器所缺的材料全部能靠持有的原料补齐时才会安排，不然原料用掉了武器还是做不出来。
"""

import math
from collections import Counter
from dataclasses import dataclass, field

from src.inventory.catalog import material, recipe


def costs_of(row, real):
    """[(材料名称, 持有数, 需要数)]。配方和图鉴里的不一样时返回 None，可能是游戏更新了。"""
    known = recipe(real)
    if not known or row.batch != known.batch or [c.need for c in row.costs] != [need for _, need in known.costs]:
        return None
    # 只显示到千位的数往少里算
    held = lambda c: c.have * 99 // 100 if c.rough and c.have is not None else c.have
    return [(name, held(c), need) for c, (name, need) in zip(row.costs, known.costs)]


@dataclass
class Shelf:
    """「材料」分类里读到的。held 是持有数，没读出来的是 None。"""

    held: dict = field(default_factory=dict)
    # 正在铸造的，完成后会有几个
    coming: dict = field(default_factory=dict)
    # 正在铸造或者等着领取，但不知道有几个的
    vague: set = field(default_factory=set)
    # 现在能开始铸造的
    ready: set = field(default_factory=set)
    # 列表里有、配方也认得的
    craftable: set = field(default_factory=set)
    # 材料都够却不能铸造，说明铜币不足
    poor: bool = False

    @classmethod
    def read(cls, materials, weapons):
        """materials 是「材料」分类的行，weapons 是 [(武器在图鉴里的名称, 那一行)]，两边都写着持有数。"""
        shelf, own = cls(), []
        materials = [(material(r.name), r) for r in materials]
        for real, row in materials:
            if not (recipe(real) if row.making else costs_of(row, real)):
                continue
            own.append((real, row.owned, False))
            shelf.craftable.add(real)
            if row.making and row.due is None:
                shelf.vague.add(real)
            elif row.making:
                shelf.coming[real] = row.due * recipe(real).batch
            elif row.ready:
                shelf.ready.add(real)
        for _, row in [*materials, *weapons]:
            enough = row.costs and row.plans and all(c.short is False for c in row.costs)
            shelf.poor = shelf.poor or bool(enough and row.ready is False)
        # 武器是先看的，后来又用掉了一些，所以「材料」里有的以「材料」为准
        shelf.held = {**agreed(counts(weapons)), **agreed([*own, *counts(materials)])}
        return shelf


def counts(rows):
    for real, row in rows:
        for (name, have, _), cost in zip((not row.making and costs_of(row, real)) or (), row.costs):
            yield name, have, cost.rough


def agreed(seen):
    """同一种材料在几行里都写着持有数，读到的不一样时不知道哪个对，记为 None。"""
    exact, rough = {}, {}
    for name, have, vague in seen:
        (rough if vague else exact).setdefault(name, set()).add(have)
    held = {}
    for name in {**exact, **rough}:
        sure = exact.get(name, set()) - {None}
        held[name] = None if len(sure) > 1 else min(sure or rough.get(name, set()) - {None}, default=None)
    return held


class Plan:
    def __init__(self, shelf):
        self.shelf = shelf
        self.free = {name: have for name, have in shelf.held.items() if have is not None}
        self.coming = dict(shelf.coming)
        # {材料名称: 铸造几次}，要用到它的排在前面
        self.orders = {}
        # 直接用来铸造武器的，不能再拿去做材料
        self.kept = Counter()

    def add(self, made):
        """安排一把武器的配方。返回补不齐的 {名称: 差几个}，这时什么都不安排；差几个是 None 的没有读出来。"""
        before = dict(self.free), dict(self.coming), dict(self.orders), Counter(self.kept)
        lacks = {}
        for name, count in made.costs:
            self.gather(name, count, (), lacks)
        if lacks:
            self.free, self.coming, self.orders, self.kept = before
        return lacks

    def gather(self, name, count, above, lacks):
        if name not in self.free:
            lacks[name] = None
            return
        used = min(self.free[name], count)
        self.free[name] -= used
        if not above:
            self.kept[name] += used
        count -= used
        used = min(self.coming.get(name, 0), count)
        if used:
            self.coming[name] -= used
            count -= used
        if not count:
            return
        if name in self.shelf.vague:
            lacks[name] = None
            return
        if name not in self.shelf.craftable or name in above:
            lacks[name] = lacks.get(name, 0) + count
            return
        made = recipe(name)
        times = math.ceil(count / made.batch)
        self.orders[name] = self.orders.get(name, 0) + times
        self.coming[name] = self.coming.get(name, 0) + times * made.batch - count
        for part, need in made.costs:
            self.gather(part, need * times, (*above, name), lacks)

    def now(self):
        """手上的原料现在就能开始的：{材料名称: 铸造几次}。其余的要等前面的材料做好。"""
        left = {name: (have or 0) - self.kept[name] for name, have in self.shelf.held.items()}
        starts = {}
        for name, times in self.orders.items():
            if name not in self.shelf.ready:
                continue
            costs = recipe(name).costs
            times = min(times, *(left[part] // need for part, need in costs))
            if times > 0:
                starts[name] = times
                for part, need in costs:
                    left[part] -= need * times
        return starts


def coins(starts):
    return sum(recipe(name).coins * times for name, times in starts.items())


def minutes(starts):
    """不同的材料可以同时铸造，同一种要一个一个做。"""
    return max((recipe(name).minutes * times for name, times in starts.items()), default=0)
