"""局外和轮次之间的按钮：开局或再次进行、委托手册、密函、密函奖励、撤离，以及这一局输没输。

认界面用和 observe 同一套模板，点哪里用 1600x900 基准的 COORD。点了不算数，界面换掉了才算，
没换就接着点，到时间还没换就抛 MissionStuck。

settings 是「全局任务设定」那一页的设置（委托手册、密函奖励偏好）。
"""

import re
import time

from src.device.base import Screen
from src.dna_ui.Defs import COORD, DISCRIMINATORS, REF_HEIGHT, REF_WIDTH, REWARD_COUNT_BOX, REWARD_SELECTED_BOX, Ui
from src.inventory.letters import alike
from src.nav import screens as S
from src.nav import text_zh as T
from src.run.observe import in_team

LETTER_REWARD_DEFAULT = "默认选择"
LETTER_REWARD_COUNT_ZERO = "持有数为0"
LETTER_REWARD_COUNT_MIN = "持有数最少"
LETTER_REWARD_COUNT_MAX = "持有数最多"
LETTER_REWARD_WAIT_USER = "等待用户选择"

NO_MANUAL = "不使用"
ACTION_TIMEOUT = 15
# 要人自己选密函或奖励时，等这么久
USER_WAIT = 300
USER_TIMEOUT = f'{USER_WAIT // 60} 分钟内未选择密函奖励，本局无法继续。无人值守时，请将「密函奖励」改为其他选项'
CHECK_EVERY = 0.2
NAME_READS = 4
# 点了一种密函以后没有选中时，最多点这么多次
SELECT_TRIES = 5
# 选中「不使用」时，写名称的地方是「无法获得密函奖励」
NO_LETTER = '奖'
SWAP_READS = 2
# 长名称分两行，两行的中心相差超过这么多
LINE = 0.015
# 黑条的亮度在 40 以下，没有黑条的卡片在 140 以上
COUNT_STRIP = 90
RESULT_TITLE = (0.03, 0.54, 0.16, 0.67)
TITLE_WAIT = 5

# 设置里的页签只有图标，选中的那个下面才写着名字；「其他」是最后一个
SETTINGS = '设置'
OTHER_TAB = (0.351, 0.028)
OTHER_TAB_NAME = ('其他', (0.3, 0.05, 0.4, 0.1))
RESET_BUTTON = '复位角色'
RESET_ASK = '尝试重置角色位置'


class MissionStuck(Exception):
    pass


def ref(x, y):
    return x / REF_WIDTH, y / REF_HEIGHT


def ref_box(x0, y0, x1, y1):
    return x0 / REF_WIDTH, y0 / REF_HEIGHT, x1 / REF_WIDTH, y1 / REF_HEIGHT


def search_region(label):
    return ref_box(*DISCRIMINATORS[label][0])


