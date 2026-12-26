"""按铸造清单决定：哪些武器不用刷密函就能铸造，其余的还差什么。只看数据，不碰画面。

武器的专用部件每种只要一个，来自这把武器的密函。其余材料是几把武器共用的，密函里没有。
"""

from src.inventory.letters import same
from src.nav.text_zh import han


def recipe_for(name, recipes):
    """名称对应的武器配方。两边都是从画面上读的，可能差一个字；有两个都像时不猜。"""
    exact = [r for r in recipes if r['name'] == name] or [r for r in recipes if han(name) and han(r['name']) == han(name)]
    close = exact or [r for r in recipes if same(r['name'], name) or one_off(r['name'], name)]
    return close[0] if len(close) == 1 else None


def one_off(a, b):
    """三个字以上的名称只有一个字不同。"""
    a, b = han(a), han(b)
    return len(a) == len(b) >= 3 and sum(x != y for x, y in zip(a, b)) == 1


def parts(recipe):
    return [c for c in recipe['costs'] if c['need'] == 1]


def unread(recipe):
    return recipe['plans'] is None or any(None in (c['have'], c['need']) for c in recipe['costs'])


def lacking(recipe):
    """武器还差的东西：[(名称, 差几个)]。有没读出来的数时返回 None。"""
    if unread(recipe):
        return None
    missing = [('设计稿', 1)] if recipe['plans'] == 0 else []
    own = 0
    for cost in recipe['costs']:
        if cost['have'] < cost['need']:
            if cost.get('name'):
                missing.append((cost['name'], cost['need'] - cost['have']))
            elif cost['need'] == 1:
                own += 1
            else:
                missing.append(('未识别的材料', cost['need'] - cost['have']))
    return missing + ([('专用部件', own)] if own else [])


def unowned(recipes):
    """没有的武器：(现在就能铸造的, 还不能铸造的)，后者差得少的在前。"""
    new = [r for r in recipes if r['owned'] == 0]
    rest = [r for r in new if r['ready'] is False and not unread(r)]
    return [r for r in new if r['ready']], sorted(rest, key=lambda r: len(lacking(r)) + steps(r))


def together(recipes):
    """每个都够的配方，按顺序一起铸造能做几个，以及不够分的共用材料 [(名称, 持有数, 每个要几个)]。

    有共用材料不知道是哪一种时，算不出能做几个，返回 None。
    """
    if any(c['need'] != 1 and not c.get('name') for r in recipes for c in r['costs']):
        return None, []
    left, made, tight = {}, 0, {}
    for recipe in recipes:
        shared = [c for c in recipe['costs'] if c['need'] != 1 and c['have'] is not None]
        scarce = [c for c in shared if left.get(c['name'], c['have']) < c['need']]
        if scarce:
            tight.update({c['name']: (c['name'], c['have'], c['need']) for c in scarce})
            continue
        made += 1
        for c in shared:
            left[c['name']] = left.get(c['name'], c['have']) - c['need']
    return made, list(tight.values())


def steps(recipe):
    """密函能给的还差几样：设计稿和专用部件。"""
    return (recipe['plans'] == 0) + sum(c['have'] < 1 for c in parts(recipe))


def letters_left(name, recipes):
    """这把武器的密函还能补上几样东西，0 是不用再刷。没有读到、没读全或者数字和按钮对不上时返回 None。"""
    recipe = recipe_for(name, recipes)
    if recipe and recipe.get('making'):
        return 0
    if not recipe or recipe['ready'] is None or not parts(recipe) or not (recipe['ready'] or lacking(recipe)):
        return None
    return steps(recipe)
