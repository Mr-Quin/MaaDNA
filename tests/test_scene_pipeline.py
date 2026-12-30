# 用真正的 MaaFramework 从各种界面走到大世界、主菜单和主菜单里的几个界面，画面是假的
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import cv2
from maa.resource import Resource
from maa.tasker import Tasker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402
import custom  # noqa: E402
from custom import mission, notify, screen  # noqa: E402

from src.device import anticheat  # noqa: E402
from tests import test_abort_pipeline as abort  # noqa: E402
from tests.telling import Focus  # noqa: E402
from tests.test_abort_pipeline import ESC, around, drawn, kept  # noqa: E402
from tests.test_claim_pipeline import FAST  # noqa: E402
from tests.test_inventory_pipeline import Words, reading  # noqa: E402

LOST = '无法打开目标界面，任务已停止。请确认游戏语言为简体中文，并手动返回大世界后重试'
ABORT_LOST = '未能返回大世界。请手动退出当前界面'
FRAME = '任务失败时的画面：'
SIGNED_OUT = '游戏尚未登录，任务已停止。请手动登录游戏，然后重新运行任务'
VERSION = ('OS_Windows_Product_1.8.245.1', 128, 713)
SIGN_IN = drawn(41, ('登录', 640, 650), VERSION)
ALARM = {'t': '反作弊', 'x': 0.5, 'y': 0.5}


def red(shade, box, *words):
    """画了一块红色按钮的界面。"""
    img, items = drawn(shade, *words)
    cv2.rectangle(img, box[:2], box[2:], (30, 30, 160), -1)
    return img, items


def lasting(name, scene, then):
    """没有按键能跳过的画面，过一阵自己变成 then。"""
    names = [f'{name}{n}' for n in range(8)]
    return {at: (*scene, {'wait': after}) for at, after in zip(names, [*names[1:], then])}


# 主菜单里的入口，点开以后依次经过的界面
PAGES = {
    'SceneAnyEnterMap': ('地图', (202, 584), {'map': [('世界地图', 192, 20), ('区域地图', 410, 20)]}),
    'SceneAnyEnterForge': ('铸造', (202, 421), {'forge': [('铸造', 125, 20), ('全部', 182, 54), ('开始铸造', 695, 204)]}),
    'SceneAnyEnterGallery': ('陈列室', (202, 667), {'gallery': [('陈列室', 120, 19), ('物件', 895, 566), ('远程武器', 290, 270)]}),
    'SceneAnyEnterLoadout': ('整备', (120, 502), {'loadout': [('整备', 97, 19), ('角色', 182, 54), ('魔之楔', 988, 542)]}),
    'SceneAnyEnterLetterShop': (
        '商店',
        (195, 230),
        {
            'shop': [('商店', 120, 20), ('委托密函', 580, 61), ('购买', 988, 648)],
            'letters': [('商店', 120, 20), ('委托密函', 580, 61), ('角色', 270, 138), ('武器', 358, 138), ('魔之楔', 445, 138)],
        },
    ),
    'SceneAnyEnterWedgeBook': (
        '魔之匣',
        (120, 585),
        {
            'stages': [('魔之楔图鉴', 573, 95), ('魔之楔任务', 725, 95)],
            'wedges': [('魔之楔任务', 283, 95), ('魔之楔图鉴', 573, 95), ('近战同律武器', 828, 148), ('远程同律武器', 1018, 148)],
        },
    ),
}
# 先打开的不是要去的那一页时，点哪个页签
TABS = {'shop': (580, 61), 'stages': (573, 95)}


def places():
    """大世界、主菜单和主菜单里的界面。"""
    entries = [(name, *spot) for name, spot, _ in PAGES.values()]
    found = {
        'world': (*drawn(60, ('Lv.80', 80, 691)), {ESC: 'main'}),
        'main': (*drawn(70, ('UID', 100, 60), ('活动', 900, 300), *entries), {ESC: 'world'}),
    }
    for n, (_, spot, pages) in enumerate(PAGES.values()):
        found['main'][2][around(*spot, 16)] = next(iter(pages))
        for k, (page, words) in enumerate(pages.items()):
            found[page] = (*drawn(100 + 10 * n + k, *words, ('ESC', 1221, 698)), {ESC: 'main'})
            if page in TABS:
                found[page][2][around(*TABS[page], 16)] = list(pages)[k + 1]
    return found


