"""一次运行的结果：每个任务什么时候开始和结束、结果和最后一条消息。

agent 边跑边写，agent/mcp.py 在另一个进程里读，不跑的时候也能读到上一次的。只用标准库。
"""

import contextlib
import json
import os
import subprocess
import time

GAME = 'EM-Win64-Shipping.exe'
RUNNING, DONE, FAILED, STOPPED, ABORTED, BROKEN = '运行中', '完成', '未完成', '已停止', '已中止', '意外中断'
# 这么久没有新记录时提醒一句。等密函刷新时也会这么久没有记录，所以不能说是卡住了
QUIET = 600
# 读写时文件正好被另一边或杀毒软件占用，过一会就好
TRIES, PAUSE = 10, 0.05


class Unknown(Exception):
    """现在看不出有没有任务在运行。"""


class Record:
    def __init__(self):
        self.path, self.mark, self.run = None, None, {}
        # 通知发到哪里。里面有用户的密钥，不写进文件
        self.address, self.settings_read = '', False

    def set_up(self, data):
        self.path, self.mark = where(data), stop_mark(data)
        self.run = {'pid': os.getpid(), 'began': time.time(), 'stopped': False, 'tasks': []}
        # 上一次运行没来得及处理的停止请求
        with contextlib.suppress(FileNotFoundError):
            os.remove(self.mark)

    def asked_to_stop(self):
        """有人在别处要求停止。同一个请求只返回一次。"""
        if not self.mark or not os.path.exists(self.mark):
            return False
        with contextlib.suppress(OSError):
            os.remove(self.mark)
        self.stop()
        return True

    def stop(self):
        if self.run:
            self.run['stopped'] = True
            self.save()

    def aborted(self):
        """停止后又开始了别的任务：刚才只是中止了一个步骤，运行还在继续。"""
        if self.run:
            self.run['stopped'] = False
        if self.last and self.last['result'] == STOPPED:
            self.last['result'] = ABORTED

    def begin(self, name, folder, waits=False, cleanup=False):
        """folder 是这个任务的运行记录在哪个文件夹。waits 是界面自带的任务，结束以前收不到停止请求。

        cleanup 是中止一个步骤后返回大世界，不是列表里的步骤，不计入结果。
        """
        if self.path:
            self.settings_read = False
            task = {'name': name, 'began': time.time(), 'ended': None, 'result': RUNNING, 'said': '', 'trace': folder, 'waits': waits}
            self.run['tasks'].append(task | ({'cleanup': True} if cleanup else {}))
            self.save()

    def said(self, text):
        # 冒号结尾的是截图的标题，不是消息
        if self.last and self.last['ended'] is None and not text.endswith('：'):
            self.last['said'] = text
            self.save()

    def end(self, result):
        if self.last:
            self.last.update(ended=time.time(), result=result)
            self.save()

    def notified(self, why):
        """why 是没能发送的原因，成功时是空的。"""
        self.run['notice'] = f'发送失败，{why}' if why else '已发送'
        self.save()

    @property
    def last(self):
        return self.run['tasks'][-1] if self.run.get('tasks') else None

    def save(self):
        # 一直写不进去也不能影响任务
        with contextlib.suppress(OSError):
            write(self.path, self.run)


def where(data):
    return os.path.join(data, 'config', 'run.json')


def stop_mark(data):
    return os.path.join(data, 'config', 'stop')


