import os
import sys
import unittest
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.inventory import letters as L  # noqa: E402
from src.inventory import pursuit as P  # noqa: E402
from src.inventory import unlock as U  # noqa: E402
from src.inventory.errand import Errand  # noqa: E402
from src.inventory.forge import Cost, Row  # noqa: E402
from tests import test_inventory as shops  # noqa: E402
from tests import test_smith as forges  # noqa: E402
from tests import test_unlock as people  # noqa: E402
from tests.test_goals import held, offer, person  # noqa: E402
from tests.test_tree import Workshop  # noqa: E402

LETTERS = {'裂魂': offer(owned=False, level=None), '烈焰孤沙': offer(owned=False, level=None)}


def lists(*roster, characters=None, weapons=None):
    kinds = {'角色': 1, '近战武器': 1, '远程武器': 1}
    return {
        **held('roster', list(roster), read=kinds),
        **held('characters', characters or {'煜明': offer(5), '止流': offer(2)}),
        **held('weapons', weapons or LETTERS),
    }


def arm(name, owned=False, level=0):
    return person(name, owned, level, '近战武器')


def aim(name, section=P.WEAPONS, owned=False, letter=True, level=0, letters=None):
    return P.Target(section, name, owned, level, name if letter else None, letters)


def row(name, plans=1, parts=(1, 1), making=False, bombs=2, owned=0):
    costs = (Cost(bombs, 2), *(Cost(have, 1) for have in parts))
    return Row(name, 0.3, 1, plans, owned, () if making else costs, 1, None, making)


def smith(*rows, made=(), waiting=(), lacking=(), poor=False, starts=None, batches=None):
    told = {'made': [row(n) for n in made], 'waiting': list(waiting), 'lacking': list(lacking), 'poor': poor}
    return NS(**told, weapon_rows=list(rows), starts=starts, batches=batches or {}, unclaimed=['爆弹'])


def bought(name, held=10, count=10, unfound=(), unsure=False):
    orders = [(P.WEAPONS, name, count, held)] if count else []
    return NS(spent=count * 10, bought=orders, rehearsed=[], held={name: held}, unfound=list(unfound), unsure=unsure)


class TargetsTest(unittest.TestCase):
    def test_unowned_come_first(self):
        data = lists(person('煜明', level=5), person('止流', level=2), arm('裂魂'), arm('烈焰孤沙', True, 1))
        found, finished = P.targets(data)
        self.assertEqual(([t.name for t in found], finished), (['裂魂', '煜明', '止流'], []))
        self.assertEqual([t.name for t in P.targets(data, [P.WEAPONS])[0]], ['裂魂'])

    def test_named_ones_keep_their_order(self):
        data = lists(person('煜明', level=6), person('止流', level=2), arm('裂魂'), arm('烈焰孤沙', True, 1))
        found, finished = P.targets(data, names=['止流', '煜明', '烈焰孤沙', '止流'])
        self.assertEqual(([t.name for t in found], finished), (['止流', '烈焰孤沙'], ['煜明']))
        with self.assertRaisesRegex(P.Unknown, '没有这个'):
            P.targets(data, names=['止流', '没有这个'])

    def test_a_weapon_without_letters_is_kept(self):
        found, _ = P.targets(lists(arm('裂魂'), arm('薄暮契约')), [P.WEAPONS])
        self.assertEqual({t.name: t.letter for t in found}, {'裂魂': '裂魂', '薄暮契约': None})