# 盖在大世界前面的界面：{说明: (依次经过的画面, 没有反应的操作有几次)}
SCREENS = {
    '获得物品': ({'popup': (*drawn(30, ('获得物品', 640, 150), ('点击空白区域关闭', 640, 641)), {around(640, 641): 'world'})}, 0),
    '要点确认的获得物品': (
        {'given': (*drawn(42, ('获得物品', 640, 150), ('确认', 544, 586), ('使用消耗品', 740, 586)), {around(544, 586): 'world'})},
        0,
    ),
    '活动公告': ({'splash': (*drawn(31, ('7日内不再提醒', 640, 610)), {ESC: 'world'})}, 0),
    '密函刷新': ({'letters': (*drawn(33, ('密函委托已刷新', 640, 300), ('确定', 640, 417)), {around(640, 417): 'world'})}, 0),
    '启动游戏': (
        {
            **lasting('boot', drawn(34, ('检查更新中', 640, 650), VERSION), 'signing'),
            'signing': (*SIGN_IN, {'wait': 'title'}),
            'title': (*drawn(35, ('点击进入游戏', 640, 650), VERSION), {around(640, 650): 'loading0'}),
            **lasting('loading', drawn(36, ('37%', 1225, 680)), 'world'),
        },
        0,
    ),
    '戏剧结算': ({'over': (*kept('theatre_result_fail'), {around(1160, 674): 'world'})}, 0),
    '普通界面': ({'page': (*drawn(37, ('背包', 115, 19), ('ESC', 1221, 698)), {ESC: 'world'})}, 0),
    '不理 Esc 的界面': (
        {'page': (*red(38, (8, 4, 28, 20), ('协会', 95, 19), ('ESC', 1221, 698)), {around(24, 14, 10): 'world'})},
        1,
    ),
    '带红叉的窗口': ({'window': (*red(39, (1066, 138, 1092, 164), ('收集进度', 220, 153)), {around(1079, 151, 14): 'world'})}, 0),
    '认不出的画面': ({'unknown': (*drawn(40, ('？', 640, 360)), {ESC: 'world'})}, 0),
    '局内菜单': ({'menu': (*kept('esc_menu'), {'leave': 'world'})}, 0),
}
# 只有中止以后会停在这里
ABORTED = {
    '留下的确认弹窗': (
        {'ask': (*drawn(43, ('重启当前试炼', 640, 342), ('取消', 512, 417), ('确定', 772, 417)), {around(512, 417): 'world'})},
        0,
    ),
    '戏剧的菜单': (
        {
            'pause': (*kept('theatre_esc_menu'), {around(1183, 650): 'sure'}),
            'sure': (*kept('reset_confirm'), {around(772, 417): 'world'}),
        },
        0,
    ),
    '狩月人结算': ({'end': (*kept('syr_result'), {around(742, 632): 'world'})}, 0),
    '密函奖励': ({'reward': (*kept('letter_reward'), {'leave': 'world'})}, 0),
}
# 要去的地方，和从大世界过去还要经过的画面。中止以后要打开一次主菜单，确认不在关卡里
GOALS = {'SceneAnyEnterWorld': [], 'SceneAnyEnterMainMenu': ['main'], 'AbortCleanup': ['main', 'world']}


class Game(abort.Game):
    """记下没有反应的操作。一直不结束时自己停下，不让测试卡住。"""

    frames, idle = 0, 0

    def put(self, what, hit):
        steps = len(self.path)
        super().put(what, hit)
        self.idle += len(self.path) == steps
        return True

    def screencap(self):
        self.frames += 1
        if self.frames == 3000:
            self.tasker.post_stop()
        return super().screencap()

    @property
    def shown(self):
        return NS(items=self.scenes[self.at][1])

    def leave(self):
        """代替在关卡里走到能离开的时候。"""
        self.put('leave', lambda t: t == 'leave')