def write(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    half = f'{path}.{os.getpid()}'
    with open(half, 'w', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False)
    patiently(lambda: os.replace(half, path))


def patiently(do):
    for _ in range(TRIES - 1):
        with contextlib.suppress(PermissionError):
            return do()
        time.sleep(PAUSE)
    return do()


def processes():
    """{进程编号: 程序文件名}。远程登录看不到桌面上的窗口，但是看得到进程。"""
    if os.name != 'nt':
        return {}
    try:
        listed = subprocess.run(['tasklist', '/fo', 'csv', '/nh'], capture_output=True, timeout=20).stdout.decode(errors='replace')
    except (OSError, subprocess.SubprocessError):
        listed = ''
    rows = [line.strip('"').split('","') for line in listed.splitlines()]
    found = {int(row[1]): row[0] for row in rows if len(row) > 1 and row[1].isdigit()}
    if not found:
        raise Unknown('无法读取正在运行的程序列表，请稍后再试')
    return found


def read(path):
    def load():
        with open(path, encoding='utf-8') as f:
            return json.load(f)

    try:
        return patiently(load)
    except FileNotFoundError:
        return {'tasks': []}
    except (OSError, ValueError):
        raise Unknown('无法读取运行记录，请稍后再试') from None


def status(data, now=None, alive=None):
    """running 是现在有没有任务在运行；没有时 tasks 是上一次的。没有运行过时 tasks 是空的。"""
    now, alive = time.time() if now is None else now, processes() if alive is None else alive
    run = read(where(data))
    # 编号会被别的程序用到，所以也看是不是 Python
    running = alive.get(run.get('pid'), '').lower().startswith('python')
    tasks = [dict(t) for t in run['tasks']]
    for task in tasks:
        if task['ended'] is None and not running:
            task['result'] = BROKEN
    return {
        'running': running,
        'game_running': GAME.lower() in {name.lower() for name in alive.values()},
        'anti_cheat_stop': os.path.exists(os.path.join(data, 'config', 'anticheat_stop')),
        'stopping': running and (run.get('stopped', False) or os.path.exists(stop_mark(data))),
        'quiet_seconds': quiet(data, tasks, now) if running else None,
        'notice': run.get('notice'),
        'tasks': tasks,
    }


def request_stop(data, wait=20, look=status, sleep=time.sleep):
    """请正在运行的任务停止，等它停下。返回 (停下了没有, 说明)。"""
    found = look(data)
    if not found['running']:
        return True, '当前没有任务在运行'
    with open(stop_mark(data), 'w', encoding='utf-8'):
        pass
    for _ in range(wait):
        sleep(1)
        with contextlib.suppress(Unknown):
            found = look(data)
            if not found['running']:
                return True, '任务已停止'
    if found['tasks'] and found['tasks'][-1].get('waits'):
        return False, f'已发送停止请求。「{found["tasks"][-1]["name"]}」结束后，任务才会停止，列表中剩余的任务不会运行'
    return False, f'已发送停止请求，任务在 {wait} 秒内尚未停止。请稍后再次查看状态'


def quiet(data, tasks, now):
    """距离上一条运行记录多少秒。每走一步都会写一条。"""
    try:
        page = os.path.join(data, 'traces', tasks[-1]['trace'], 'trace.html')
        return max(0, round(now - os.path.getmtime(page)))
    except (OSError, IndexError, TypeError):
        return None


def clock(at):
    return time.strftime('%H:%M', time.localtime(at))


def told(task):
    """「委托密函：完成（19:02–19:40）。任务结束，共挑战 5 局」"""
    span = clock(task['began']) + (f'–{clock(task["ended"])}' if task['ended'] else ' 开始')
    return f'{task["name"]}：{task["result"]}（{span}）' + (f'。{task["said"]}' if task['said'] else '')


def lines(found):
    """status() 写成给人看的几行。"""
    yield f'任务：{RUNNING if found["running"] else "未运行"}{"（正在停止）" if found["stopping"] else ""}'
    yield f'游戏：{RUNNING if found["game_running"] else "未运行"}'
    if found['anti_cheat_stop']:
        yield '反作弊锁定：已锁定，请先在电脑上检查游戏'
    if (seconds := found['quiet_seconds']) is not None:
        ago = f'{seconds} 秒' if seconds < 60 else f'{seconds // 60} 分钟'
        yield f'最近记录：{ago}前' + ('，请留意任务是否卡住' if seconds >= QUIET else '')
    if found['tasks']:
        yield '本次运行：' if found['running'] else f'上次运行（{time.strftime("%m-%d", time.localtime(found["tasks"][0]["began"]))}）：'
        yield from (f'  {told(task)}' for task in found['tasks'])
    if found['notice']:
        yield f'运行结束通知：{found["notice"]}'


def summary(run):
    """(标题, 内容)，运行结束时发送的通知。"""
    steps = [task for task in run['tasks'] if not task.get('cleanup')]
    results = [task['result'] for task in steps]
    counts = '，'.join(f'{results.count(r)} 项{r}' for r in (DONE, FAILED, ABORTED, STOPPED) if r in results)
    return f'MaaDNA：{counts}', '\n'.join(map(told, steps))