class PursuitTest(unittest.TestCase):
    def test_letters_are_used_until_the_weapon_can_be_made(self):
        job = P.Pursuit([aim('裂魂')], real=True)
        self.assertEqual(job.step(), 'forge')
        job.forged(smith(row('裂魂', plans=0, parts=(1, 0))))
        self.assertEqual((job.step(), job.needs), ('buy', {'裂魂': 2}))
        job.stocked(bought('裂魂'))
        self.assertEqual(job.step(), 'play')
        job.played()
        self.assertEqual(job.step(), 'forge')
        job.forged(smith(row('裂魂'), made=['裂魂']))
        self.assertEqual((job.step(), job.done, job.runs, job.spent), ('finish', ['开始铸造「裂魂」'], 1, 100))

    def test_the_last_run_is_checked_before_the_end(self):
        job = P.Pursuit([aim('裂魂')], real=True, runs=1)
        job.forged(smith())
        job.step()
        job.stocked(bought('裂魂'))
        job.step()
        job.played()
        self.assertEqual(job.step(), 'forge')
        job.forged(smith())
        self.assertEqual((job.step(), job.why), ('finish', 'limit'))

    def test_a_plan_never_plays(self):
        job = P.Pursuit([aim('裂魂')])
        job.forged(smith())
        self.assertEqual(job.step(), 'buy')
        job.stocked(NS(spent=100, bought=[], rehearsed=[(P.WEAPONS, '裂魂', 10)], held={'裂魂': 0}, unfound=[], unsure=False))
        self.assertEqual((job.step(), job.bought, job.spent), ('finish', 10, 0))

    def test_nothing_is_farmed_for_what_letters_cannot_give(self):
        for told, why in (
            (smith(row('裂魂', bombs=0), lacking=[('裂魂', {'排斥结晶': 3})]), '排斥结晶'),
            (smith(row('裂魂', bombs=0), lacking=[('裂魂', {'爆弹': None})]), '尚未领取'),
            (smith(row('裂魂', bombs=0), lacking=[('裂魂', {'金砂': None})]), '数量未能读取'),
            (smith(row('裂魂'), poor=True), '铜币不足'),
            (smith(row('裂魂', plans=None)), '未能读取'),
        ):
            job = P.Pursuit([aim('裂魂')], real=True)
            job.forged(told)
            self.assertEqual(job.step(), 'finish')
            self.assertIn(why, job.blocked()[0][1])

    def test_a_weapon_being_made_is_left_alone(self):
        job = P.Pursuit([aim('裂魂')], real=True)
        job.forged(smith(row('裂魂', making=True)))
        self.assertEqual((job.step(), job.busy, job.blocked()), ('finish', ['裂魂'], []))

    def test_one_waiting_for_materials_counts(self):
        job = P.Pursuit([aim('裂魂'), aim('烈焰孤沙')], real=True)
        job.forged(smith(row('裂魂', bombs=0), waiting=['裂魂']))
        self.assertEqual((job.step(), job.waiting), ('finish', ['裂魂']))

    def test_the_weapon_that_lacks_least_comes_first(self):
        rows = row('裂魂', plans=0, parts=(0, 0)), row('烈焰孤沙', plans=0)
        for named, first in ((False, '烈焰孤沙'), (True, '裂魂')):
            job = P.Pursuit([aim('裂魂'), aim('烈焰孤沙')], named=named, real=True)
            job.forged(smith(*rows))
            job.step()
            self.assertEqual(job.target.name, first)

    def test_letters_that_cannot_be_found(self):
        job = P.Pursuit([aim('裂魂'), aim('烈焰孤沙')], named=True, real=True)
        job.forged(smith())
        job.step()
        job.stocked(bought('裂魂', None, 0, unfound=['裂魂']))
        self.assertEqual((job.step(), job.target.name), ('buy', '烈焰孤沙'))
        job.stocked(bought('烈焰孤沙', 0, 0))
        self.assertEqual((job.step(), job.short, job.blocked()), ('finish', True, [('裂魂', '密函商店中没有找到这种密函')]))

    def test_a_purchase_that_was_not_completed_is_not_a_lack_of_clues(self):
        job = P.Pursuit([aim('裂魂')], named=True, real=True)
        job.forged(smith())
        job.step()
        job.stocked(bought('裂魂', 0, 0, unsure=True))
        self.assertEqual((job.step(), job.short), ('finish', False))
        self.assertEqual(job.blocked(), [('裂魂', '密函的持有数未能读取，或未能完成购买')])

    def test_the_search_stops_after_several_that_are_not_sold(self):
        names = '裂魂', '烈焰孤沙', '薄暮契约', '三角缪斯'
        job = P.Pursuit([aim(n) for n in names], real=True)
        job.forged(smith())
        for _ in range(P.MISSES):
            self.assertEqual(job.step(), 'buy')
            job.stocked(bought(job.target.letter, None, 0, unfound=[job.target.letter]))
        self.assertEqual((job.step(), job.why, job.short), ('finish', 'unfound', False))

    def test_held_letters_are_played_when_the_clues_run_out(self):
        job = P.Pursuit([aim('裂魂')], real=True, clues=100)
        job.forged(smith())
        job.step()
        job.stocked(bought('裂魂', 10))
        job.played()
        job.forged(smith())
        self.assertEqual((job.step(), job.order().spend), ('buy', 0))
        job.stocked(bought('裂魂', 3, 0))
        self.assertEqual(job.step(), 'play')

    def test_letters_of_the_others_are_used_when_the_clues_run_out(self):
        # 没有读到有几张的，不去试
        others = aim('烈焰孤沙', letters=0), aim('三角缪斯'), aim('薄暮契约', letters=10)
        for real in (True, False):
            job = P.Pursuit([aim('裂魂'), *others], real=real)
            job.forged(smith(row('裂魂', plans=0), *(row(t.name, plans=0, parts=(0,)) for t in others)))
            self.assertEqual((job.step(), job.target.name), ('buy', '裂魂'))
            job.stocked(bought('裂魂', 0, 0))
            self.assertEqual((job.step(), job.target.name), ('buy', '薄暮契约'))
            job.stocked(bought('薄暮契约', 0, 0))
            self.assertEqual((job.step(), job.short, job.target), ('finish', True, None))

    def test_a_weapon_that_was_claimed_is_not_farmed(self):
        for named, step in ((False, 'finish'), (True, 'buy')):
            job = P.Pursuit([aim('裂魂')], named=named, real=True)
            job.forged(smith(row('裂魂', plans=0, parts=(0, 1), owned=1)))
            self.assertEqual(job.step(), step)

    def test_materials_that_did_not_start(self):
        job = P.Pursuit([aim('裂魂'), aim('烈焰孤沙')], real=True)
        job.forged(smith(row('裂魂', bombs=0), row('烈焰孤沙', plans=0), waiting=['裂魂'], starts={'爆弹': 2}))
        self.assertEqual((job.waiting, job.step(), job.target.name), ([], 'buy', '烈焰孤沙'))
        self.assertIn('未能开始铸造', job.blocked()[0][1])

    def test_a_character_that_cannot_be_read_is_not_farmed(self):
        job = P.Pursuit([aim('耶尔与奥利弗', P.CHARACTERS, True, level=4)], real=True)
        job.unlocked(NS(recalled=[], grown=[], unread=['耶尔']))
        self.assertEqual((job.step(), job.blocked()), ('finish', [('耶尔与奥利弗', '思绪片段的数量未能读取')]))

    def test_waiting_for_a_mission_once(self):
        for patient in (False, True):
            job = P.Pursuit([aim('裂魂')], real=True, patient=patient)
            job.forged(smith())
            for left in (patient, False):
                job.step()
                job.stocked(bought('裂魂'))
                self.assertEqual(job.step(), 'play')
                job.no_mission()
                self.assertEqual(job.step(), 'wait' if left else 'finish')
                if not left:
                    break
                job.refreshed()
                self.assertEqual(job.step(), 'buy')

    def test_the_other_kind_is_played_when_one_has_no_mission(self):
        job = P.Pursuit([aim('裂魂'), aim('煜明', P.CHARACTERS, True, level=5)], real=True)
        self.assertEqual(job.step(), 'forge')
        job.forged(smith())
        self.assertEqual(job.step(), 'loadout')
        job.unlocked(NS(recalled=[], grown=[], unread=[]))
        job.step()
        job.stocked(bought('裂魂'))
        job.no_mission()
        self.assertEqual((job.step(), job.target.name), ('buy', '煜明'))

    def test_a_character_goes_on_until_the_sixth(self):
        job = P.Pursuit([aim('耶尔与奥利弗', P.CHARACTERS, True, level=4)], real=True, most=3)
        job.unlocked(NS(recalled=[], grown=[('耶尔', 5)], unread=[]))
        self.assertEqual((job.step(), job.done), ('buy', ['解锁「耶尔」的第五根源']))
        job.stocked(bought('耶尔与奥利弗'))
        job.played()
        job.unlocked(NS(recalled=[], grown=[('耶尔', 6)], unread=[]))
        self.assertEqual(job.step(), 'finish')


