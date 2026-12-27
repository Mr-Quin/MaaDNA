"""往界面的日志里写消息，和告诉界面任务的进度与结果。

界面把消息当 Markdown 和 HTML 显示，{名称} 会被换成别的内容，整条看着像文件名或网址的会被换成那个文件的内容。
"""

import re

from steps import record, trace

SPECIAL = set('\\*_`#[]!<>&{}~|$')
FILE_LIKE = re.compile(r'(\.{1,2}/|https?://).*|[\w./\\-]+|.*\.(md|txt|json|html?)', re.A | re.I | re.S)


def escape(text):
    text = str(text)
    parts = [f'&#{ord(c)};' if c in SPECIAL else c for c in text]
    if FILE_LIKE.fullmatch(text):
        for end in (0, -1):
            parts[end] = f'&#{ord(text[end])};'
    return ''.join(parts)


def say(context, text, display='log', extra=''):
    """在界面和运行记录里写一行。

    display 是显示的地方，一个或几个：log、toast、notification、dialog。
    extra 是接在后面的 HTML，原样显示，所以只能放程序自己拼的内容。
    """
    trace.line(text)
    record.said(str(text))
    focus = {'Node.Action.Succeeded': {'content': escape(text) + extra, 'display': display}}
    context.run_task('AgentSay', {'AgentSay': {'focus': focus}})


class Sent:
    """这个任务最近一次发送的进度和结果。每次读画面都可能报一次，没有变化时不发。"""

    def __init__(self):
        self.job, self.values = None, {}

    def new(self, job, what, value):
        if job != self.job:
            self.job, self.values = job, {}
        return self.values.get(what) != value


sent = Sent()
# 「智能体操作」里运行的扫描不是界面上的步骤，进度不能算到它头上
SESSION = 'SessionMain'


def report(context, what, value):
    """发送失败不影响任务。停止以后节点不再执行，发了也收不到。"""
    try:
        if context.tasker.stopping or trace.entry == SESSION:
            return
        job = context.get_task_job().job_id
        if sent.new(job, what, value):
            context.run_task('AgentReport', {'AgentReport': {'focus': {'Node.Action.Succeeded': {'maadna': {what: value}}}}})
            sent.values[what] = value
    except Exception as e:
        trace.line(f'未能发送进度：{e!r}')


def progress(context, parts, until=None):
    """parts 从外到内，每一层是 (已完成, 总数, 单位)，总数为 None 时不限。until 是等到什么时候，单位是秒。"""
    listed = [{'done': done if total is None else min(done, total), 'total': total, 'unit': unit} for done, total, unit in parts]
    report(context, 'progress', {'parts': listed, 'until': None if until is None else round(until * 1000)})


def result(context, name):
    """任务正常结束但没有做平时做的事时，用 name 代替「完成」。各任务的 name 和中文写在 jobs.ts 的 results 里。"""
    report(context, 'result', name)
