"""会话：一个智能体在一段时间里操作游戏。

智能体的请求在网页服务的线程里来，截图和输入只能在框架跑任务的线程里做，所以请求排进队列，
由 serve() 在那个线程里一件件做。serve() 退出会话就结束，还在等的请求都会得到答复。
"""

import queue
import secrets
import threading
import time

from src.device.anticheat import AntiCheat
from src.nav import BookSection, CommissionTab, MainMenu, Menu, Nav, NavError, World
from src.nav import screens as S
from src.nav import text_zh as T
from src.session import limits
from src.session.limits import Refused
from src.session.recording import DONE, LEFT, TAKEN, TROUBLE
from src.session.view import View

IDLE = 600
ANSWER = 90
MAX_HOLD, MAX_WAIT, MAX_TURN, MAX_NOTCHES = 5, 30, 3000, 20

PLACES = {
    '大世界': World(),
    '主菜单': MainMenu(),
    **{f'委托：{tab}': CommissionTab(tab) for tab in T.TABS[:3]},
    '历练': BookSection(T.SECTIONS[0]),
    '历练：梦魇残声': BookSection(T.SECTIONS[2]),
    '历练：歧路足音': BookSection(T.SECTIONS[3]),
    # 好友和外观里有别人的名字和商店，不列出来
    **{name: Menu(name) for name in ('协会', '吟游诗集', '声名', '铸造', '背包', '任务', '地图', '成就', '整备', '魔之匣', '陈列室')},
}


class NotFound(Refused):
    pass


class Job:
    def __init__(self, do):
        self.do = do
        self.done = threading.Event()
        self.lock = threading.Lock()
        self.dropped = False
        self.result = self.error = None

    def take(self):
        with self.lock:
            return not self.dropped

    def drop(self):
        """等得太久就不做了，免得过后画面变了才点下去。"""
        with self.lock:
            self.dropped = True

    def finish(self, result=None, error=None):
        self.result, self.error = result, error
        self.done.set()


