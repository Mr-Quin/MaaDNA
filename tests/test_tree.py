import os
import sys
import unittest
import zlib

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.device.base import Screen  # noqa: E402
from src.inventory import forge as F  # noqa: E402
from src.inventory.catalog import Recipe, material, recipe  # noqa: E402
from src.inventory.smith import Smith  # noqa: E402
from src.inventory.tree import Plan, Shelf, minutes  # noqa: E402
from tests.test_inventory import item  # noqa: E402
from tests.test_smith import Smithy, go  # noqa: E402

# 和游戏里的顺序一样，前面是和武器无关的
MATERIALS = (
    *('凝神嗅盐·二', '弹药补给箱·一', '永衡天秤', '瓶中闪电', '流光箭匣', '复方药剂', '武器移转模块'),
    *('爆弹', '利刃药剂', '排斥结晶', '金砂', '冷却液', '固定支架', '秽兽聚合物'),
)
# 四把用「爆弹」，两把用「利刃药剂」，「棘刺绝响」要的东西不能铸造
WEAPONS = ('裂魂', '烈焰孤沙', '薄暮契约', '三角缪斯', '棘刺绝响', '风云决', '鎏金岁月')


class Workshop(Smithy):
    """有「武器」和「材料」两个分类的假铸造页，配方和真的一样。held 是持有数，没写的有很多。"""

    def __init__(self, held=(), weapons=WEAPONS, owned=(), materials=MATERIALS):
        super().__init__([])
        self.held = {'爆弹': 0, '利刃药剂': 0, '棘刺绝响的原型': 0, **dict(held)}
        self.weapons, self.owned, self.materials = weapons, owned, materials
        # 点了几下才生效一下的数量按钮；一次最多能选几个；点滑块会偏几个
        self.sticky, self.cap, self.drift, self.clicks = 1, 999, 0, 0
        self.times, self.runs, self.broke = 1, {}, False
        # 前几帧读错的 {对的: 错的}
        self.misread, self.frames = {}, 0
        self.uncounted = False
        self.jump = 3.5

    @property
    def recipes(self):
        many = lambda name: self.held.get(name, 9000)
        costs = lambda name: [(many(part), need, part) for part, need in recipe(name).costs]
        title = lambda name: f'{name}x{recipe(name).batch}' if recipe(name).batch > 1 else name
        return {
            F.WEAPONS: [(n, 0 if n in self.runs else 1, int(n in self.owned), costs(n)) for n in self.weapons],
            F.MATERIALS: [(title(n), None, many(n), costs(n)) for n in self.materials],
        }

    @recipes.setter
    def recipes(self, _):
        pass

    def rows(self):
        return [(F.FIRST + F.PITCH * (n - self.at), r) for n, r in enumerate(self.recipes.get(self.tab, []))]

    @property
    def most(self):
        return min(self.cap, *(self.held.get(p, 9000) // n for p, n in recipe(self.real).costs))

    @property
    def real(self):
        return material(self.asking.split('x')[0]) or self.asking

    def screen(self):
        if self.asking and self.tab == F.MATERIALS and not self.fading:
            made = recipe(self.real).batch * self.times
            items = [item('铸造确认', 0.275, 0.28), item(f'{self.wrong or self.real}x{made}', 0.33, 0.362), item('已拥有：0', 0.388, 0.389)]
            items += [item(f'铸造数量：{self.times}/{self.most}', 0.499, 0.443)]
            items += [item('开始铸造', 0.6, 0.695), item('取消', 0.398, 0.697)]
            if self.frames:
                self.frames -= 1
                items = [item(self.misread.get(i['t'], i['t']), i['x'], i['y']) for i in items]
            img = np.full((720, 1280, 3), 9, np.uint8)
            img[-1, :2] = np.frombuffer(zlib.crc32(repr(items).encode()).to_bytes(4, 'little') + b'\0\0', np.uint8).reshape(2, 3)
            return Screen(img, items)
        shown = super().screen()
        items = []
        for i in shown.items:
            if i['t'].endswith('(0/1)') or i['t'] == '铸造完成' and not self.uncounted:
                name = min(self.rows(), key=lambda row: abs(row[0] - i['y']))[1][0].split('x')[0]
                runs, done = self.runs.get(name, 1), i['t'] == '铸造完成'
                i = item(f'铸造完成（{runs}/{runs}）' if done else f'29分55秒(0/{runs})', i['x'], i['y'])
            if i['t'] == '开始铸造' and self.broke:
                i = item('铸造路径', i['x'], i['y'])
            items.append(i)
        return Screen(shown.img, items)

    def click(self, x, y):
        if self.asking and self.tab == F.MATERIALS:
            if 0.67 < y < 0.72 and 0.305 < x < 0.492:
                self.asking, self.cancelled = None, self.cancelled + 1
            elif 0.67 < y < 0.72 and 0.509 < x < 0.695:
                self.craft(self.real, self.times)
            elif abs(y - 0.489) < 0.02:
                self.clicks += 1
                if self.clicks % self.sticky:
                    return
                left, right = F.SLIDER
                slid = 1 + round((x - left) / (right - left) * (self.most - 1)) + self.drift
                times = self.times + 1 if x > 0.66 else self.times - 1 if x < 0.34 else slid
                self.times = min(max(times, 1), self.most)
            return
        before = list(self.making)
        super().click(x, y)
        if self.asking:
            self.times = 1
        if self.making != before:
            self.making = before
            self.craft(self.making_now, 1)

    def craft(self, name, times):
        for part, need in recipe(name).costs:
            if part in self.held:
                self.held[part] -= need * times
                assert self.held[part] >= 0, part
        title = f'{name}x{recipe(name).batch}' if recipe(name).batch > 1 else name
        self.making.append(title)
        self.runs[name], self.asking = times, None

    @property
    def asking(self):
        return self.__dict__.get('_asking')

    @asking.setter
    def asking(self, name):
        if name:
            self.making_now = name
        self.__dict__['_asking'] = name

    @property
    def started(self):
        return {name: times for name, times in self.runs.items() if name not in self.weapons}


def needing(*costs):
    return Recipe(1, 180, 280_000, costs)


class PlanTest(unittest.TestCase):
    def plan(self, held, coming=(), craftable=MATERIALS, ready=MATERIALS):
        return Plan(Shelf({**dict.fromkeys(('冷却液', '固定支架'), 300), **held}, dict(coming), ready={*ready}, craftable={*craftable}))

    RAW = dict.fromkeys(('皎皎之民的信物', '待雪鸟尾羽', '燃料试剂', '圣像石骸', '载具装甲', '隔热涂层'), 5000)

    def test_goes_down_the_tree(self):
        plan = self.plan({**self.RAW, '爆弹': 0, '金砂': 54, '排斥结晶': 42})
        for _ in range(5):
            self.assertEqual(plan.add(needing(('爆弹', 2))), {})
        self.assertEqual(plan.orders, {'爆弹': 10, '排斥结晶': 18})
        # 手上的只够先做七个，其余的等「排斥结晶」做好
        self.assertEqual(plan.now(), {'爆弹': 7, '排斥结晶': 18})
        self.assertEqual(minutes(plan.now()), 180)

    def test_nothing_is_ordered_when_the_tree_cannot_be_covered(self):
        plan = self.plan({**self.RAW, '爆弹': 1, '金砂': 0, '排斥结晶': 100, '圣像石骸': 7})
        self.assertEqual(plan.add(needing(('爆弹', 2))), {'圣像石骸': 1})
        self.assertEqual((plan.orders, plan.free['爆弹'], plan.now()), ({}, 1, {}))
        self.assertEqual(plan.add(needing(('爆弹', 1))), {})

    def test_what_is_in_production_counts(self):
        plan = self.plan({'爆弹': 1, '金砂': 50, '排斥结晶': 50}, coming={'爆弹': 2})
        self.assertEqual(plan.add(needing(('爆弹', 2))), {})
        self.assertEqual(plan.orders, {})
        plan.add(needing(('爆弹', 2)))
        self.assertEqual(plan.orders, {'爆弹': 1})

    def test_an_unknown_number_in_production_covers_nothing(self):
        plan = self.plan({'爆弹': 1, '金砂': 50, '排斥结晶': 50})
        plan.shelf.vague.add('爆弹')
        self.assertEqual(plan.add(needing(('爆弹', 2))), {'爆弹': None})
        self.assertEqual((plan.add(needing(('爆弹', 1))), plan.orders), ({}, {}))

    def test_a_batch_that_makes_two(self):
        raw = dict.fromkeys(('匍地枝', '锁链', '石料粉末', '秽兽凝脂'), 9000)
        plan = self.plan({**raw, '爆弹': 0, '金砂': 50, '排斥结晶': 50, '冷却液': 1})
        self.assertEqual(plan.add(needing(('爆弹', 2))), {})
        self.assertEqual(plan.orders, {'爆弹': 2, '冷却液': 2})
        # 多做出来的一个留给下一把
        self.assertEqual(plan.coming['冷却液'], 1)
        self.assertEqual(plan.now(), {'冷却液': 2})

    def test_a_number_that_was_not_read(self):
        plan = self.plan({'爆弹': 0, '金砂': 50})
        self.assertEqual(plan.add(needing(('爆弹', 2))), {'排斥结晶': None})

    def test_different_materials_do_not_share_the_same_stock(self):
        plan = self.plan({**self.RAW, '爆弹': 0, '利刃药剂': 0, '金砂': 12, '排斥结晶': 12})
        self.assertEqual((plan.add(needing(('爆弹', 2))), plan.add(needing(('利刃药剂', 2)))), ({}, {}))
        self.assertEqual(plan.now(), {'爆弹': 2, '金砂': 8, '排斥结晶': 8})


class ShelfTest(unittest.TestCase):
    def row(self, name, *have, owned=0, ready=True, **more):
        costs = tuple(F.Cost(h, need, h is not None and h > 100000) for h, (_, need) in zip(have, recipe(name).costs))
        return F.Row(name, 0, recipe(name).batch, F.ENDLESS, owned, costs, None, ready, **more)

    def test_reads_what_is_held(self):
        rows = [self.row('爆弹', 54, 42, 301, 303), self.row('冷却液', 164500, 60, 70, 80, owned=303)]
        shelf = Shelf.read(rows, [])
        self.assertEqual((shelf.held['金砂'], shelf.held['冷却液'], shelf.held['爆弹']), (54, 303, 0))
        self.assertLess(shelf.held['匍地枝'], 164450)
        self.assertEqual((shelf.ready, shelf.poor), ({'爆弹', '冷却液'}, False))

    def test_two_different_numbers_are_not_trusted(self):
        shelf = Shelf.read([self.row('爆弹', 54, 42, 301, 303), self.row('利刃药剂', 64, 42, 301, 303)], [])
        self.assertEqual((shelf.held['金砂'], shelf.held['排斥结晶']), (None, 42))

    def test_a_recipe_that_changed_is_not_used(self):
        row = self.row('爆弹', 54, 42, 301, 303)
        changed = F.Row(**{**row.__dict__, 'costs': (F.Cost(54, 5), *row.costs[1:])})
        self.assertEqual(Shelf.read([changed], []).craftable, set())

    def test_in_production(self):
        making = lambda due: F.Row('冷却液', 0, 2, F.ENDLESS, 0, (), None, None, True, due)
        self.assertEqual(Shelf.read([making(3)], []).coming, {'冷却液': 6})
        self.assertEqual(Shelf.read([making(None)], []).vague, {'冷却液'})

    def test_no_coins(self):
        self.assertTrue(Shelf.read([self.row('爆弹', 54, 42, 301, 303, ready=False)], []).poor)
        self.assertFalse(Shelf.read([self.row('爆弹', 3, 42, 301, 303, ready=False)], []).poor)

    def test_the_materials_page_is_newer_than_the_weapons(self):
        weapon = self.row('裂魂', 2, 1, 1, 1)
        self.assertEqual(Shelf.read([self.row('爆弹', 54, 42, 301, 303)], [('裂魂', weapon)]).held['爆弹'], 0)


class WorkshopTest(unittest.TestCase):
    def smith(self, *args, **options):
        return Smith(*args, **{'rehearse': False, 'materials': True, **options})

    def run_all(self, page, smith):
        self.assertEqual(go(page, smith, 3000), 'finish', smith.problem)

    def test_crafts_the_missing_materials(self):
        page, smith = Workshop({'金砂': 54, '排斥结晶': 42}), self.smith()
        self.run_all(page, smith)
        # 八个「爆弹」和两个「利刃药剂」要 44 个「金砂」、56 个「排斥结晶」
        self.assertEqual(page.started, {'爆弹': 7, '排斥结晶': 14})
        self.assertEqual(smith.batches, page.started)
        self.assertEqual(smith.waiting, ['裂魂', '烈焰孤沙', '薄暮契约', '三角缪斯', '风云决'])
        self.assertEqual([name for name, _ in smith.lacking], ['棘刺绝响'])

    def test_the_whole_way_to_the_weapons(self):
        page = Workshop({'金砂': 20, '排斥结晶': 20}, owned=['棘刺绝响'])
        for _ in range(12):
            smith = self.smith()
            page.tab, page.at = '全部', 0
            self.run_all(page, smith)
            # 下次运行之前全部做好并领取
            for name, times in page.started.items():
                if name in page.held:
                    page.held[name] += times * recipe(name).batch
            page.making, page.runs = [], {}
            page.owned = [*page.owned, *(r.name for r in smith.made)]
            if len(page.owned) == len(page.weapons):
                break
        self.assertEqual({*page.owned}, {*WEAPONS})
        self.assertEqual((page.held['爆弹'], page.held['利刃药剂']), (0, 0))

    def test_ready_weapons_come_first(self):
        page, smith = Workshop({'爆弹': 2, '金砂': 99, '排斥结晶': 99}, weapons=WEAPONS[:2]), self.smith()
        self.run_all(page, smith)
        self.assertEqual(([r.name for r in smith.made], page.started), (['裂魂'], {'爆弹': 2}))
        self.assertEqual(smith.waiting, ['烈焰孤沙'])

    def test_rehearsing_starts_nothing(self):
        page, smith = Workshop({'爆弹': 2, '金砂': 99, '排斥结晶': 99}, weapons=WEAPONS[:3]), self.smith(rehearse=True)
        self.run_all(page, smith)
        self.assertEqual((page.runs, page.cancelled), ({}, 4))
        self.assertEqual((smith.batches, smith.waiting), ({'爆弹': 4}, []))

    def test_a_batch_in_production_is_waited_for(self):
        page, smith = Workshop({'金砂': 99, '排斥结晶': 99}, weapons=WEAPONS[:2]), self.smith()
        page.making, page.runs = ['爆弹'], {'爆弹': 4}
        self.run_all(page, smith)
        self.assertEqual((page.runs, smith.batches), ({'爆弹': 4}, {}))
        self.assertEqual(smith.waiting, ['裂魂', '烈焰孤沙'])

    def test_no_more_weapons_than_asked_for(self):
        for rehearse, made in ((False, {'爆弹': 2}), (True, {})):
            page, smith = Workshop({'爆弹': 6}, weapons=[*WEAPONS, '切割齿轮'], owned=['棘刺绝响']), self.smith(most=2, rehearse=rehearse)
            self.run_all(page, smith)
            self.assertEqual((len(smith.made), smith.batches), (2, {'爆弹': 2}), rehearse)
            self.assertEqual(page.started, made)
            self.assertEqual(len(smith.waiting), 1)

    def test_more_than_one_level(self):
        page, smith = Workshop({'金砂': 0, '排斥结晶': 0}, weapons=WEAPONS[:1]), self.smith()
        self.run_all(page, smith)
        self.assertEqual((page.started, smith.orders), ({'排斥结晶': 12, '金砂': 8}, {'爆弹': 2, '排斥结晶': 12, '金砂': 8}))

    def test_a_finished_batch_that_was_not_claimed(self):
        page, smith = Workshop({'金砂': 99, '排斥结晶': 99}, weapons=WEAPONS[:2]), self.smith(rehearse=True)
        page.making, page.runs, page.finished = ['爆弹'], {'爆弹': 2}, ('爆弹',)
        self.run_all(page, smith)
        self.assertEqual((smith.unclaimed, smith.waiting, smith.orders), ([], ['裂魂', '烈焰孤沙'], {'爆弹': 2}))
        page.uncounted, page.tab, page.at = True, '全部', 0
        smith = self.smith(rehearse=True)
        self.run_all(page, smith)
        self.assertEqual((smith.unclaimed, smith.waiting, smith.batches), (['爆弹'], [], {}))
        self.assertEqual(smith.lacking, [('裂魂', {'爆弹': None}), ('烈焰孤沙', {'爆弹': None})])

    def test_a_misread_frame_in_the_window(self):
        for wrong in ({'爆弹x1': '爆弾x1'}, {'铸造数量：1/16': '铸造数量：1/1'}):
            page, smith = Workshop({'金砂': 99, '排斥结晶': 99}, weapons=WEAPONS[:4]), self.smith()
            page.misread, page.frames = wrong, 3
            self.run_all(page, smith)
            self.assertEqual(page.started, {'爆弹': 8}, wrong)

    def test_no_coins(self):
        page, smith = Workshop({'金砂': 99, '排斥结晶': 99}), self.smith()
        page.broke = True
        self.run_all(page, smith)
        self.assertEqual((smith.poor, page.runs), (True, {}))

    def test_can_be_left_out(self):
        page, smith = Workshop({'金砂': 99, '排斥结晶': 99}), self.smith(materials=False)
        self.run_all(page, smith)
        self.assertEqual((page.tab, page.runs), (F.WEAPONS, {}))

    def test_the_quantity(self):
        for sticky, drift, held in ((1, 0, 0), (2, 0, 0), (1, 4, 0), (1, -40, 3)):
            page, smith = Workshop({'金砂': held, '排斥结晶': 5000}, weapons=WEAPONS[:4]), self.smith()
            page.sticky, page.drift = sticky, drift
            if drift == -40:
                self.assertEqual(go(page, smith, 3000), 'finish', smith.problem)
            else:
                self.run_all(page, smith)
            self.assertEqual(page.started, {'金砂': 32 - held}, (sticky, drift))

    def test_another_material_in_the_window(self):
        page, smith = Workshop({'金砂': 99, '排斥结晶': 99}), self.smith()
        page.wrong = '利刃药剂'
        self.assertEqual(go(page, smith, 3000), 'stop')
        self.assertEqual((page.started, page.cancelled), ({}, 1))
        self.assertIn('确认窗口显示的是「利刃药剂」', smith.problem)

    def test_a_quantity_that_cannot_be_set(self):
        page, smith = Workshop({'金砂': 99, '排斥结晶': 99}), self.smith()
        page.sticky = 10**6
        self.assertEqual(go(page, smith, 3000), 'stop')
        self.assertEqual(page.started, {})

    def test_a_quantity_that_keeps_jumping_past_the_target_ends_the_job(self):
        page, smith = Workshop({'金砂': 99, '排斥结晶': 99}, weapons=WEAPONS[:2]), self.smith()
        click = page.click

        def past(x, y):
            before = page.times
            click(x, y)
            if page.asking and page.times == 4:
                page.times = 5 if before < 4 else 3

        page.click = past
        self.assertEqual((go(page, smith, 3000), page.started), ('stop', {}))
        self.assertIn('无法将铸造数量调整为 4', smith.problem)
        self.assertLess(page.clicks, 60)


if __name__ == '__main__':
    unittest.main()
