"""运行记录：每个任务一个文件夹，里面一页 trace.html，按顺序列出每一步的说明和截图。

边跑边往页面后面接，所以中途断了也能看。只存在本机。
"""

import contextlib
import html
import itertools
import json
import os
import re
import shutil
import time
import zlib

import cv2
from maa.context import ContextEventSink
from maa.define import MaaStatusEnum
from maa.tasker import TaskerEventSink

from src.run.record import ABORTED, DONE, FAILED, STOPPED, Record, write
from src.session import view

KEEP = 300
SPACE = 2 * 1024**3
# 界面自带的任务，资源里没有它们的名称
BUILT_IN = {
    'MXU_SLEEP': '等待一段时间',
    'MXU_WAITUNTIL': '等到指定时间',
    'MXU_LAUNCH': '运行程序',
    'MXU_NOTIFY': '显示通知',
    'MXU_WEBHOOK': '发送网络请求',
    'MXU_KILLPROC': '关闭程序',
    'MXU_POWER': '关机或睡眠',
}
WIDTH = 800
# 界面把日志里的图片存进运行历史，所以要小
EVIDENCE_WIDTH = 480
ENDINGS = {DONE: '任务完成', FAILED: '任务未完成', STOPPED: '任务已停止', ABORTED: '任务已中止'}
CLEANUP = 'AbortCleanup'
# 通知发到哪里，写在这个节点的 attach 里
SETTINGS, ADDRESS = 'AgentSettings', '通知地址'
# 日志行很密，隔几秒才配一张图
LOG_PICTURE_GAP = 3
PAGE = """<!doctype html><meta charset="utf-8"><title>{title}</title><style>
body{{font:14px/1.6 "Microsoft YaHei",sans-serif;max-width:860px;margin:24px auto;padding:0 16px;color:#222}}
p{{margin:4px 0}}time{{color:#888;margin-right:12px;font-variant-numeric:tabular-nums}}
figure{{margin:8px 0 20px}}img{{width:100%;border-radius:6px}}.log{{color:#666}}.bad{{color:#c0392b}}
</style><h1>{title}</h1>
"""


