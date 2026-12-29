"""每个步骤开始时检查游戏窗口的宽高比，游戏窗口关闭时说明原因。

流水线没有所有任务都经过的节点，只有框架的通知每个任务都会收到。
"""

from maa.context import ContextEventSink
from steps import BUILT_IN, record, trace

from custom.message import say

# 这些任务不看游戏画面
NO_GAME = {*BUILT_IN, 'LiftStopMain', 'TestNoticeMain', 'AdviceMain'}
# 1366×768 和 1360×768 也当作 16:9，画面拉伸不到 1% 不影响点击
TOLERANCE = 0.01
CLOSED = '游戏窗口已关闭'


def is_wide(width, height):
    return abs(width * 9 / (height * 16) - 1) <= TOLERANCE


class GameWindow(ContextEventSink):
    def __init__(self):
        super().__init__()
        self.checked = None

    def on_raw_notification(self, context, msg, details):
        if msg == 'Node.PipelineNode.Starting' and details['name'] == trace.entry and details['task_id'] != self.checked:
            self.checked = details['task_id']
            if trace.entry not in NO_GAME:
                self.check_size(context)
        elif msg == 'Node.PipelineNode.Failed' and not context.tasker.controller.connected:
            # 一个步骤失败时，里外几层节点会依次失败
            if not record.last or record.last['said'] != CLOSED:
                say(context, CLOSED)

    def check_size(self, context):
        controller = context.tasker.controller
        # 截图缩小过，原来的大小要在截过一次图以后才读得到
        if not controller.post_screencap().wait().succeeded:
            return
        width, height = controller.resolution
        if not is_wide(width, height):
            now = f'游戏窗口的宽高比不是 16:9（当前为 {width}×{height}）'
            why = f'{now}。请在游戏设置中选择 16:9 的分辨率（如 1280×720），使用窗口模式时不要最大化窗口，然后重新运行任务'
            context.override_pipeline(
                {trace.entry: {'next': ['WindowWrongSize']}, 'WindowWrongSize': {'focus': {'Node.Action.Starting': why}}}
            )
