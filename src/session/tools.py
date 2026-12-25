"""智能体能用的工具具体做什么。host 是「智能体操作」任务，负责开始会话。"""

import functools
import json
import math
import threading
import time

from src.device import anticheat
from src.inventory.catalog import corrected
from src.inventory.ranks import ranked
from src.inventory.roster import KINDS
from src.inventory.store import VERSION, Store
from src.inventory.wedges import TABS
from src.nav import screens as S
from src.session import recording
from src.session.files import jpg
from src.session.limits import Refused
from src.session.protocol import SECTIONS, failed, said

LOOK_WIDTH = 1280
CAUGHT = (Refused, ValueError, IndexError, OSError)
# 扫描通过开始前的检查要等多久
SCAN_START = 20
SCAN_LINES = 40
# 各部分表示持有的字段，和能用的筛选
HELD = {
    'characters': ('owned', ('missing', 'owned')),
    'weapons': ('owned', ('missing', 'owned')),
    'roster': ('owned', ('missing', 'owned')),
    'wedges': ('held', ('missing', 'owned', 'duplicates')),
    'weapon_recipes': ('owned', ('missing', 'owned', 'duplicates')),
    'material_recipes': ('owned', ('missing', 'owned')),
    'bag': ('count', ('owned',)),
}
# 这两个部分每读完一个分类就保存一次，可能只读过几个分类
PARTS = {'roster': tuple(KINDS), 'wedges': tuple(TABS)}
MATCHES = {'missing': lambda n: n == 0, 'owned': lambda n: n >= 1, 'duplicates': lambda n: n > 1}


class Saved(Store):
    """只读的清单。认不出的文件原样留着，不像 Store 那样改名。"""

    def load(self):
        try:
            with open(self.path, encoding='utf-8') as f:
                data = json.load(f)
        except FileNotFoundError:
            return {}
        except ValueError:
            data = None
        if not isinstance(data, dict) or data.get('version') != VERSION:
            raise Refused('清单文件无法识别，请重新扫描。')
        return data


def items_of(part):
    """密函的两个部分以名称为键，其余的是列表。"""
    items = part.get('items') or []
    return [{'name': name, **facts} for name, facts in items.items()] if isinstance(items, dict) else items


def when(at, now):
    if at is None:
        return {'read_at': None, 'hours_ago': None}
    return {'read_at': time.strftime('%Y-%m-%d %H:%M', time.localtime(at)), 'hours_ago': round((now - at) / 3600, 1)}


def read_when(section, part, now):
    """按分类保存的部分另有 parts，是每个分类的读取时间，没有读过的分类是 null。"""
    told = when(part.get('read_at'), now)
    if section not in PARTS:
        return told
    read = part.get('read') or dict.fromkeys(part.get('totals') or {}, part.get('read_at'))
    return {**told, 'parts': {name: when(read[name], now) if name in read else None for name in PARTS[section]}}


def summary(data, now):
    """没有扫描过的部分是 null。"""
    told = {}
    for section, scan in SECTIONS.items():
        part = data.get(section)
        told[section] = {**read_when(section, part, now), 'items': len(items_of(part)), 'scan': scan} if part else None
    return {'sections': told}


def listed(data, section, search, only, limit, offset, now):
    part = data.get(section)
    if not part:
        scan = SECTIONS[section]
        raise Refused(f'「{section}」尚未扫描。' + (f'可使用 run_scan 运行「{scan}」。' if scan else ''))
    field, filters = HELD[section]
    if only and only not in filters:
        raise Refused(f'「{section}」不支持筛选「{only}」，可用：{"、".join(filters)}')
    wanted = search.strip().lower()
    items = [i for i in items_of(part) if wanted in (i.get('name') or '').lower()]
    answer = {'section': section, **read_when(section, part, now)}
    if 'totals' in part:
        answer['totals'] = part['totals']
    if only:
        answer['unread'] = sum(i.get(field) is None for i in items)
        items = [i for i in items if i.get(field) is not None and MATCHES[only](i[field])]
    return {**answer, 'total': len(items), 'offset': offset, 'items': items[offset : offset + limit]}


class Scan:
    """一次扫描。可能要十几分钟，所以在自己的线程里等结果，智能体用 get_status 来问。"""

    def __init__(self, name):
        self.name, self.lines = name, []
        self.began, self.ended = time.monotonic(), None
        self.started, self.succeeded, self.why = False, None, ''
        # 已经开始，或者没能开始
        self.known = threading.Event()

    @property
    def running(self):
        return self.ended is None

    def follow(self, session, why, run):
        """run(会话, 扫描名, 消息列表) 在跑任务的线程里执行，返回是否成功。"""

        def do(view):
            self.started = True
            self.known.set()
            self.succeeded = run(session, self.name, self.lines)
            if not self.succeeded:
                raise RuntimeError('扫描任务未完成')

        try:
            session.ask(lambda: session.act({'do': 'scan', 'name': self.name}, why, not_in_run, do), timeout=math.inf)
        except Refused as e:
            # 扫描完成以后才出的错不算扫描失败
            if not self.succeeded:
                self.succeeded, self.why = False, str(e)
        finally:
            self.ended = time.monotonic()
            self.known.set()

    def said(self):
        return {
            'name': self.name,
            'running': self.running,
            'succeeded': None if self.running else self.succeeded,
            'why': self.why,
            'seconds': round((self.ended or time.monotonic()) - self.began),
            'lines': self.lines[-SCAN_LINES:],
        }


