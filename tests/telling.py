# 记下任务告诉用户的话、进度和结果
from unittest.mock import patch

from custom import message
from maa.context import ContextEventSink


class Reports:
    def __init__(self, test):
        self.results, self.parts, self.until = [], [], []
        patcher = patch.object(message, 'report', self.report)
        patcher.start()
        test.addCleanup(patcher.stop)

    def report(self, context, what, value):
        if what == 'result':
            self.results.append(value)
        else:
            parts = [(p['done'], p['total'], p['unit']) for p in value['parts']]
            if [parts] != self.parts[-1:] or value['until'] != self.until[-1]:
                self.parts.append(parts)
                self.until.append(value['until'])

    def clear(self):
        """返回到现在为止的结果，然后重新开始记。"""
        results = list(self.results)
        for kept in (self.results, self.parts, self.until):
            kept.clear()
        return results


class Focus(ContextEventSink):
    """节点自己写给用户的话。"""

    def __init__(self, said):
        super().__init__()
        self.said = said

    def on_raw_notification(self, context, msg, details):
        if isinstance(told := (details.get('focus') or {}).get(msg), str):
            self.said.append(told)