class MissionControl:
    def __init__(
        self,
        dev,
        settings,
        log=None,
        clock=time.time,
        timeout=ACTION_TIMEOUT,
        ask=None,
        tell=None,
        letter_rank=None,
        letters=None,
        only=None,
    ):
        """ask 用来请用户马上到游戏里操作，tell 用来告诉用户做了什么，默认都只记日志。letter_rank(名称) 小的密函先用，不给时用第一个。

        letters 是上次读到的密函名称，几局共用一个列表就不用每局重新读。
        only(名称) 说这种密函能不能用，认不出是什么时返回 None。不给时都能用。
        """
        self.dev = dev
        self.settings = settings
        self.log = log or dev.log
        self.ask = ask or self.log
        self.clock = clock
        self.timeout = timeout
        self.tell = tell or self.log
        self.letter_rank = letter_rank
        self.letters = [] if letters is None else letters
        self.only = only

    # ---- 看 ----

    def shows(self, *labels):
        img = self.dev.frame()
        return any(self.dev.find(img, label, search_region(label)) for label in labels)

    def start_screen(self):
        return self.shows(Ui.START_SCREEN_START, Ui.START_SCREEN_START_2)

    def manual_popup(self):
        return self.shows(Ui.MANUAL_SELECT_NOT_USE)

    def letter_popup(self):
        return self.shows(Ui.LETTER_SELECT_NOT_USE)

    def letter_reward_popup(self):
        return self.shows(Ui.LETTER_REWARD_CONFIRM)

    def result_again(self):
        return self.shows(Ui.RESULT_AGAIN_BTN)

    def retreat_button(self):
        return self.shows(Ui.ACTION_DIALOG_RETREAT)

    def past_start(self):
        """开局之后的下一步：手册弹窗、密函弹窗，或者开着游戏内自动确认时直接进了局。"""
        return self.manual_popup() or self.letter_popup() or self.in_run()

    def in_run(self):
        return in_team(self.dev, self.dev.frame())

    def text_in(self, img, box):
        # 1600x900 下持有数的字只有 16px 高，整帧识别会漏，放大到 1600 宽时的两倍再读
        scale = max(1.0, 2.0 * REF_WIDTH / img.shape[1])
        return self.dev.ocr_region(Screen(img, []), *box, scale=scale)

    def lost(self):
        """结算界面左下角写着「再接再厉」；赢了的那一局写的是「委托完成」。

        结算界面认出来时标题还没淡入，等标题出来再判断；一直没出来就当打完了。
        """
        title = []

        def shown():
            title[:] = [i['t'] for i in self.text_in(self.dev.frame(), RESULT_TITLE)]
            return any(w in t for t in title for w in ('再接再厉', '委托完成'))

        self.until(shown, timeout=TITLE_WAIT)
        return any('再接再厉' in t for t in title)

    # ---- 等 ----

    def until(self, cond, timeout=None, act=None):
        """cond 成立返回 True；每次不成立先做 act 再等一会。"""
        end = self.clock() + (self.timeout if timeout is None else timeout)
        while True:
            if cond():
                return True
            if self.clock() >= end:
                return False
            if act:
                act()
            self.dev.sleep(CHECK_EVERY)

    def must(self, cond, what, timeout=None, act=None):
        if not self.until(cond, timeout, act):
            raise MissionStuck(what)

    def tap(self, x, y):
        self.dev.click(*ref(x, y))

    # ---- 做 ----

    def start(self):
        """开始界面点开始，结算界面点再次进行，等到下一步出来。"""
        end = self.clock() + self.timeout
        clicked = False
        while self.clock() < end:
            if self.start_screen():
                self.tap(*COORD.START_SCREEN_BTN)
            elif self.result_again():
                self.tap(*COORD.RESULT_AGAIN)
            elif self.past_start():
                return
            else:
                self.dev.sleep(CHECK_EVERY)
                continue
            clicked = True
            if self.until(self.past_start, timeout=2):
                return
        raise MissionStuck('点击「开始」或「再次进行」后界面未切换' if clicked else '未找到「开始」或「再次进行」按钮')

    def drop_rate(self, between_rounds=False, round_now=0):
        """委托手册：按设置点一格，再点确认直到弹窗关掉。

        开局前的弹窗是「取消 / 开始挑战」两个按钮，轮次之间的只有居中的「确认选择」，判据长得一样，
        所以要调用方说是哪一种。round_now 是已经打完的轮次，按「委托手册指定轮次」挑下一轮用不用。
        """
        self.dev.sleep(0.5)
        item = self.manual_item(between_rounds, round_now)
        if item:
            self.tap(*COORD.MANUAL_ITEM[item])
            self.log(f"使用委托手册「{item}」")
            self.dev.sleep(0.25)
        confirm = COORD.MANUAL_CONFIRM_NEXT if between_rounds else COORD.MANUAL_CONFIRM
        self.must(lambda: not self.manual_popup(), '委托手册弹窗未关闭', act=lambda: self.tap(*confirm))

    def manual_item(self, between_rounds, round_now):
        item = self.settings.get("委托手册", NO_MANUAL)
        if item == NO_MANUAL or item not in COORD.MANUAL_ITEM:
            return None
        rounds = [int(n) for n in re.findall(r'\d+', str(self.settings.get("委托手册指定轮次", "")))]
        if rounds:
            upcoming = round_now + 1 if between_rounds else 1
            if between_rounds and round_now == 0 or upcoming not in rounds:
                return None
        return item

    def letter(self, between_rounds=False):
        """选一种密函。确认按钮的模板在实拍帧上过不了阈值，直接点坐标，开局前和轮次之间位置不同。"""
        if not self.letter_popup():
            return
        self.dev.sleep(0.1)
        self.confirm_letter(self.best_letter() if self.letter_rank else 0, between_rounds)

    def allowed_letter(self):
        """开局前，能用的密函里该用第几种，以及持有几张。一种都不能用时返回 (None, 0)。"""
        best = self.best_letter()
        if not self.letters or not self.only(self.letters[best]):
            return None, 0
        return best, self.letter_count(best)

    def refuse_letter(self):
        """两轮之间，选中的密函用完后游戏会自己换成别的。换成了不能用的就改选「不使用」，返回有没有改。"""
        name = self.letter_name()
        # 转盘淡入时会读错，连着几次读到一样的才算
        for _ in range(SWAP_READS):
            if not name or self.may_use(name):
                return False
            self.dev.sleep(0.2)
            if self.letter_name() != name:
                return False
        self.confirm_letter(-1, True)
        return True

    def may_use(self, name):
        """认不出是什么的名称，按开局前读到的那几种里最像的算。"""
        found = self.only(name)
        if found is None:
            close = [other for other in self.letters if alike(name, other)]
            found = bool(close) and all(self.only(other) for other in close)
        return bool(found)

    def confirm_letter(self, n, between_rounds=False):
        """n 是第几种密函，-1 是「不使用」。只能用指定的密函时，没有选中就不确认。"""
        for _ in range(SELECT_TRIES):
            self.tap(*self.letter_cell(n))
            self.dev.sleep(0.3)
            if not self.only or self.selected(n):
                break
        else:
            raise MissionStuck('点击密函后选中的密函未切换')
        self.close_letters(between_rounds)

    def keep_letter(self):
        """两轮之间的窗口没有自己关掉时，选中的能用就用它，不能用就改选「不使用」。返回有没有用。"""
        name = self.letter_name()
        if name and self.may_use(name):
            self.close_letters(True)
            return True
        self.confirm_letter(-1, True)
        return False

    def close_letters(self, between_rounds):
        confirm = COORD.LETTER_INGAME_CONFIRM if between_rounds else COORD.LETTER_CONFIRM

        def press():
            self.tap(*confirm)
            self.dev.sleep(1)

        self.must(lambda: not self.letter_popup(), '密函弹窗未关闭', act=press)

    def selected(self, n):
        name = self.letter_name()
        return NO_LETTER in name if n < 0 else bool(name) and self.may_use(name)

    def letter_cell(self, n):
        """第 n 种密函在哪里，从 0 数起。最前面的一格是「不使用」。"""
        x0, y0, x1, y1 = COORD.LETTER_FIRST
        return (x0 + x1) / 2 + n * COORD.LETTER_STEP, (y0 + y1) / 2

    def best_letter(self):
        """最该用的是第几种密函。种数没变、名称也都读出来过时沿用，点开后核对一遍。"""
        held = self.held_letters()
        if not held:
            self.letters.clear()
            return 0
        if len(self.letters) == held and all(self.letters):
            best = self.best_of(self.letters)
            if self.opened_letter(best, self.letters[best]) == self.letters[best]:
                return best
        self.letters[:] = [self.opened_letter(n) for n in range(held)]
        best = self.best_of(self.letters)
        if not self.only or self.only(self.letters[best]):
            used = f'「{self.letters[best]}」' if self.letters[best] else f'第 {best + 1} 种'
            self.tell(f"使用{used}密函（持有：{'、'.join(name or '名称未识别' for name in self.letters)}）")
        return best

    def best_of(self, names):
        return min(range(len(names)), key=lambda n: self.letter_rank(names[n]))

    def held_letters(self):
        """第一排里持有几种密函。只有 1 张时那个「1」读不出来，所以看写张数的黑条在不在。"""
        self.dev.sleep(0.5)
        scr = Screen(self.dev.frame(), [])
        x0, y0, x1, y1 = COORD.LETTER_COUNT
        held = 0
        while held < COORD.LETTERS_IN_ROW:
            right = held * COORD.LETTER_STEP
            if scr.brightness(*ref_box(x0 + right, y0, x1 + right, y1)) > COUNT_STRIP:
                break
            held += 1
        return held

    def letter_count(self, n):
        """第 n 种密函的张数。读不出来时当作 1 张，这样不会多用。"""
        x0, y0, x1, y1 = COORD.LETTER_COUNT
        right = n * COORD.LETTER_STEP
        found = self.text_in(self.dev.frame(), ref_box(x0 + right, y0, x1 + right, y1))
        text = ''.join(i['t'] for i in found).strip()
        return max(1, int(text)) if re.fullmatch('[0-9]{1,4}', text) else 1

    def opened_letter(self, n, expected=None):
        """点开第 n 种密函，返回名称。刚点完时写的还是上一种，等它换掉或者变成 expected。"""
        before = name = self.letter_name()
        self.tap(*self.letter_cell(n))
        for _ in range(NAME_READS):
            self.dev.sleep(0.3)
            name = self.letter_name()
            if name and (name != before or name == expected):
                break
        return name

    def letter_name(self):
        """转盘中间写着的名称，前面有「密函：」。冒号常常读不出来，「函」也会读错。"""
        items = self.text_in(self.dev.frame(), ref_box(*COORD.LETTER_NAME))
        top = min((i['y'] for i in items), default=0)
        text = ''.join(i['t'] for i in sorted(items, key=lambda i: (i['y'] > top + LINE, i['x'])))
        return re.sub(r'^.*?(密函\W*|[：:])', '', text).strip()

    def letter_reward(self):
        strategy = self.settings.get("密函奖励偏好", LETTER_REWARD_DEFAULT)
        if strategy == LETTER_REWARD_WAIT_USER:
            self.ask(f'请在 {USER_WAIT // 60} 分钟内到游戏中选择密函奖励')
            self.must(lambda: not self.letter_reward_popup(), USER_TIMEOUT, timeout=USER_WAIT)
        else:
            if strategy in (LETTER_REWARD_COUNT_ZERO, LETTER_REWARD_COUNT_MIN, LETTER_REWARD_COUNT_MAX):
                self.pick_reward(strategy)
            self.must(lambda: not self.letter_reward_popup(), '密函奖励弹窗未关闭', act=lambda: self.tap(*COORD.LETTER_REWARD_CONFIRM))
        self.dev.sleep(0.1)

    def reward_counts(self, tries=3):
        """三个奖励的持有数。卡片刚出来时在做淡入动画，先等一秒。"""
        self.dev.sleep(1)
        for _ in range(tries):
            img = self.dev.frame()
            counts = []
            for box in REWARD_COUNT_BOX:
                found = [m for i in self.text_in(img, ref_box(*box)) if (m := re.search(r'\d+', i['t']))]
                if not found:
                    break
                counts.append(int(found[0].group()))
            if len(counts) == len(REWARD_COUNT_BOX):
                return counts
            self.dev.sleep(1)
        raise MissionStuck('无法识别密函奖励的持有数')

    def pick_reward(self, strategy):
        counts = self.reward_counts()
        self.log(f"各项密函奖励的持有数：{'、'.join(map(str, counts))}")
        if strategy == LETTER_REWARD_COUNT_ZERO:
            index = next((i for i, n in enumerate(counts) if n == 0), None)
            if index is None:
                self.log("未找到持有数为 0 的奖励，保留默认选择")
                return
        elif strategy == LETTER_REWARD_COUNT_MIN:
            index = counts.index(min(counts))
        else:
            index = counts.index(max(counts))
        self.log(f"按「{strategy}」选择第 {index + 1} 项奖励（持有数：{counts[index]}）")
        x0, y0, x1, y1 = REWARD_COUNT_BOX[index]
        # 点持有数那一条；点卡片中间的图案只会弹出物品详情
        self.must(
            lambda: self.reward_selected(index),
            f'未能选中第 {index + 1} 项奖励',
            timeout=10,
            act=lambda: (self.tap((x0 + x1) / 2, (y0 + y1) / 2), self.dev.sleep(0.3)),
        )

    def reward_selected(self, index):
        img = self.dev.frame()
        return self.dev.find(img, 'reward_selected', ref_box(*REWARD_SELECTED_BOX[index]), threshold=0.9)

    def retreat(self):
        """轮次弹窗点撤离，等弹窗关掉、离开局内。"""
        self.must(self.retreat_button, '未找到「撤离」按钮')
        self.must(lambda: not self.retreat_button(), '点击「撤离」后界面无响应', act=lambda: self.tap(*COORD.ACTION_RETREAT))
        self.dev.sleep(1)
        self.must(lambda: not self.in_run(), '撤离后仍在局内')

    def close_menu(self):
        self.dev.key('esc')

    # ---- 局内菜单 ----

    def menu(self):
        """局内菜单开着时返回它上面的按钮（见 nav 的 dungeon_menu），没开时为 None。"""
        hit = S.detect_dungeon_menu(self.dev.read(), None)
        return hit[1] if hit else None

    def open_menu(self):
        # 刚按过 Esc 时菜单还在淡入，按得太勤会把刚打开的菜单又关掉
        found = {}

        def look():
            found['menu'] = self.menu()
            return found['menu'] is not None

        def press():
            self.dev.key('esc')
            self.until(look, timeout=2)

        self.must(look, '无法打开局内菜单', act=press)
        return found['menu']

    def reset_position(self):
        """局内菜单 → 设置 → 其他 → 复位角色 → 确定，回到局内。回不到局内时返回 False。"""
        menu = self.open_menu()
        if menu['settings'] is None:
            raise MissionStuck('未能在局内菜单中识别「设置」按钮')
        # 标题会和旁边的按键提示读成一处，比如「设置Q」
        self.must(
            lambda: self.dev.read().first(SETTINGS, (0, 0, 0.15, 0.06)),
            '无法打开设置界面',
            act=lambda: (self.dev.click(menu['settings']['x'], menu['settings']['y']), self.dev.sleep(1)),
        )
        name, region = OTHER_TAB_NAME
        self.must(
            lambda: self.dev.read().first(name, region),
            '无法切换到「其他」页签',
            act=lambda: (self.dev.click(*OTHER_TAB), self.dev.sleep(0.5)),
        )
        button = self.dev.read().first(RESET_BUTTON)
        if button is None:
            raise MissionStuck('「其他」页签中未找到「复位角色」按钮')
        self.must(
            lambda: self.dev.read().first(RESET_ASK),
            '点击「复位角色」后未出现确认弹窗',
            act=lambda: self.dev.click(button['x'], button['y']),
        )
        self.must(lambda: not self.dev.read().first(RESET_ASK), '角色复位确认弹窗未关闭', act=self.press_confirm)
        return self.until(self.in_run, timeout=10)

    def press_confirm(self):
        hits = self.dev.read().find(T.CONFIRM)
        if hits:
            self.dev.click(hits[-1]['x'], hits[-1]['y'])

    def give_up(self):
        """局内菜单里放弃挑战，再确认结束。之后回到哪个界面由调用方去等。"""
        menu = self.open_menu()
        self.dev.click(menu['give_up']['x'], menu['give_up']['y'])
        confirm = {}

        def asked():
            hit = S.detect_exit_confirm(self.dev.read(), None)
            confirm['item'] = hit[1]['confirm'] if hit else None
            return confirm['item'] is not None

        self.must(asked, '点击「放弃挑战」后未出现确认弹窗')
        self.must(
            lambda: S.detect_exit_confirm(self.dev.read(), None) is None,
            '结束挑战确认弹窗未关闭',
            act=lambda: confirm['item'] and self.dev.click(confirm['item']['x'], confirm['item']['y']),
        )