def not_in_run(view):
    if view.screen in S.IN_RUN:
        raise Refused('正在关卡中，请先结束或退出本局。')


class Tools:
    def __init__(self, host):
        self.host = host
        # last 是上一次真正开始过的扫描，没能开始的不算
        self.scan = self.last = None
        self.kept = {}
        self.lock = threading.Lock()

    def call(self, name, given):
        try:
            return getattr(self, name)(**given)
        except CAUGHT as e:
            return failed(str(e))

    def get_status(self):
        session, scan = self.host.session, self.scan
        shown = scan if scan and (scan.running or scan.started) else self.last
        return said(
            {
                'anti_cheat_stop': anticheat.tripped.is_set(),
                'session': session and {'agent': session.agent, 'goal': session.goal, 'actions': session.count},
                'scan': shown and shown.said(),
            }
        )

    # ---- 会话

    def start_session(self, agent, goal):
        session = self.host.open(agent.strip()[:60] or '未命名智能体', goal.strip()[:300])
        return said({'session': session.id, 'recording': session.recording.id})

    def end_session(self, session, summary):
        mine = self.mine(session)
        mine.leave(summary)
        if not mine.closed.wait(5):
            raise Refused('会话仍在结束，请稍后调用 get_status 确认。')
        return said({'recording': mine.recording.id})

    def mine(self, session):
        now = self.host.session
        if now is None or now.id != session:
            raise Refused(self.host.why_gone(session))
        return now

    def scanning(self):
        return bool(self.scan and self.scan.running)

    def do(self, session, what, picture):
        mine = self.mine(session)
        self.refuse_while_scanning()
        value, img = mine.ask(functools.partial(what, mine))
        return said(value, jpg(img, LOOK_WIDTH) if picture else None)

    def look(self, session, why='', picture=True):
        return self.do(session, lambda s: s.look(why), picture)

    def click(self, session, why, text='', x=None, y=None, picture=False):
        if not text and (x is None or y is None):
            raise Refused('请提供 text，或同时提供 x 和 y。')
        return self.do(session, lambda s: s.click(why, text, x, y), picture)

    def press_key(self, session, why, key, hold=None, picture=False):
        return self.do(session, lambda s: s.key(why, key, hold), picture)

    def scroll(self, session, why, x, y, notches, picture=False):
        return self.do(session, lambda s: s.scroll(why, x, y, notches), picture)

    def turn_camera(self, session, why, dx, dy, picture=False):
        return self.do(session, lambda s: s.turn(why, dx, dy), picture)

    def wait(self, session, why, seconds, picture=False):
        return self.do(session, lambda s: s.wait(why, seconds), picture)

    def go_to(self, session, why, place, picture=False):
        return self.do(session, lambda s: s.go(why, place), picture)

    # ---- 清单

    def refuse_while_scanning(self):
        if self.scanning():
            raise Refused(f'扫描「{self.scan.name}」正在进行，请用 get_status 查看进度。')

    def run_scan(self, session, why, scan):
        mine = self.mine(session)
        with self.lock:
            self.refuse_while_scanning()
            try:
                self.kept = Saved(self.host.inventory).data
            except Refused:
                self.kept = {}
            if self.scan and self.scan.started:
                self.last = self.scan
            now = self.scan = Scan(scan)
        threading.Thread(target=now.follow, args=(mine, why, self.host.scan), name='agent-scan', daemon=True).start()
        now.known.wait(SCAN_START)
        if not now.running and not now.started:
            raise Refused(now.why)
        return said(now.said())

    def get_inventory(self, section='summary', search='', only=None, limit=50, offset=0):
        # Windows 上文件正被读取时不能替换，会让扫描保存失败，所以扫描期间用开始前读好的
        data = self.kept if self.scanning() else Saved(self.host.inventory).data
        data = corrected(ranked(data), shop=False)
        if section == 'summary':
            return said(summary(data, time.time()))
        return said(listed(data, section, search, only, limit, offset, time.time()))

    # ---- 录制

    def list_recordings(self):
        return said(recording.listed(self.host.recordings, live=self.host.live()))

    def get_recording(self, id, texts=False, shot=None):
        if shot:
            return said({'shot': shot}, recording.shot(self.host.recordings, id, shot))
        got = recording.read(self.host.recordings, id, live=id == self.host.live())
        return said(got if texts else recording.brief(got))
