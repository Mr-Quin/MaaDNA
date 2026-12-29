"""MaaFramework 的 Agent 进程，由界面启动，最后一个参数是连接用的标识。"""

import contextlib
import ctypes
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, ROOT]
LIBRARIES = os.path.join(ROOT, 'maafw')
if os.path.isdir(LIBRARIES):
    os.environ.setdefault('MAAFW_BINARY_PATH', LIBRARIES)
PIPELINES = [os.path.join(ROOT, folder, 'resource', 'base', 'pipeline') for folder in ('', 'assets')]

KEEP_DAYS = 7
CONTINUOUS, SYSTEM_REQUIRED, DISPLAY_REQUIRED = 0x80000000, 1, 2


def keep_awake():
    """不让电脑睡眠或关闭屏幕。只在调用它的线程结束前有效，所以要在主线程调用。"""
    if sys.platform == 'win32':
        ctypes.windll.kernel32.SetThreadExecutionState(CONTINUOUS | SYSTEM_REQUIRED | DISPLAY_REQUIRED)


def tidy(folder):
    """删除 folder 中很久没有写过的日志和调试图片。"""
    oldest = time.time() - KEEP_DAYS * 24 * 3600
    for here, inside, files in os.walk(folder):
        # os.walk 不进入符号链接，但会进入 Windows 的目录联接，里面可能是别处的文件
        inside[:] = [name for name in inside if not os.path.isjunction(os.path.join(here, name))]
        for name in files:
            path = os.path.join(here, name)
            # Windows 不让删除正在使用的文件
            with contextlib.suppress(OSError):
                if os.lstat(path).st_mtime < oldest:
                    os.remove(path)


def main():
    from maa.agent.agent_server import AgentServer
    from maa.tasker import Tasker

    if len(sys.argv) < 2:
        sys.exit('用法：python main.py <标识>。请从界面启动，不要直接运行。')
    data = os.environ.get('PI_USER_DATA_DIR') or ROOT
    debug = os.path.join(data, 'debug')
    tidy(debug)
    Tasker.set_log_dir(debug)

    import custom
    from custom.notify import finished
    from custom.report import refresh
    from custom.window import GameWindow
    from steps import Steps, Tasks, record, trace

    custom.register(AgentServer, data)
    record.set_up(data)
    trace.set_up(data, next(p for p in PIPELINES if os.path.isdir(p)))
    refresh(os.path.join(data, 'inventory'))
    AgentServer.add_context_sink(Steps())
    AgentServer.add_context_sink(GameWindow())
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
