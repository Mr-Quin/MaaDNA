"""导航层对外的接口：不管游戏现在在哪个界面，把它带到目标界面，然后交还控制。

    nav = Nav(OkScriptDevice(task))
    nav.go(Nightbook(65, row=2))   # 从任意界面出发，包括局内
    ...功能从开始界面接手...

路上遇到正在进行的一局时，在不损失奖励的时机离开：轮次弹窗撤离、结算界面退出，
或者在本局还没有任何奖励时放弃。
"""

import os
from dataclasses import dataclass, field

from src.nav import screens as S
from src.nav import text_zh as T
from src.nav.graph import NavError
from src.nav.navigator import Navigator

CACHE_PATH = os.path.join('configs', 'nav_cache.json')
ELEMENT_TAPS = 4
ELEMENT_MISSES = 8


@dataclass
class State:
    screen: str
    info: dict = field(default_factory=dict)

    @property
    def in_run(self):
        return self.screen in S.IN_RUN or (self.screen in S.POPUPS and not self.info.get('before_run'))


class Nav:
    def __init__(self, backend, log=None, cache_path=None, tell=None, sign_in=None):
        """tell 用来告诉用户要等什么，默认只记日志。

        sign_in 在游戏停在登录界面时调用，等到用户登录才返回，等不到时抛出 NavError。不给时只等一会儿。
        cache_path：跨导航保存数据的文件，比如夜航手册各等级的行名，省掉每次把列表滚到顶部。
        """
        self.b = backend
        self.log = log or (lambda msg: None)
        self.tell, self.sign_in = tell, sign_in
        self.cache_path = cache_path
        self.atlas = S.load_atlas()

    def where(self):
        screen, info = S.classify(self.b.read(), self.atlas)
        return State(screen, info)

    def go(self, target, max_steps=40):
        """从任意界面到达 target；做不到时抛出 NavError。"""
        nav = Navigator(self.b, target, log=self.log, atlas=self.atlas, cache_path=self.cache_path, tell=self.tell, sign_in=self.sign_in)
        if not nav.run(max_steps=max_steps):
            raise NavError('未能打开%s，请手动返回大世界后重试' % target)

    def dismiss_popup(self):
        """关掉盖在画面上、不用离开当前界面就能关的提示；关了返回 True。"""
        state = self.where()
        if state.screen != 'letters_refreshed' or not state.info['confirm']:
            return False
        self.log('  关闭委托密函刷新提示')
        self.tap(state.info['confirm']['x'], state.info['confirm']['y'])
        return True

    def tap(self, x, y):
        before = self.b.thumb()
        self.b.click(x, y)
        self.b.settle(before)

    def set_element(self, name):
        """在开始界面选好敌人属性并读回确认；它决定这一局掉哪种属性的材料。

        刚打完一局回到开始界面时，那一排要过几秒才读得出来，所以读不出时先等一等。
        """
        taps = misses = 0
        while True:
            state = self.where()
            now = state.info.get('element')
            if state.screen != 'start':
                raise NavError('未找到敌人属性选项，请返回大世界后重试')
            if now == name:
                return
            if now is None:
                misses += 1
                if misses > ELEMENT_MISSES:
                    raise NavError('无法识别当前选中的敌人属性')
                self.b.sleep(0.5)
                continue
            if taps == ELEMENT_TAPS:
                raise NavError('无法将敌人属性设为「%s」' % name)
            taps += 1
            self.log('  切换敌人属性：%s → %s' % (now, name))
            self.tap(S.ELEMENT_XS[T.ELEMENTS.index(name)], S.ELEMENT_Y)

    def set_auto_rounds(self, n):
        """在开始界面把自动轮次关掉（n=0）或打开并设成 n，并读回确认。

        游戏只在从这个界面开局时保存设置，所以调用方设完要接着开局。
        """
        tapped = False
        for _ in range(15):
            state = self.where()
            info = state.info
            if state.screen != 'start' or info.get('auto_on') is None:
                raise NavError('未找到自动轮次设置，请返回大世界后重试')
            if info['auto_on'] != (n > 0):
                self.log('  %s自动轮次' % ('开启' if n else '关闭'))
                self.tap(*info['auto_switch'])
                continue
            cur, y = info['auto_rounds'], info['auto_buttons_y']
            if n == 0 or cur == n:
                return
            if cur is None:
                raise NavError('自动轮次已开启，无法识别当前轮数')
            # 两端的按钮直接跳到 1 或 99；离得远先点一下滑条上目标的位置，剩下的用加减按钮补。
            # 拖滑块不行：从 1 拖出去会一直滑到 99
            if n in (1, 99):
                self.tap(S.AUTO_MIN_X if n == 1 else S.AUTO_MAX_X, y)
            elif abs(n - cur) > 2 and not tapped:
                tapped = True
                self.log('  调整自动轮次：%d → %d' % (cur, n))
                self.tap(S.auto_slider_x(n), y)
            elif min(n - 1, 99 - n) + 1 < abs(n - cur):
                self.tap(S.AUTO_MIN_X if n - 1 <= 99 - n else S.AUTO_MAX_X, y)
            else:
                for _ in range(min(abs(cur - n), 10)):
                    self.b.click(S.AUTO_PLUS_X if n > cur else S.AUTO_MINUS_X, y)
                    self.b.sleep(0.12)
        raise NavError('无法将自动轮次设为 %d' % n)
