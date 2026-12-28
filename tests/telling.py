# 记下任务报告的进度和结果
from unittest.mock import patch

from custom import message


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
