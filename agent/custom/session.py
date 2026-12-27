"""让智能体操作游戏。任务运行时接受请求，用户停止任务，智能体就再也动不了游戏。"""

import html
import os
import queue
import threading

from maa.context import ContextEventSink
from maa.custom_action import CustomAction
from maa.library import Library
from steps import trace

from custom.message import say
from custom.mission import reported
from device import ContextDevice, Stopped
from src.device import anticheat
from src.session.limits import Refused
from src.session.protocol import SCANS
from src.session.recording import TROUBLE, Recording
from src.session.server import serving
from src.session.session import Session
from src.session.tools import Tools

START_WAIT = 20
NO_PAYING = {name: {'enabled': False} for name in ('LetterPay', 'ForgePay', 'BatchPay', 'RecallPay', 'SourcePay')}


class Scanner(ContextEventSink):
    """在会话里运行程序自己的扫描任务，收下它在界面上显示的消息。会话要结束时，做完当前这一步就停。"""

    def __init__(self, context, dev):
        self.context, self.dev = context, dev
        self.session = self.entry = self.task = None
        self.lines, self.cut = [], False

    def listen(self):
        if Library.is_agent_server():
            from maa.agent.agent_server import AgentServer

            AgentServer.add_context_sink(self)
        else:
            self.context.tasker.add_context_sink(self)

    def run(self, session, name, lines):
        # max_hit 的次数在整个「智能体操作」期间累计，不清零的话第二次扫描走不完
        for node in self.context.tasker.resource.node_list:
            self.context.clear_hit_count(node)
        say(self.context, f'{session.agent} 开始运行「{trace.names.get(SCANS[name], name)}」')
        self.entry, self.task, self.lines, self.cut = SCANS[name], None, lines, False
        self.session = session
        try:
            ended = self.context.run_task(self.entry, NO_PAYING)
        finally:
            self.session = None
        # 用户停止任务和反作弊停止时，run_task 也会正常返回
        self.dev.check_running()
        if self.cut:
            raise Refused('会话结束，扫描已中止。')
        return bool(ended and ended.status.succeeded)

    def on_raw_notification(self, context, msg, details):
        if not self.session:
            return
        if msg == 'Context.Task.Starting' and details.get('entry') == self.entry:
            self.task = details['task_id']
        told = (details.get('focus') or {}).get(msg)
        text = told.get('content') if isinstance(told, dict) else told
        if text:
            # 空行后面是 say 附加的截图和记录位置
            line = html.unescape(text.split('\n\n')[0])
            # 冒号结尾的是那张截图的标题，原因在前一条消息里
            if not line.endswith('：'):
                self.lines.append(line)
        if self.session.leaving and not self.cut and msg.startswith('Node.') and details.get('task_id') == self.task:
            # 框架只能停下整个任务，StopTask 也会连「智能体操作」一起停。去掉后续节点，扫描就到此为止
            nodes = context.tasker.resource.node_list
            self.cut = context.override_pipeline({node: {'next': [], 'on_error': []} for node in nodes})


class Host:
    def __init__(self, data, scan=None):
        self.recordings = os.path.join(data, 'recordings')
        self.inventory = os.path.join(data, 'inventory', 'inventory.json')
        self.scan = scan
        self.session, self.last = None, None
        self.opening, self.waiting = threading.Lock(), queue.Queue()

    def open(self, agent, goal):
        with self.opening:
            if anticheat.tripped.is_set():
                raise Refused('检测到过游戏反作弊提示，请由用户检查游戏，不要重试。')
            if self.session and not self.session.closed.is_set():
                raise Refused(f'「{self.session.agent}」正在操作游戏，请等待其会话结束。')
            self.last = self.session or self.last
            session = self.session = Session(agent, goal, Recording(agent, goal, self.recordings))
            self.waiting.put(session)
            if session.ready.wait(START_WAIT):
                return session
            session.close(TROUBLE, '会话启动失败')
            self.done(session)
            raise Refused('会话启动失败，请由用户检查「智能体操作」任务。')

    def done(self, session):
        if self.session is session:
            self.last, self.session = session, None

    def live(self):
        session = self.session
        return session.recording.id if session else ''

    def why_gone(self, session):
        if self.last and self.last.id == session:
            return f'会话已结束：{self.last.why}。继续操作前请先询问用户。'
        return '会话不存在，请先调用 start_session。'


class ServeAgent(CustomAction):
    def __init__(self, data):
        super().__init__()
        self.data = data

    @reported
    def run(self, context, argv):
        dev = ContextDevice(context, trace.log)
        scanner = Scanner(context, dev)
        scanner.listen()
        host = Host(self.data, scanner.run)
        with serving(Tools(host).call, os.path.join(self.data, 'config', 'agent.json')):
            say(context, '已允许智能体操作游戏。停止任务即可收回控制')
            while True:
                try:
                    session = host.waiting.get_nowait()
                except queue.Empty:
                    dev.sleep(0.1)
                    continue
                if not session.closed.is_set():
                    self.serve(context, dev, host, session)

    def serve(self, context, dev, host, session):
        say(context, f'{session.agent} 开始操作游戏：{session.goal}')
        dev.allow = session.may_act
        try:
            session.serve(dev, dev.sleep, stops=(Stopped,))
            say(context, f'{session.agent} 的会话已结束：{session.why}')
        finally:
            dev.allow = None
            host.done(session)
            context.tasker.clear_cache()
