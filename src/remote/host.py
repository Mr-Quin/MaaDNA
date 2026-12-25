"""装在运行游戏的电脑上的一半：客户端通过 SSH 运行 agent/remote.py，在这里打开程序并回答网页界面的端口。

SSH 登录后运行的程序没有桌面，所以要靠计划任务在桌面上打开 MaaDNA。
"""

import json
import os
import re
import subprocess
import time
import urllib.request

from src.run.record import patiently

TASK = 'MaaDNA'
START_WAIT = 90

# 回答里的 state
OPEN, CLOSED, NO_PAGE, NO_TASK, NO_GUARD, NOT_STARTED, STUCK = 'open', 'closed', 'nopage', 'notask', 'noguard', 'notstarted', 'stuck'
OUTDATED, BUSY = 'outdated', 'busy'

# 客户端把程序装在这里，也只更新这里的程序
OWN = ('Programs', 'MaaDNA')

# 只有应用了 tools/mxu/web-guard.patch 的界面程序里有这段文字
GUARD = b'mxu-web-guard'

# 没有找到时 PowerShell 也会以 1 退出，所以查询的最后都要 exit 0。
# 输出不是 UTF-8，路径要在 PowerShell 里比较，不能输出后再比
RUNNING = """
Get-Process MaaDNA -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $env:DNA_EXE } | ForEach-Object {
  'running'
  Get-NetTCPConnection -State Listen -OwningProcess $_.Id -ErrorAction SilentlyContinue | ForEach-Object { $_.LocalPort }
}
exit 0
"""
# 别的用户也可能有自己的 MaaDNA。不能用他们的，更不能用管理员权限去运行他们文件夹里的程序
MINE = r"""
$me = [Security.Principal.WindowsIdentity]::GetCurrent().User
function Mine($user) { try { ([Security.Principal.NTAccount]$user).Translate($me.GetType()) -eq $me } catch { $user -eq $me.Value } }
"""
FIND_TASK = (
    MINE
    + """
Get-ScheduledTask -TaskName $env:DNA_TASK -TaskPath '\\' -ErrorAction SilentlyContinue | ForEach-Object {
  if ((Mine $_.Principal.UserId) -and $_.Actions[0].Execute.Trim('"') -eq $env:DNA_EXE -and $_.Actions[0].Arguments -eq '--tray') { 'found' }
}
exit 0
"""
)
# 默认 72 小时后会强行结束，用电池时不启动，优先级也低于正常
MAKE_TASK = """
$ErrorActionPreference = 'Stop'
$do = New-ScheduledTaskAction -Execute $env:DNA_EXE -Argument '--tray' -WorkingDirectory (Split-Path $env:DNA_EXE)
$as = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Highest
$how = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -Priority 4
Register-ScheduledTask -TaskName $env:DNA_TASK -Action $do -Principal $as -Settings $how -Force | Out-Null
"""
# 只关闭由客户端打开的程序。不能连子进程一起结束：游戏可能就是它打开的
CLOSE = """
$ErrorActionPreference = 'Stop'
$found = @(Get-Process MaaDNA | Where-Object { $_.Path -eq $env:DNA_EXE })
$line = (Get-CimInstance Win32_Process -Filter "ProcessId=$($found[0].Id)").CommandLine
if ($found.Count -ne 1 -or $line -notmatch ' --tray$') { exit 1 }
Stop-Process -Id $found[0].Id -Force
$found[0].WaitForExit(20000) | Out-Null
"""
START_TASK = "Start-ScheduledTask -TaskName $env:DNA_TASK -TaskPath '\\' -ErrorAction Stop"


