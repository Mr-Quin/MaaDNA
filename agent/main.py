"""MaaFramework 的 Agent 进程，由界面启动，最后一个参数是连接用的标识。"""

import ctypes
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, ROOT]
LIBRARIES = os.path.join(ROOT, 'maafw')
if os.path.isdir(LIBRARIES):
    os.environ.setdefault('MAAFW_BINARY_PATH', LIBRARIES)
PIPELINES = [os.path.join(ROOT, folder, 'resource', 'base', 'pipeline') for folder in ('', 'assets')]

CONTINUOUS, SYSTEM_REQUIRED, DISPLAY_REQUIRED = 0x80000000, 1, 2


def keep_awake():
    """不让电脑睡眠或关闭屏幕。只在调用它的线程结束前有效，所以要在主线程调用。"""
    if sys.platform == 'win32':
        ctypes.windll.kernel32.SetThreadExecutionState(CONTINUOUS | SYSTEM_REQUIRED | DISPLAY_REQUIRED)


def main():
    from maa.agent.agent_server import AgentServer
    from maa.tasker import Tasker

    if len(sys.argv) < 2:
        sys.exit('用法：python main.py <标识>。请从界面启动，不要直接运行。')
    data = os.environ.get('PI_USER_DATA_DIR') or ROOT
    Tasker.set_log_dir(os.path.join(data, 'debug'))

    import custom
    from custom.notify import finished
    from custom.report import refresh
    from steps import Steps, Tasks, record, trace

    custom.register(AgentServer, data)
    record.set_up(data)
    trace.set_up(data, next(p for p in PIPELINES if os.path.isdir(p)))
    refresh(os.path.join(data, 'inventory'))
    AgentServer.add_context_sink(Steps())
    AgentServer.add_tasker_sink(Tasks())
    if not AgentServer.start_up(sys.argv[-1]):
        sys.exit('无法与界面建立连接')
    keep_awake()
    AgentServer.join()
    record.save()
    finished()
    AgentServer.shut_down()


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