def faked(node):
    """不等待，文字在假的画面上找。"""
    words = lambda p: {'recognition': 'Custom', **reading({'recognition': {'param': p}})['recognition']['param']}
    look = node.get('recognition') or {}
    if look.get('type') == 'OCR':
        return FAST | reading(node)
    if look.get('type') == 'And':
        parts = [words(p) if isinstance(p, dict) and p['recognition'] == 'OCR' else p for p in look['param']['all_of']]
        return FAST | {'recognition': {'type': 'And', 'param': look['param'] | {'all_of': parts}}}
    return dict(FAST)


class SceneCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.resource, self.said, self.game = Resource(), [], None
        self.resource.post_bundle(str(check.BASE)).wait()
        custom.register(self.resource, folder.name)
        self.resource.register_custom_recognition('Words', Words(self))
        self.addCleanup(anticheat.tripped.clear)
        tell = lambda context, text, *_, **__: self.said.append(text)
        read = lambda img, *_: list(self.game.shown.items)
        # 截一次图算过了 2 秒
        clock = NS(monotonic=lambda: self.game.frames * 2, strftime=time.strftime)
        for where, name, value in (
            (screen, 'Reader', lambda context: NS(read=read)),
            (screen, 'say', tell),
            (screen, 'time', clock),
            (notify, 'say', tell),
            (notify.record, 'address', ''),
            (mission, 'ContextDevice', abort.Dev),
            (mission, 'navigator', lambda *_: NS(go=lambda target: self.game.leave())),
            (mission, 'quit_run', lambda *_: self.game.leave()),
        ):
            patcher = patch.object(where, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        names = ('SceneAny', '__', 'In', 'Popup', 'Abort')
        self.nodes = {name: faked(node) for name, node in check.load([])[0].items() if name.startswith(names)}

    @property
    def shown(self):
        return self.game.shown

    def start(self, entry, at, scenes, timeout=20000):
        """从画面 at 开始，返回任务是否成功。"""
        screen.halt.lift()
        screen.look.__init__()
        self.said.clear()
        self.game, tasker = Game({**places(), **scenes}, at), Tasker()
        self.game.tasker = tasker
        self.assertTrue(self.game.post_connection().wait().succeeded)
        tasker.bind(self.resource, self.game)
        tasker.add_context_sink(sink := Focus(self.said))
        more = self.nodes | {
            name: self.nodes[name] | {'timeout': timeout} for name in (*GOALS, *PAGES, 'AbortCloseMainMenu', 'AbortMenuExit')
        }
        job = tasker.post_task(entry, more).wait()
        del sink
        return job.succeeded


class SceneTest(SceneCase):
    def test_every_screen_leads_to_the_goal(self):
        for entry, tail in GOALS.items():
            for name, (scenes, idle) in (SCREENS | ABORTED if entry == 'AbortCleanup' else SCREENS).items():
                with self.subTest(entry, screen=name):
                    # 启动比 timeout 久得多，要一直等下去
                    timeout = 20 if name == '启动游戏' else 20000
                    self.assertTrue(self.start(entry, next(iter(scenes)), scenes, timeout), self.said)
                    self.assertEqual(self.game.path, [*scenes, 'world', *tail])
                    self.assertEqual((self.game.idle, self.said), (idle, []))

    def test_from_the_world_the_main_menu_and_a_page(self):
        ways = {
            'SceneAnyEnterWorld': (['world'], ['main', 'world'], ['slow', 'main', 'world'], ['map', 'main', 'world']),
            'SceneAnyEnterMainMenu': (['world', 'main'], ['main'], ['map', 'main']),
            'AbortCleanup': (['world', 'main', 'world'], ['main', 'world'], ['slow', 'main', 'world'], ['map', 'main', 'world']),
        }
        # 第一次按 Esc 没有关掉主菜单
        slow = {'slow': (*places()['main'][:2], {ESC: 'main'})}
        for entry, paths in ways.items():
            for path in paths:
                with self.subTest(entry, path=path):
                    self.assertTrue(self.start(entry, path[0], slow), self.said)
                    self.assertEqual((self.game.path, self.game.idle, self.said), (path, 0, []))

    def test_a_screen_that_never_answers_ends_with_a_message(self):
        """每一步都有次数上限，不会一直点下去。"""
        dead = [('SceneAnyEnterWorld', next(iter(scenes)), scenes) for scenes, idle in SCREENS.values() if not idle]
        dead += [('AbortCleanup', next(iter(scenes)), scenes) for scenes, _ in ABORTED.values()]
        dead += [('SceneAnyEnterWorld', at, SCREENS['启动游戏'][0]) for at in ('title', 'loading0')]
        dead += [('SceneAnyEnterWorld', 'main', places()), ('SceneAnyEnterMainMenu', 'world', places()), ('AbortCleanup', 'main', places())]
        for entry, at, scenes in dead:
            with self.subTest(entry, screen=at):
                self.assertFalse(self.start(entry, at, {at: (*scenes[at][:2], {})}, timeout=50))
                lost = ABORT_LOST if entry == 'AbortCleanup' else LOST
                self.assertEqual((self.game.path, self.said), ([at], [lost, FRAME]))

    def test_questions_while_starting_are_left_to_the_player(self):
        for words, told in (
            (('更新完成，请重新启动游戏', '确定'), '请重启游戏以完成更新，然后重新运行任务'),
            (('网络连接失败', '重试'), '游戏启动时出现弹窗，请手动处理后重新运行任务'),
        ):
            text, button = words
            scenes = {'dialog': (*drawn(50, (text, 640, 330), (button, 772, 417), VERSION), {})}
            for entry in GOALS:
                with self.subTest(entry, text=text):
                    self.assertFalse(self.start(entry, 'dialog', scenes))
                    self.assertEqual((self.said, self.game.sent), ([told, FRAME], []))

    def forget_asking(self):
        self.resource.unregister_custom_action('AskLogin')
        self.resource.register_custom_action('AskLogin', notify.AskLogin())

    def test_signing_in(self):
        """等不到自动登录时提醒用户一次。用户一直没有登录，后面的任务就不再等。中止以后不提醒，也不久等。"""
        waits = lasting('login', SIGN_IN, 'world')
        for entry in ('SceneAnyEnterWorld', 'SceneAnyEnterMainMenu'):
            with self.subTest(entry):
                self.forget_asking()
                self.assertTrue(self.start(entry, 'login0', waits))
                self.assertEqual((self.said, self.game.idle), ([notify.AskLogin.TEXT], 0))
                self.forget_asking()
                for told in ([notify.AskLogin.TEXT, SIGNED_OUT, FRAME], [SIGNED_OUT, FRAME]):
                    self.assertFalse(self.start(entry, 'login', {'login': (*SIGN_IN, {})}))
                    self.assertEqual((self.said, self.game.sent), (told, []))
        self.assertFalse(self.start('AbortCleanup', 'login', {'login': (*SIGN_IN, {})}))
        self.assertEqual((self.said, self.game.sent), ([SIGNED_OUT, FRAME], []))

    def test_nothing_is_sent_once_the_alarm_shows(self):
        shown = {at: scenes[at] for scenes, _ in SCREENS.values() for at in scenes if at[-1] not in '1234567'} | places()
        for entry in (*GOALS, *PAGES):
            for at, (img, words, ways) in shown.items():
                with self.subTest(entry, screen=at):
                    self.assertFalse(self.start(entry, at, {at: (img, [*words, ALARM], ways)}))
                    self.assertEqual((self.said, self.game.sent), ([screen.ANTICHEAT], []))


class PageTest(SceneCase):
    def test_each_page_is_opened_from_the_main_menu(self):
        for entry, (_, _, pages) in PAGES.items():
            *before, page = pages
            for path in (['world', 'main', *before, page], ['main', *before, page], [*before, page], [page]):
                with self.subTest(entry, path=path):
                    self.assertTrue(self.start(entry, path[0], {}), self.said)
                    self.assertEqual((self.game.path, self.game.idle, self.said), (path, 0, []))

    def test_a_page_that_never_opens(self):
        for entry, (_, _, pages) in PAGES.items():
            *before, _ = pages
            for at in ('main', *before):
                with self.subTest(entry, screen=at):
                    img, words, ways = places()[at]
                    self.assertFalse(self.start(entry, 'main', {at: (img, words, {ESC: ways[ESC]})}, timeout=50))
                    self.assertEqual(self.said, [LOST, FRAME])


if __name__ == '__main__':
    unittest.main()
