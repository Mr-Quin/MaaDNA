"""运行结束时，把结果发到用户在「运行结束通知」里填写的地址。"""

import json
import re
import threading
import urllib.request
from urllib.parse import quote

from maa.custom_action import CustomAction
from steps import record

from custom.message import say
from src.device import anticheat
from src.run.record import summary

# 界面断开连接 5 秒后会强制结束 agent。连接的超时是每个地址、每次读取各算各的，所以还要限制总时间
TIMEOUT, TOTAL = 3.5, 4
DISCORD = re.compile(r'https://([a-z]+\.)?discord(app)?\.com/api/(v\d+/)?webhooks/', re.I)
# Discord 一条消息最多 2000 字
DISCORD_LIMIT = 2000
# Discord 拒收 Python 默认的 User-Agent
AGENT = {'user-agent': 'MaaDNA'}


def request(address, title, message):
    """地址里有 {title} 或 {message} 时填进去打开，没有时用 POST 发送正文。Discord 只收 JSON。"""
    if '{title}' in address or '{message}' in address:
        filled = address.replace('{title}', quote(title, safe='')).replace('{message}', quote(message, safe=''))
        return urllib.request.Request(filled, headers=AGENT)
    text = f'{title}\n{message}'
    if DISCORD.match(address):
        if len(text) > DISCORD_LIMIT:
            text = text[: DISCORD_LIMIT - 1] + '…'
        body = json.dumps({'content': text, 'allowed_mentions': {'parse': []}})
        return urllib.request.Request(address, body.encode(), {**AGENT, 'content-type': 'application/json'})
    return urllib.request.Request(address, text.encode(), {**AGENT, 'content-type': 'text/plain; charset=utf-8'})


def send(address, title, message):
    """返回没能发送的原因，成功时是空的。原因里不能带地址。"""
    if not re.match('https?://', address, re.I):
        return '地址应以 http:// 或 https:// 开头'
    why = ['服务器没有及时回应']

    def post():
        try:
            with urllib.request.urlopen(request(address, title, message), timeout=TIMEOUT):
                why[0] = ''
        except Exception as e:
            why[0] = f'服务器返回 {e.code}' if hasattr(e, 'code') else f'无法连接（{type(getattr(e, "reason", e)).__name__}）'

    posting = threading.Thread(target=post, daemon=True)
    posting.start()
    posting.join(TOTAL)
    return why[0]


def finished():
    """用户自己停止的不用通知，因反作弊停止的要。只运行了测试通知时，那一条就够了。"""
    tasks = record.run.get('tasks') or []
    if not record.address or all(task.get('test') for task in tasks):
        return
    if anticheat.tripped.is_set() or not record.run['stopped']:
        record.notified(send(record.address, *summary(record.run)))


class TestNotice(CustomAction):
    def run(self, context, argv):
        if record.last:
            record.last['test'] = True
        if not record.address:
            why = '请先在「设置 → 任务设置 → 通知」中填写通知地址'
        else:
            why = send(record.address, 'MaaDNA', '这是一条测试通知')
        say(context, f'测试通知发送失败：{why}' if why else '测试通知已发送，请在接收通知的设备上查看')
        return not why


class AskLogin(CustomAction):
    """请用户登录游戏。用户可能不在电脑前，所以不等运行结束就发通知。已经提醒过时返回失败。"""

    TEXT = '游戏需要登录。请在 10 分钟内手动登录，登录后任务会自动继续'

    def __init__(self):
        super().__init__()
        self.asked = False

    def run(self, context, argv):
        if self.asked:
            return False
        self.asked = True
        say(context, self.TEXT, display=['log', 'dialog', 'notification'])
        if record.address and (why := send(record.address, 'MaaDNA', self.TEXT)):
            say(context, f'登录提醒发送失败：{why}')
        return True
