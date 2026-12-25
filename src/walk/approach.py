"""跟着目标标记走到装置前，直到右边出现交互提示。探险和沉浸式戏剧的装置都是这样开的。"""

from src.walk.marker_walk import STEER

# 走到装置前时右边出现的「F ▸ 操作」提示。标记旁的「操作装置」也会落进这个框，
# 被队友图标挡住后半截时读出来也是「操作」
PROMPT_BOX = (0.55, 0.45, 0.85, 0.55)
PROMPT = '操作'
# 标记显示 2 米时提示还没出来，要再往前挪一点
ARRIVE_METRES = 2
# 冲刺到这么近就停，剩下的一步步挪；一直冲会冲过装置或者被旁边的东西挡住
SPRINT_UNTIL = 5
NUDGES = 20
# 标记偏得比这还多时只转不走。装置在身后时标记贴在人物旁边，看着只偏一点，边走边转会越走越远
TURN_ONLY = 0.1
# 一步之前最多转这么多次
TURNS = 8
# 跳过一次还没变近，轮流往两边让
ASIDE = (('d', 0.6), ('a', 1.2))
# 不冲刺时每秒走这么多米。按剩下的距离决定走多久，步子太大会冲过装置
WALK_SPEED = 5
SHORT_STEP, LONG_STEP = 0.2, 0.8


# 这几张图探险和沉浸式戏剧共用，开局时标记落在画面上的位置（比例框）各不相同
MAPS = {'平地': (0.44, 0.28, 0.49, 0.34), '高台': (0.29, 0.54, 0.34, 0.62), '电梯': (0.50, 0.69, 0.56, 0.77)}
# 高台的装置在左前方，中间隔着一段断开的栏杆，朝标记直走会从断口掉下去。先直走这么多秒，过了栏杆再转
STRAIGHT_FIRST = {'高台': 6.5}


def which_map(x, y):
    """开局时标记在 (x, y)（占画面宽高的比例）是哪张图，认不出时 None。"""
    for name, (x0, y0, x1, y1) in MAPS.items():
        if x0 <= x <= x1 and y0 <= y <= y1:
            return name
    return None


def head_for(dev, walker, seen):
    """从开局的位置冲刺到装置附近。seen 是刚看到的标记。"""
    name = which_map(0.5 + seen[0] / 2, walker.last_y)
    if name in STRAIGHT_FIRST:
        dev.log(f'地图「{name}」，先直行再按标记前进')
        dev.key('w', hold=STRAIGHT_FIRST[name])
        dev.sleep(0.5)
        seen = walker.wait_for_marker(timeout=5) or seen
        # 边跑边转会先往前冲一段，先转好再跑
        seen = turn_to(dev, walker) or seen
    walker.run(seen, arrive=SPRINT_UNTIL)


def prompted(items):
    """PROMPT_BOX 里的文字是不是交互提示。"""
    return any(i['t'].strip().endswith(PROMPT) for i in items)


def nudge(dev, walker, reached):
    """一步步挪近装置，reached() 成立时返回 True。"""
    before, blocked = None, 0
    for _ in range(NUDGES):
        if reached():
            return True
        seen = turn_to(dev, walker)
        metres = seen[1] if seen else None
        stride = SHORT_STEP if metres is None else min(LONG_STEP, max(SHORT_STEP, (metres - 1) / WALK_SPEED))
        dev.log(f'靠近装置，距离 {metres} 米' if metres is not None else '靠近装置，距离未知')
        stuck = metres is not None and before is not None and metres >= before and metres > ARRIVE_METRES
        blocked = blocked + 1 if stuck else 0
        if blocked > 1:
            key, seconds = ASIDE[blocked % len(ASIDE)]
            dev.key(key, hold=seconds)
            dev.key('w', hold=stride)
        elif blocked:
            # 走了一步没有变近，多半是被台阶、矮墙挡住了，边跳边走
            dev.key_down('w')
            try:
                dev.key('space', hold=0.1)
                dev.sleep(stride)
            finally:
                dev.key_up('w')
        else:
            dev.key('w', hold=stride)
        before = metres
        dev.sleep(0.3)
    return False


def turn_to(dev, walker):
    """把标记转到正前方，返回最后看到的标记。"""
    for _ in range(TURNS):
        seen = walker.find(dev.frame())
        if not seen or abs(seen[0]) <= STEER:
            break
        walker.face(seen[0])
        dev.sleep(0.2)
        if abs(seen[0]) <= TURN_ONLY:
            break
    return seen
