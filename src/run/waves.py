"""左侧任务栏上的波次「x/y」。"""

import re

from src.run.observe import in_team

# 整行「保护目标波次0/2」，目标的名字有长有短，数字的位置不固定
WAVE_LINE = (0.012, 0.335, 0.18, 0.368)
# 一拍读一次太慢了，打的时候技能要按得准时
READ_EVERY = 0.5
NO_WAVE = -1


def read_wave(text):
    """「x/y」的 x。「已击败敌人：0/100」也在这一行，波次没有那么多。"""
    found = re.search(r'(\d)/\d(?!\d)', text)
    return int(found[1]) if found else None


class Waves:
    """current 是最近读到的波次，没开打或读不出来时是 NO_WAVE。读不出的那一拍保留上一次的值。"""

    def __init__(self, dev, clock, log=None):
        self.dev = dev
        self.clock = clock
        self.log = log or (lambda msg: None)
        self.reset()

    def reset(self):
        self.current = NO_WAVE
        self.read_at = float('-inf')

    def read(self):
        now = self.clock()
        if now - self.read_at < READ_EVERY:
            return self.current
        self.read_at = now
        img = self.dev.frame()
        if not in_team(self.dev, img):
            return self.current
        wave = read_wave(self.dev.read_line(img, WAVE_LINE, threshold=0.3))
        if wave is not None and wave != self.current:
            self.current = wave
            self.log(f"当前波次：{wave}")
        return self.current

    def started(self, timeout):
        """等到读出波次；到点了还是 NO_WAVE 就返回 False。"""
        self.current = NO_WAVE
        end = self.clock() + timeout
        while self.read() == NO_WAVE:
            if self.clock() >= end:
                return False
            self.dev.sleep(0.2)
        return True
