"""反作弊报错：任何时候看到它都立刻停下，什么都不再发给游戏，也不重试。"""

import threading

KEYS = ('4331003', '1-1812', 'securitycomponent', '安全组件', '反作弊')
# 弹窗在画面中间；聊天框和跑马灯在边上，别人说一句「反作弊」不算
REGION = (0.2, 0.2, 0.8, 0.8)

# 出现过一次就一直亮着，重新启动程序才会灭。智能体看它决定还能不能动
tripped = threading.Event()


class AntiCheat(Exception):
    def __init__(self, texts):
        self.texts = list(texts)
        super().__init__('检测到游戏反作弊报错，已停止运行')


def found(texts):
    joined = ''.join(''.join(texts).split()).lower()
    return any(k in joined for k in KEYS)


def check(items):
    """items 是整帧的 OCR 结果；画面中间有反作弊报错时抛 AntiCheat。"""
    x0, y0, x1, y1 = REGION
    texts = [i['t'] for i in items if x0 <= i['x'] <= x1 and y0 <= i['y'] <= y1]
    if found(texts):
        tripped.set()
        raise AntiCheat(texts)
