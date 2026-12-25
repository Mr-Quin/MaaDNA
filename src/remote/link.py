"""用 SSH 连到运行游戏的电脑：让那边打开 MaaDNA，再把它的网页界面接到本机的端口上。"""

import os
import re
import socket
import subprocess
import threading
import time

from src.remote import host as H
from src.remote import package
from src.remote.ssh import HIDDEN, SSH, UNKNOWN, LinkError, answer, powershell, run

RETRY = 5
# 隔几秒看一次网页界面还能不能打开，连着几次不能就当断了
CHECK, MISSES = 3, 3

IDLE, WORKING, CONNECTED, FAILED = 'idle', 'working', 'connected', 'failed'

MISSING = 'missing'

# 没有填程序目录时依次找：正在运行的、计划任务打开的、客户端装的
RUN = r'''
$ProgressPreference = 'SilentlyContinue'
$folder = '{folder}'.TrimEnd('\')
if (-not $folder) {{
  {mine}
  $exes = @(Get-CimInstance Win32_Process -Filter "Name='MaaDNA.exe'" | Where-Object {{
    (Invoke-CimMethod -InputObject $_ -MethodName GetOwnerSid).Sid -eq $me.Value
  }} | ForEach-Object {{ $_.ExecutablePath }})
  $exes += Get-ScheduledTask -TaskName '{task}' -TaskPath '\' -ErrorAction SilentlyContinue |
    Where-Object {{ Mine $_.Principal.UserId }} | ForEach-Object {{ $_.Actions[0].Execute.Trim('"') }}
  $exes += "$env:LOCALAPPDATA\{own}\MaaDNA.exe"
  $exe = $exes | Where-Object {{ $_ -and (Test-Path -LiteralPath $_) }} | Select-Object -First 1
  if (-not $exe) {{ '{{"state": "missing"}}'; exit }}
  $folder = Split-Path $exe
}}
if (-not (Test-Path -LiteralPath $folder -PathType Container)) {{ '{{"state": "nofolder"}}'; exit }}
if (-not (Test-Path -LiteralPath "$folder\MaaDNA.exe")) {{ '{{"state": "notapp"}}'; exit }}
if (-not (Test-Path -LiteralPath "$folder\agent\remote.py")) {{ '{{"state": "old"}}'; exit }}
& "$folder\python\python.exe" "$folder\agent\remote.py" {what}
'''

SAID = {
    MISSING: '远程电脑上的 MaaDNA 安装后被删除。请检查安全软件的隔离记录，将 MaaDNA 恢复或添加到信任列表，然后重新连接。',
    'nofolder': '远程电脑上未找到文件夹「{folder}」。请检查程序目录。',
    'notapp': '「{folder}」中未找到 MaaDNA.exe。请填写 MaaDNA.exe 所在文件夹的完整路径。',
    'old': '远程电脑上的 MaaDNA 版本过旧，不支持远程控制。请更新后重新连接。',
    H.CLOSED: '远程电脑上的 MaaDNA 已关闭。请重新连接。',
    H.NO_PAGE: '远程电脑上的 MaaDNA 已打开，但未启用网页界面。请退出远程电脑上的 MaaDNA，然后重新连接，连接时会自动启用。',
    H.NO_TASK: '无法在远程电脑上创建计划任务。SSH 用户需要有管理员权限。',
    H.NO_GUARD: '远程电脑上的 MaaDNA 使用的 MXU 未应用本项目的补丁，启用网页界面不安全。请改用应用补丁后构建的 MXU。',
    H.NOT_STARTED: '无法启动远程电脑上的 MaaDNA。请确认远程电脑已登录 Windows，且登录的用户与 SSH 用户相同。',
    H.STUCK: '远程电脑上的 MaaDNA 已启动，但网页界面没有响应。请退出远程电脑上的 MaaDNA，然后重新连接。',
    'error': '远程电脑上的 MaaDNA 出错：{why}',
}


def free_port(wanted=12701):
    """尽量每次用同一个端口：浏览器按端口保存界面的主题和布局。"""
    for port in (wanted, 0):
        with socket.socket() as s:
            # 刚断开的端口过一会才能再用。Windows 上这个选项会抢走别的程序正在用的端口
            if os.name == 'posix':
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(('127.0.0.1', port))
            except OSError:
                continue
            return s.getsockname()[1]


def command(folder, what):
    # PowerShell 把弯引号也当作单引号
    quoted = re.sub("(['\u2018\u2019\u201a\u201b])", r'\1\1', folder)
    return powershell(RUN.format(folder=quoted, what=what, task=H.TASK, mine=H.MINE, own='\\'.join(H.OWN)))


def ask(machine, what):
    """在那台电脑上运行 agent/remote.py，返回它的回答。"""
    return answer(run([*SSH, '--', machine['host'], command(machine['folder'], what)], H.START_WAIT * 4))


def open_tunnel(host, local, port):
    """让那边运行一个一直等输入的命令：客户端不管怎么退出，输入都会断，ssh 就跟着结束，不会留下来。"""
    return subprocess.Popen(
        [*SSH, '-o', 'ExitOnForwardFailure=yes', '-L', f'127.0.0.1:{local}:127.0.0.1:{port}', '--', host, 'cmd /c "findstr x > nul"'],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=HIDDEN,
    )


