"""驱离、驱逐和避险：开局先复位角色，之后一直放技能，游戏自己结算。

避险要攒满血清，血清是在附近打怪攒的，所以和驱离一样站着打就行。驱逐的敌人有时会卡在地图里
出不来，这是游戏的问题；进度一直不动就放弃这一局重开。
"""

import re

# 任务栏里进度那一行（「已驱逐敌人：24/40」「血清 0%」）
PROGRESS_BOX = (0.0, 0.32, 0.2, 0.38)
PROGRESS_EVERY = 5
# 复位后贴着墙，先往前挪一点
AFTER_RESET_WALK = 0.5


class Expulsion:
    names = ('驱离', '驱逐', '避险')
    # 每轮打完都出一次结算界面，不弹轮次弹窗
    result_each_round = True

    def __init__(self, kit):
        self.kit = kit
        self.clock = kit.clock
        self.restart_timer()

    def restart_timer(self):
        self.since = self.clock()
        self.progress, self.pending, self.read_at = None, None, 0

    def begin(self):
        kit = self.kit
        kit.skills.reset()
        # 刚进局内的一两秒里按 ESC 不出菜单，复位角色会因为找不到菜单出错
        kit.dev.sleep(2)
        if not kit.mission.reset_position():
            kit.give_up("开局站位调整失败，放弃本局")
            return False
        kit.dev.key('w', hold=AFTER_RESET_WALK)
        self.restart_timer()
        return True

    def next_round(self):
        # 每一轮的进度从头算；有的地图上进度一直读不出来，不从头计时就会在第三轮左右被当成卡住
        self.restart_timer()

    def tick(self):
        """超时按进度算：进度在变就一直打，「超时时间」秒都没变才放弃。"""
        kit = self.kit
        if self.clock() - self.read_at >= PROGRESS_EVERY:
            self.read_at = self.clock()
            reading = self.read_progress()
            # 数字本身读不准（「4/40」会读成 4140），只看它变没变；新的读数连着两次一样才算进度，偶尔读错一次不算
            if reading is not None and reading != self.progress:
                if reading == self.pending:
                    self.progress, self.since, self.pending = reading, self.clock(), None
                else:
                    self.pending = reading
            elif reading == self.progress:
                self.pending = None
        if self.clock() - self.since >= kit.settings.get("超时时间", 120):
            kit.give_up(f"战斗进度长时间未变化（{self.progress}），放弃本局" if self.progress else "长时间未识别到战斗进度，放弃本局")
            return False
        kit.skills.tick()
        return True

    def read_progress(self):
        digits = re.findall(r'\d', ''.join(i['t'] for i in self.kit.text_in(PROGRESS_BOX)))
        return ''.join(digits) or None

    def shows(self, region, text):
        return any(text in i['t'] for i in self.kit.text_in(region))