class Host:
    def __init__(self, root, data=None, shell=None, answers=None, busy=None, sleep=time.sleep):
        self.root = root
        self.exe = os.path.join(root, 'MaaDNA.exe')
        self.settings = os.path.join(data or root, 'config', 'mxu-MaaDNA.json')
        self.shell, self.sleep = shell or self.powershell, sleep
        self.answers, self.busy = answers or page_answers, busy or in_use

    def powershell(self, script):
        """返回输出的各行，出错时返回 None。路径放在环境变量里，不用考虑引号。"""
        done = subprocess.run(
            ['powershell', '-NoProfile', '-NonInteractive', '-Command', script],
            capture_output=True,
            timeout=60,
            env={**os.environ, 'DNA_EXE': self.exe, 'DNA_TASK': TASK},
        )
        return None if done.returncode else done.stdout.decode(errors='replace').split('\n')

    def look(self):
        found = [line.strip() for line in self.shell(RUNNING) or []]
        if 'running' not in found:
            return {'state': CLOSED}
        # 除了网页界面，程序和 agent 通信时也会监听端口
        for port in sorted({int(line) for line in found if line.isdigit()}):
            if self.answers(port):
                return {'state': OPEN, 'port': port}
        return {'state': NO_PAGE}

    def open(self, newest=''):
        """已经打开时不会再开一个，也不影响正在运行的任务。newest 是客户端能装的版本，比这里的新时先回答要更新。"""
        found = {**self.look(), 'version': self.version()}
        if self.outdated(newest) and (found['state'] == CLOSED or found['state'] == OPEN and not self.busy(found['port'])):
            return {'state': OUTDATED}
        if found['state'] == CLOSED:
            if not (self.page_on() or self.guarded()):
                return {'state': NO_GUARD}
            if not self.has_task() and self.shell(MAKE_TASK) is None:
                return {'state': NO_TASK}
            self.turn_page_on()
            if self.shell(START_TASK) is None:
                return {'state': NOT_STARTED}
        elif found['state'] == OPEN or not self.page_on():
            return found
        for _ in range(START_WAIT):
            self.sleep(1)
            found = {**self.look(), 'version': self.version()}
            if found['state'] == OPEN:
                return found
        return {'state': NOT_STARTED if found['state'] == CLOSED else STUCK}

    def close(self):
        """换成新版本之前由安装脚本运行。was_open 表示换好以后要再打开。"""
        found = self.look()
        if found['state'] == CLOSED:
            return {'state': CLOSED, 'was_open': False}
        if found['state'] != OPEN or self.busy(found['port']) or self.shell(CLOSE) is None:
            return {'state': BUSY}
        return {'state': CLOSED, 'was_open': True}

    def has_task(self):
        """同名的任务可能打开的是另一个文件夹里的程序，也可能会弹出窗口。"""
        return 'found' in [line.strip() for line in self.shell(FIND_TASK) or []]

    def guarded(self):
        with open(self.exe, 'rb') as f:
            return GUARD in f.read()

    def outdated(self, newest):
        own = os.path.join(os.environ.get('LOCALAPPDATA', ''), *OWN)
        if not newest or os.path.normcase(self.root) != os.path.normcase(own):
            return False
        return older(self.version(), newest)

    def version(self):
        with open(os.path.join(self.root, 'interface.json'), encoding='utf-8') as f:
            return json.load(f)['version']

    def read_settings(self):
        try:
            with open(self.settings, encoding='utf-8') as f:
                return json.load(f)
        except FileNotFoundError:
            # 刚装好，还没有打开过。缺了主题和语言，MXU 不会自己补上默认值
            return {'version': '1.0', 'instances': [], 'settings': {'theme': 'system', 'language': 'system'}}

    def page_on(self):
        return bool(self.read_settings().get('settings', {}).get('webServerEnabled', False))

    def turn_page_on(self):
        """只能在程序关闭时改，打开着的程序会用自己的设置覆盖这个文件。"""
        if self.page_on():
            return
        saved = self.read_settings()
        # 以前可能开过局域网访问。这里只需要本机能打开
        saved.setdefault('settings', {}).update(webServerEnabled=True, allowLanAccess=False)
        os.makedirs(os.path.dirname(self.settings), exist_ok=True)
        half = f'{self.settings}.{os.getpid()}'
        with open(half, 'w', encoding='utf-8') as f:
            json.dump(saved, f, ensure_ascii=False, indent=2)
        patiently(lambda: os.replace(half, self.settings))


def older(version, newest):
    def numbers(text):
        return [int(n) for n in re.findall(r'\d+', text)[:3]]

    return numbers(version) < numbers(newest)


def ask_page(port, what):
    # 系统设了代理时，默认会把发给本机的请求也交给代理
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f'http://127.0.0.1:{port}/api/maa/{what}', timeout=3) as got:
        return json.load(got)


def page_answers(port):
    try:
        return 'initialized' in ask_page(port, 'initialized')
    except (OSError, ValueError):
        return False


def in_use(port):
    """有任务在运行或准备启动，或者有人打开着窗口。"""
    now = ask_page(port, 'state')
    return bool(now['window_visible'] or now['starting'] or any(one['is_running'] for one in now['instances'].values()))
