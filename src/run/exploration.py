"""探险：走到「操作装置」，按交互键打开机关，再按 F 快速破解，之后和避险一样打怪攒满血清。

装置只在开局时操作一次；之后每一轮之间只有轮次弹窗和选密函，开着自动轮次时游戏自己处理。
"""

from src.run.expulsion import PROGRESS_BOX, Expulsion
from src.walk.approach import PROMPT_BOX, head_for, nudge, prompted
from src.walk.marker_walk import MarkerWalk

OPEN_WAIT = 3
# 机关界面右下角的「快速破解」按钮，按 F；破解后中间显示「破解成功」
QUICK_SOLVE_BOX = (0.75, 0.82, 0.95, 0.91)
QUICK_SOLVE = '快速破解'
SOLVED_BOX = (0.6, 0.45, 0.85, 0.55)
SOLVED = '破解成功'
# 打开装置后任务栏才有「血清 0%」
SERUM = '血清'


class Exploration(Expulsion):
    names = ('探险',)
    result_each_round = False
    # 每局的地图都是新拼的，这局走不到装置，下一局多半换了个能走到的布局
    max_give_ups = 8

    def begin(self):
        kit = self.kit
        kit.skills.reset()
        kit.dev.sleep(2)
        if self.shows(PROGRESS_BOX, SERUM):
            # 装置已经操作过（比如接手一局打到一半的），直接打怪攒血清
            kit.log("装置已启动，继续收集血清")
            self.restart_timer()
            return True
        walker = self.walker()
        seen = walker.wait_for_marker(timeout=10)
        if seen is None:
            kit.give_up("未找到装置标记，放弃本局")
            return False
        head_for(kit.dev, walker, seen)
        if not self.operate(walker):
            kit.dev.snapshot("explore_operate_failed")
            kit.give_up("装置操作失败，放弃本局")
            return False
        self.restart_timer()
        return True

    def walker(self):
        return MarkerWalk(self.kit.dev, self.kit.keys['dodge'], self.clock)

    def operate(self, walker):
        kit = self.kit
        if not nudge(kit.dev, walker, lambda: prompted(kit.text_in(PROMPT_BOX)) and self.open()):
            return False
        kit.log("快速破解")
        return kit.until(
            lambda: self.shows(SOLVED_BOX, SOLVED) or not self.shows(QUICK_SOLVE_BOX, QUICK_SOLVE), 6, act=lambda: self.press('f')
        )

    def open(self):
        self.kit.log("操作装置")
        return self.kit.until(
            lambda: self.shows(QUICK_SOLVE_BOX, QUICK_SOLVE), OPEN_WAIT, act=lambda: self.press(self.kit.keys['interact'])
        )

    def press(self, key):
        self.kit.dev.key(key)
        # 按完要等界面反应
        self.kit.dev.sleep(1)