class Session:
    def __init__(self, agent, goal, recording, clock=time.monotonic):
        self.id = secrets.token_hex(4)
        self.agent, self.goal, self.recording, self.clock = agent, goal, recording, clock
        self.jobs = queue.Queue()
        self.lock = threading.Lock()
        self.ready, self.closed = threading.Event(), threading.Event()
        self.leaving, self.summary = False, ''
        self.used = clock()
        self.count, self.why = 0, ''
        self.device = self.nav = None
        self.job = None

    # ---- 请求来的线程

    def ask(self, do, timeout=ANSWER):
        job = Job(do)
        with self.lock:
            if self.closed.is_set() or self.leaving:
                raise Refused(f'会话已结束：{self.why}')
            self.jobs.put(job)
        end = self.clock() + timeout
        while not job.done.wait(0.1):
            if self.clock() > end:
                job.drop()
                raise Refused('操作超时，可能仍在进行。请重新查看画面，不要直接重试。')
        if job.error:
            raise job.error
        return job.result

    def leave(self, summary=''):
        with self.lock:
            self.summary = summary
            self.leaving = True

    def may_act(self):
        """设备每次输入前问一次：没人等这次操作了，或者会话要结束了，就到此为止。"""
        if self.leaving or self.job is None or self.job.dropped:
            raise Refused('操作已取消。')

    # ---- 跑任务的线程

    def serve(self, device, sleep, stops=()):
        """stops 是框架停止任务时抛的异常，别的异常只算这一次操作没做成。"""
        self.device = device
        self.nav = Nav(device, log=lambda msg: None)
        ended = lambda: (DONE, self.summary or '智能体已结束会话')
        state, why = TAKEN, '用户已接管游戏'
        self.used = self.clock()
        self.ready.set()
        try:
            while not self.leaving and not self.closed.is_set():
                if self.clock() - self.used > IDLE:
                    state, why = LEFT, f'超过 {IDLE // 60} 分钟没有操作'
                    return
                try:
                    job = self.jobs.get_nowait()
                except queue.Empty:
                    sleep(0.1)
                    continue
                if not job.take():
                    continue
                self.job = job
                try:
                    job.finish(job.do())
                except (Refused, NavError) as e:
                    job.finish(error=Refused(str(e)))
                except (AntiCheat, *stops):
                    raise
                except Exception as e:
                    job.finish(error=Refused(f'操作失败：{e}'))
                finally:
                    self.used = self.clock()
            state, why = ended()
        except AntiCheat as e:
            state, why = TROUBLE, str(e)
            raise
        except stops:
            if self.leaving:
                state, why = ended()
            raise
        finally:
            self.close(state, why)

    def close(self, state, why):
        with self.lock:
            if self.closed.is_set():
                return
            self.why = why
            self.closed.set()
        self.recording.end(state, why)
        waiting = [self.job] if self.job else []
        while not self.jobs.empty():
            waiting.append(self.jobs.get_nowait())
        for job in waiting:
            if not job.done.is_set():
                job.finish(error=Refused(f'会话已结束：{why}'))

    # ---- 能做的事，都在跑任务的线程里

    def view(self):
        return View(self.device.read(), self.nav.atlas)

    def act(self, what, why, check, do):
        """看一眼、判断能不能做、做、再看一眼，整件事记成一条。do(view) 真正去做。"""
        self.count += 1
        entry = self.recording.begin(what, why)
        try:
            try:
                view = self.check(entry, check)
            except NotFound:
                # 偶尔有一帧会漏掉一处文字
                self.rest(0.5)
                view = self.check(entry, check)
            before = self.device.thumb()
            do(view)
            changed = bool(self.device.settle(before))
            after = self.view()
            entry.after(after, changed)
            return {'changed': changed, **after.said()}, after.img
        except Refused as e:
            entry.failed(str(e), refused=True)
            raise
        except Exception as e:
            entry.failed(str(e))
            raise

    def check(self, entry, check):
        view = self.view()
        entry.before(view)
        limits.check_screen(view.scr.items, view.screen)
        check(view)
        return view

    def look(self, why=''):
        self.count += 1
        entry = self.recording.begin({'do': 'look'}, why)
        try:
            view = self.view()
        except Exception as e:
            entry.failed(str(e))
            raise
        entry.after(view, None)
        return view.said(), view.img

    def click(self, why, text='', x=None, y=None):
        what = {'do': 'click', 'text': text} if text else {'do': 'click', 'x': x, 'y': y}
        at = {}

        def check(view):
            if text:
                item = pick(view.items, text, x, y)
                at.update(x=item['x'], y=item['y'])
                what.update(x=round(float(item['x']), 4), y=round(float(item['y']), 4))
            else:
                at.update(x=x, y=y)
            limits.check_click(view.scr.items, at['x'], at['y'], named=bool(text))

        return self.act(what, why, check, lambda view: self.device.click(at['x'], at['y']))

    def key(self, why, name, hold=None):
        name = name.lower()
        if hold is not None:
            hold = min(max(float(hold), 0.02), MAX_HOLD)
        what = {'do': 'key', 'key': name, 'hold': hold}
        return self.act(what, why, lambda view: limits.check_key(view.scr.items, name), lambda view: self.device.key(name, hold))

    def scroll(self, why, x, y, notches):
        notches = max(-MAX_NOTCHES, min(MAX_NOTCHES, int(notches)))
        what = {'do': 'scroll', 'x': x, 'y': y, 'notches': notches}
        return self.act(what, why, lambda view: None, lambda view: self.device.scroll(x, y, notches))

    def turn(self, why, dx, dy):
        dx, dy = (max(-MAX_TURN, min(MAX_TURN, int(v))) for v in (dx, dy))
        return self.act({'do': 'turn', 'dx': dx, 'dy': dy}, why, only_in_play, lambda view: self.device.turn(dx, dy))

    def wait(self, why, seconds):
        seconds = min(max(float(seconds), 0), MAX_WAIT)
        return self.act({'do': 'wait', 'seconds': seconds}, why, lambda view: None, lambda view: self.rest(seconds))

    def rest(self, seconds):
        end = self.clock() + seconds
        while (left := end - self.clock()) > 0:
            self.may_act()
            self.device.sleep(min(left, 0.5))

    def go(self, why, place):
        if place not in PLACES:
            raise Refused(f'无法直接前往「{place}」。可前往：{"、".join(PLACES)}')

        def check(view):
            # 导航会放弃正在进行的一局
            if view.screen in S.IN_RUN:
                raise Refused('正在关卡中，请先结束或退出本局。')

        return self.act({'do': 'go', 'place': place}, why, check, lambda view: self.nav.go(PLACES[place]))


def only_in_play(view):
    if view.screen not in ('world', 'dungeon'):
        raise Refused('只有在大世界或关卡中才能转动视角。')


def pick(items, text, x=None, y=None):
    """画面上写着 text 的那一处；有好几处时用 x、y 选最近的，没给就让智能体说清楚。"""
    hits = [i for i in items if i['t'] == text] or [i for i in items if text in i['t']]
    if not hits:
        raise NotFound(f'画面中未找到「{text}」。')
    if len(hits) == 1:
        return hits[0]
    if x is None or y is None:
        places = '、'.join(f'({i["x"]:.3f}, {i["y"]:.3f})' for i in hits)
        raise Refused(f'画面中有 {len(hits)} 处「{text}」，请同时提供坐标：{places}')
    return min(hits, key=lambda i: (i['x'] - x) ** 2 + (i['y'] - y) ** 2)
