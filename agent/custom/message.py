"""往界面的日志里写消息。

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
