"""运行记录：每个任务一个文件夹，里面一页 trace.html，按顺序列出每一步的说明和截图。

边跑边往页面后面接，所以中途断了也能看。只存在本机。
"""

import html
import json
import os
import re
import shutil
import time

import cv2
from maa.context import ContextEventSink
from maa.tasker import TaskerEventSink

from src.run.record import DONE, FAILED, STOPPED, Record
from src.session import view

KEEP = 30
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

    def set_up(self, data, pipeline):
        """data 是存记录的地方，pipeline 是节点定义，拿里面 desc 的第一句当说明。"""
        self.root = os.path.join(data, 'traces')
        for folder, _, files in os.walk(pipeline):
            for file in files:
                with open(os.path.join(folder, file), encoding='utf-8') as f:
                    nodes = {k: v for k, v in json.load(f).items() if isinstance(v, dict)}
                self.names.update({k: v['desc'].split('。')[0] for k, v in nodes.items() if v.get('desc')})
                self.fails.update(k for k, v in nodes.items() if '"Fail"' in json.dumps(v.get('action')))

    def begin(self, entry):
        self.entry, self.last, self.waiting = entry, None, ''
        if not self.root:
            return
        os.makedirs(self.root, exist_ok=True)
        for old in sorted(os.listdir(self.root))[: -KEEP + 1]:
            shutil.rmtree(os.path.join(self.root, old), ignore_errors=True)
        # 文件夹名要写进界面日志的图片地址，不能有空格和标点
        label = re.sub(r'\W', '', self.names.get(entry, entry))
        self.folder, self.count = os.path.join(self.root, f'{time.strftime("%Y%m%d-%H%M%S")}-{label}'), 0
        os.makedirs(self.folder, exist_ok=True)
        self.write(PAGE.format(title=html.escape(self.names.get(entry, entry))))

    def end(self, good):
        page = os.path.join(self.folder, 'trace.html') if self.folder else ''
        if os.path.exists(page):
            self.last = page, os.path.getsize(page)
        self.line('任务完成' if good else '任务未完成', '' if good else 'bad')
        for _ in range(10):
            if not self.waiting:
                break
            time.sleep(0.1)
            self.write('')
        self.folder = None

    def stopped(self):
        """停止的通知在任务结束以后才来，回头改掉最后一行。"""
        if self.last:
            page, size = self.last
            os.truncate(page, size)
            self.folder, self.last = os.path.dirname(page), None
            self.line('任务已停止')
            self.folder = None

    def step(self, name, image=None, good=True, text=None):
        self.line(text or self.names.get(name, name), '' if good else 'bad')
        self.picture(image)

    def picture(self, image):
        if self.folder and image is not None and image.size:
            self.count, self.pictured = self.count + 1, time.monotonic()
            file = f'{self.count:04}.jpg'
            if self.save(view.cover(image, [view.UID]), file, WIDTH, 70):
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
        self.write(f'<p class="{kind}"><time>{time.strftime("%H:%M:%S")}</time>{html.escape(str(text))}</p>\n')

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
        # say 自己已经写过
        if name == 'AgentSay':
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
    def on_raw_notification(self, tasker, msg, details):
        # 点停止时框架自己也会排一个任务
        if details.get('entry') == 'MaaTaskerPostStop':
            if msg == 'Tasker.Task.Starting':
                trace.stopped()
                record.stop()
                record.end(STOPPED)
            return
        if msg == 'Tasker.Task.Starting':
            trace.begin(details['entry'])
            name = trace.names.get(trace.entry, trace.entry)
            record.begin(name, os.path.basename(trace.folder or ''), waits=trace.entry in BUILT_IN)
        elif msg in ('Tasker.Task.Succeeded', 'Tasker.Task.Failed'):
            trace.end(msg.endswith('Succeeded'))
            record.end(DONE if msg.endswith('Succeeded') else FAILED)