class Trace:
    def __init__(self):
        self.root = self.folder = self.entry = self.last = None
        self.count, self.pictured = 0, 0
        self.waiting = ''
        self.names, self.fails = dict(BUILT_IN), set()
        # 最近识别过文字的那一帧的校验值，和它要盖住的地方
        self.private = None, ()

    def set_up(self, data, pipeline):
        """data 是存记录的地方，pipeline 是节点定义，拿里面 desc 的第一句当说明。"""
        self.root = os.path.join(data, 'traces')
        for folder, _, files in os.walk(pipeline):
            for file in files:
                with open(os.path.join(folder, file), encoding='utf-8') as f:
                    nodes = {k: v for k, v in json.load(f).items() if isinstance(v, dict)}
                self.names.update({k: v['desc'].split('。')[0] for k, v in nodes.items() if v.get('desc')})
                self.fails.update(k for k, v in nodes.items() if '"Fail"' in json.dumps(v.get('action')))

    def begin(self, entry, task=None):
        self.entry, self.last, self.waiting = entry, None, ''
        if not self.root:
            return
        self.folder, self.count = None, 0
        # 磁盘写满或没有权限时，没有记录也要能运行
        with contextlib.suppress(OSError):
            self.open_page(task)

    def open_page(self, task):
        os.makedirs(self.root, exist_ok=True)
        self.make_room()
        # 文件夹名要写进界面日志的图片地址，不能有空格和标点
        title = self.names.get(self.entry, self.entry)
        name = f'{time.strftime("%Y%m%d-%H%M%S")}-{re.sub(r"\W", "", title)}'
        # 一开始就失败的任务，同一秒里会再来一次
        folder = next(f for n in itertools.count(1) if not os.path.exists(f := os.path.join(self.root, name + (f'-{n}' if n > 1 else ''))))
        os.mkdir(folder)
        self.folder = folder
        self.write(PAGE.format(title=html.escape(title)))
        self.enlist(task)

    def kept(self):
        return sorted(name for name in os.listdir(self.root) if os.path.isdir(os.path.join(self.root, name)))

    def make_room(self):
        """给新的记录腾出位置。逐个查看魔之楔的任务一次就有几百张截图，所以大小也有上限。"""
        left = SPACE
        for place, name in enumerate(reversed(self.kept()), 1):
            folder = os.path.join(self.root, name)
            left -= sum(file.stat().st_size for file in os.scandir(folder))
            if place >= KEEP or (left < 0 and place > 1):
                shutil.rmtree(folder, ignore_errors=True)

    def enlist(self, task):
        """界面的运行记录按任务编号和开始时间找到这个文件夹。重新打开界面后编号会从头数起，只看编号会找错。

        目录每次都由各个文件夹里的 task.json 重新生成，断电损坏后也能恢复。
        """
        write(os.path.join(self.folder, 'task.json'), {'task': task, 'began': time.time()})
        known = []
        for name in self.kept():
            with contextlib.suppress(OSError, ValueError), open(os.path.join(self.root, name, 'task.json'), encoding='utf-8') as f:
                known.append({'folder': name, **json.load(f)})
        write(os.path.join(self.root, 'index.json'), known)

    def end(self, result):
        page = os.path.join(self.folder, 'trace.html') if self.folder else ''
        if os.path.exists(page):
            self.last = page, os.path.getsize(page)
        self.line(ENDINGS[result], 'bad' if result == FAILED else '')
        for _ in range(10):
            if not self.waiting:
                break
            time.sleep(0.1)
            self.write('')
        self.folder = None

    def aborted(self):
        """开始下一个任务时才知道刚才只是中止了一个步骤，回头改掉最后一行。"""
        if self.last:
            page, size = self.last
            with contextlib.suppress(OSError):
                os.truncate(page, size)
                self.folder, self.last = os.path.dirname(page), None
                self.line(ENDINGS[ABORTED])
            self.folder = None

    def step(self, name, image=None, good=True, text=None):
        self.line(text or self.names.get(name, name), '' if good else 'bad')
        self.picture(image)

    def picture(self, image):
        if self.folder and image is not None and image.size:
            self.count, self.pictured = self.count + 1, time.monotonic()
            file = f'{self.count:04}.jpg'
            key, boxes = self.private
            if self.save(view.cover(image, boxes if key == zlib.crc32(image) else view.unread(image)), file, WIDTH, 70):
                self.write(f'<figure><img loading="lazy" src="{file}"></figure>\n')

    def save(self, image, file, width, quality):
        small = cv2.resize(image, (width, width * image.shape[0] // image.shape[1]), interpolation=cv2.INTER_AREA)
        try:
            cv2.imencode('.jpg', small, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tofile(os.path.join(self.folder, file))
        except OSError:
            return False
        return True

    def evidence(self, image):
        """接在失败原因后面的 HTML：一张小图和这份记录的位置，一份记录只给一次。image 要先盖好账号信息。

        界面从程序目录找图。不能写成 Markdown 的图片，那样地址里的中文会被转码，界面就找不到文件。
        """
        if not self.folder or os.path.exists(os.path.join(self.folder, 'failure.jpg')):
            return ''
        where = f'traces/{os.path.basename(self.folder)}'
        shown = image is not None and self.save(image, 'failure.jpg', EVIDENCE_WIDTH, 60)
        picture = f'\n\n<img src="{where}/failure.jpg">' if shown else ''
        return f'{picture}\n\n完整记录：「{where}/trace.html」'

    def log(self, text, image=None):
        self.line(text, 'log')
        if time.monotonic() - self.pictured >= LOG_PICTURE_GAP:
            self.picture(image)

    def line(self, text, kind=''):
        # 从另一台电脑查看时，时区可能不同，所以也写下时间戳
        now = time.time()
        clock = f'<time datetime="{now:.3f}">{time.strftime("%H:%M:%S", time.localtime(now))}</time>'
        self.write(f'<p class="{kind}">{clock}{html.escape(str(text))}</p>\n')

    def write(self, text):
        if not self.folder:
            return
        # 用户或杀毒软件正打开这个文件时会写不进去，留到下一次一起写，不能影响任务
        self.waiting += text
        try:
            with open(os.path.join(self.folder, 'trace.html'), 'a', encoding='utf-8') as f:
                f.write(self.waiting)
            self.waiting = ''
        except OSError:
            pass


trace, record = Trace(), Record()


class Steps(ContextEventSink):
    def on_raw_notification(self, context, msg, details):
        if record.asked_to_stop():
            context.tasker.post_stop()
        if not record.settings_read:
            self.read_address(context)
        name, said = details.get('name'), (details.get('focus') or {}).get(msg)
        # say 自己已经写过，进度和结果不用写
        if name in ('AgentSay', 'AgentReport'):
            return
        if isinstance(said, dict):
            said = said.get('content')
        if said:
            record.said(said)
        if msg in ('Node.Action.Succeeded', 'Node.Action.Failed'):
            trace.step(name, self.frame(context, name), msg.endswith('Succeeded'), said)
        elif said:
            # 这个节点做完时还会再来一次，图留到那时候配
            trace.step(name, None, not msg.endswith('Failed') and name not in trace.fails, said)

    def read_address(self, context):
        """设置只能在任务运行时读到，发送通知时任务已经结束了。界面自带的任务里没有设置，沿用前面读到的。"""
        record.settings_read = True
        node = context.get_node_data(SETTINGS) or {}
        record.address = str((node.get('attach') or {}).get(ADDRESS) or '').strip() or record.address

    def frame(self, context, name):
        # 入口节点执行时，留着的是上一个任务的图
        if name == trace.entry:
            return None
        try:
            return context.tasker.controller.cached_image
        except RuntimeError:
            return None


class Tasks(TaskerEventSink):
    def __init__(self):
        super().__init__()
        self.task, self.cancelled = None, False

    def on_raw_notification(self, tasker, msg, details):
        # 停止时框架自己也会排一个任务
        if details.get('entry') == 'MaaTaskerPostStop':
            if msg == 'Tasker.Task.Starting':
                record.stop()
        elif msg == 'Tasker.Task.Starting':
            if record.run.get('stopped'):
                if self.cancelled:
                    trace.aborted()
                record.aborted()
            self.task, self.cancelled = details.get('task_id'), False
            trace.begin(details['entry'], self.task)
            name = trace.names.get(trace.entry, trace.entry)
            where = os.path.basename(trace.folder or '')
            record.begin(name, where, waits=trace.entry in BUILT_IN, cleanup=trace.entry == CLEANUP)
        elif msg in ('Tasker.Task.Succeeded', 'Tasker.Task.Failed') and details.get('task_id') == self.task:
            # 还在排队就被停止的任务没有开始过，也会收到结束的通知
            self.task, self.cancelled = None, details.get('status') == MaaStatusEnum.cancelled
            result = STOPPED if self.cancelled else DONE if msg.endswith('Succeeded') else FAILED
            trace.end(result)
            record.end(result)