class ScreensTest(unittest.TestCase):
    """和假的界面一起跑，核对各处传过来的内容。"""

    def make(self, page, job, **more):
        names = [t.name for t in job.pending(P.WEAPONS)]
        room = job.most - len(job.done)
        more = {'started': job.waiting, **more}
        order = P.Commission(names=names, unowned=not job.named, most=room, rehearse=not job.real, materials=True, **more)
        self.assertEqual(forges.go(page, order, 3000), 'finish', order.problem)
        job.forged(order)

    def test_no_materials_for_a_weapon_that_lacks_a_part(self):
        page = Workshop({'爆弹': 0}, weapons=('裂魂', '烈焰孤沙'))
        lacks = next(name for name, need in P.recipe('裂魂').costs if need == 1)
        page.held[lacks] = 0
        job = P.Pursuit([aim('裂魂'), aim('烈焰孤沙')], real=True, most=2)
        self.make(page, job)
        self.assertEqual((job.needs, job.waiting), ({'裂魂': 1}, ['烈焰孤沙']))
        self.assertTrue(page.started)
        self.assertEqual((job.step(), job.target.name), ('buy', '裂魂'))

    def test_made_and_waiting_stay_within_the_limit(self):
        page = Workshop({'爆弹': 2}, weapons=('裂魂', '烈焰孤沙', '薄暮契约'))
        job = P.Pursuit([aim(n) for n in page.weapons], real=True, most=2)
        self.make(page, job)
        self.assertEqual((len(job.done), len(job.waiting), job.step()), (1, 1, 'finish'))

    def test_materials_started_earlier_still_count(self):
        page = Workshop({'爆弹': 0}, weapons=('裂魂', '烈焰孤沙', '薄暮契约'))
        part, last = (next(n for n, need in P.recipe(w).costs if need == 1) for w in ('裂魂', '薄暮契约'))
        page.held.update({part: 0, last: 0})
        job = P.Pursuit([aim(n) for n in page.weapons], real=True, most=2)
        self.make(page, job)
        self.assertEqual((job.waiting, job.left), (['烈焰孤沙'], 1))
        started = dict(page.runs)
        page.held.update({part: 1, '爆弹': 2})
        self.make(page, job)
        self.assertEqual((job.done, job.waiting, job.step()), (['开始铸造「裂魂」'], ['烈焰孤沙'], 'finish'))
        self.assertEqual(page.runs, {**started, '裂魂': 1})

    def test_an_owned_weapon_is_made_only_when_named(self):
        for named in (False, True):
            page = Workshop({'爆弹': 9}, weapons=('裂魂',), owned=('裂魂',))
            job = P.Pursuit([aim('裂魂')], named=named, real=True)
            self.make(page, job)
            self.assertEqual(bool(page.making), named)

    def test_only_the_named_characters_up_to_the_limit(self):
        for names, most, expected in (
            (['玛尔洁'], 1, [('玛尔洁', 2)]),
            (['玛尔洁'], 5, [('玛尔洁', 2), ('玛尔洁', 3)]),
            ((), 1, [('海尔法', 6)]),
            (['角色甲'], 5, []),
        ):
            for rehearse in (False, True):
                page, job = people.Loadout(*people.people()), U.Unlock(rehearse=rehearse, names=names, most=most)
                self.assertEqual(people.go(page, job)[0], 'finish', job.problem)
                self.assertEqual(job.grown, expected)
                self.assertEqual(page.log, [] if rehearse else expected)

    def test_new_characters_and_sources_share_the_limit(self):
        new = lambda name: people.Person(name, 30, owned=False)
        for group, most, expected in (
            (lambda: [new('苏乙'), new('卡嘉')], 1, [('苏乙', 'recall')]),
            (lambda: [new('苏乙'), people.Person('玛尔洁', 65, 1)], 2, [('苏乙', 'recall'), ('玛尔洁', 2)]),
        ):
            for rehearse in (True, False):
                page, job = people.Loadout(*group()), U.Unlock(rehearse=rehearse, most=most)
                self.assertEqual(people.go(page, job)[0], 'finish', job.problem)
                self.assertEqual([name for name, _ in job.recalled + job.grown], [name for name, _ in expected])
                self.assertEqual(page.log, [] if rehearse else expected)

    def test_the_letters_held_after_buying(self):
        shop = shops.Shop({L.WEAPONS: [['裂魂', None, 3, False], ['烈焰孤沙', None, 12, False]]}, 999)
        job = P.Pursuit([aim('裂魂'), aim('烈焰孤沙')], named=True, real=True)
        job.forged(smith())
        for name, now, spent in (('裂魂', 10, 70), ('烈焰孤沙', 12, 70)):
            job.step()
            errand = Errand([L.WEAPONS], job.order(), [job.target.letter], rehearse=False)
            self.assertEqual(shops.go(shop, errand), 'finish', errand.problem)
            job.stocked(errand)
            self.assertEqual((job.target.name, job.held, job.spent), (name, now, spent))
            job.drop('')

    def test_the_limit_and_the_reserve_hold_for_all_purchases_together(self):
        for clues, reserve, paid in ((100, 0, [('裂魂', 7), ('烈焰孤沙', 3)]), (999, 950, [('裂魂', 5)])):
            shop = shops.Shop({L.WEAPONS: [['裂魂', None, 3, False], ['烈焰孤沙', None, 0, False]]}, 1000)
            job = P.Pursuit([aim('裂魂'), aim('烈焰孤沙')], named=True, real=True, clues=clues, reserve=reserve)
            job.forged(smith())
            for _ in range(2):
                self.assertEqual(job.step(), 'buy')
                errand = Errand([L.WEAPONS], job.order(), [job.target.letter], rehearse=False)
                self.assertEqual(shops.go(shop, errand), 'finish', errand.problem)
                job.stocked(errand)
                if job.target:
                    job.drop('')
            self.assertEqual(shop.paid, paid)


if __name__ == '__main__':
    unittest.main()