class Link:
    """一次只连一台。连接在自己的线程里进行，界面隔一会儿来看 state()。"""

    def __init__(self, ask=ask, open_tunnel=open_tunnel, install=package.install, answers=H.page_answers, sleep=None, clock=time.monotonic):
        self.ask, self.open_tunnel, self.install = ask, open_tunnel, install
        self.answers, self.sleep, self.clock = answers, sleep, clock
        self.lock = threading.Lock()
        self.stopped = threading.Event()
        self.thread = None
        self.now = self.fresh()

    @staticmethod
    def fresh(name='', state=IDLE, text=''):
        """times 是接上过几次，note 是连上以后还要让用户知道的事。"""
        return {'state': state, 'name': name, 'text': text, 'url': '', 'times': 0, 'note': ''}

    def state(self):
        with self.lock:
            return dict(self.now)

    def say(self, stopped, **what):
        with self.lock:
            if not stopped.is_set():
                self.now.update(what)

    def connect(self, machine):
        with self.lock:
            self.stopped.set()
            self.stopped = stopped = threading.Event()
            self.now = self.fresh(machine['name'], WORKING, '正在连接')
            self.thread = threading.Thread(target=self.work, args=(machine, stopped), name='remote-link', daemon=True)
            self.thread.start()

    def disconnect(self, wait=0):
        """马上断开。线程可能还在等那边回答，等到以后自己结束。"""
        with self.lock:
            self.stopped.set()
            self.now = self.fresh()
        if self.thread:
            self.thread.join(wait)

    def wait(self, stopped, seconds):
        if self.sleep:
            self.sleep(seconds)
        else:
            stopped.wait(seconds)

    def work(self, machine, stopped):
        linked = False
        while not stopped.is_set():
            try:
                self.hold(machine, stopped, self.port(self.ask(machine, 'look') if linked else self.open(machine, stopped), machine))
                linked = True
                self.say(stopped, state=WORKING, text='连接已断开，正在重新连接')
            except Closed as e:
                self.say(stopped, state=FAILED, text=str(e), url='')
                return
            except Exception as e:
                # 连上过就一直重连：多半是自己这台电脑睡眠了或者网络断了一下
                said = str(e) if isinstance(e, LinkError) else f'连接失败：{e}'
                if not linked:
                    self.say(stopped, state=FAILED, text=said, url='')
                    return
                self.say(stopped, state=WORKING, text=f'正在重新连接：{said}')
            self.wait(stopped, RETRY)

    def open(self, machine, stopped):
        """让那边打开程序。还没有安装，或者装的版本比客户端旧时，先装好。"""
        newest = package.version()
        found = self.ask(machine, f'open {newest}')
        if found.get('state') not in (MISSING, H.OUTDATED):
            if H.older(found.get('version', newest), newest):
                self.say(
                    stopped,
                    note=f'远程电脑上的 MaaDNA 版本较旧（{found["version"]}）。请在任务结束后重新连接，以更新到 {newest}。如果仍未更新，请先退出远程电脑上的 MaaDNA。',
                )
            return found
        try:
            self.install(machine, lambda text: self.say(stopped, text=text), stopped)
        except Exception as e:
            # 更新不了时，旧的还能用
            if found['state'] == MISSING:
                raise
            self.say(stopped, note=f'未能更新 MaaDNA，正在使用旧版本：{e}')
        if stopped.is_set():
            return found
        self.say(stopped, text='正在启动 MaaDNA')
        return self.ask(machine, 'open')

    def port(self, found, machine):
        """那边网页界面的端口。"""
        state = found.get('state')
        if state == H.OPEN:
            return int(found['port'])
        if state not in SAID:
            raise LinkError(UNKNOWN)
        said = SAID[state].format(folder=machine['folder'], why=found.get('why', ''))
        raise (Closed if state == H.CLOSED else LinkError)(said)

    def hold(self, machine, stopped, port):
        """接上端口，一直等到断开。"""
        if stopped.is_set():
            return
        # 断开期间，本机的 MaaDNA 可能用了这个端口，所以每次都要重新找
        local = free_port()
        tunnel = self.open_tunnel(machine['host'], local, port)
        try:
            until = self.clock() + 30
            while not self.answers(local):
                if stopped.is_set():
                    return
                if tunnel.poll() is not None or self.clock() > until:
                    raise LinkError('无法连接到远程电脑上的网页界面。请确认远程电脑的 SSH 服务允许端口转发。')
                self.wait(stopped, 0.5)
            self.say(stopped, state=CONNECTED, text='', url=f'http://127.0.0.1:{local}/', times=self.now['times'] + 1)
            # 程序关掉时 ssh 还连着，不能只看 ssh
            missed = 0
            while not stopped.is_set() and tunnel.poll() is None and missed < MISSES:
                self.wait(stopped, CHECK)
                missed = 0 if self.answers(local) else missed + 1
        finally:
            if tunnel.poll() is None:
                tunnel.terminate()
                tunnel.wait(10)
            if tunnel.stdin:
                tunnel.stdin.close()


class Closed(LinkError):
    """程序已经关了，重连也没有用。"""
