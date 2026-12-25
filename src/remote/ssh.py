"""运行 ssh 和 scp。"""

import base64
import json
import subprocess
import time

HIDDEN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
# 不问密码也不问指纹：这里没有地方输入。
# 不用共享连接：断开以后，端口会在共享的那个连接上一直开着
SETTINGS = ('BatchMode=yes', 'ConnectTimeout=10', 'ServerAliveInterval=10', 'ServerAliveCountMax=3', 'ControlMaster=no', 'ControlPath=none')
OPTIONS = [part for setting in SETTINGS for part in ('-o', setting)]
SSH = ['ssh', *OPTIONS]
UNKNOWN = '无法识别远程电脑返回的信息。请确认远程电脑上的 MaaDNA 为最新版本。'


class LinkError(Exception):
    pass


def run(args, wait, stopped=None):
    """stopped 是用户取消时会 set 的事件。"""
    try:
        does = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=HIDDEN)
    except FileNotFoundError:
        raise LinkError(f'本机未找到 {args[0]} 命令。请安装 SSH 客户端并检查环境变量。') from None
    end = time.monotonic() + wait
    while True:
        try:
            out, err = does.communicate(timeout=0.5)
            return subprocess.CompletedProcess(args, does.returncode, out, err)
        except subprocess.TimeoutExpired:
            cancelled = stopped and stopped.is_set()
            if cancelled or time.monotonic() > end:
                does.kill()
                does.communicate()
                raise LinkError('已取消' if cancelled else '远程电脑响应超时。请检查网络连接。') from None


def powershell(script):
    """那边登录后可能是 cmd，也可能是 PowerShell，引号的写法不一样，所以整段编码后再传。"""
    return f'powershell -NoProfile -NonInteractive -EncodedCommand {base64.b64encode(script.encode("utf-16-le")).decode()}'


def answer(done):
    """那边输出的一行 JSON。"""
    for line in reversed(done.stdout.decode('utf-8', 'replace').splitlines()):
        if line.startswith('{'):
            return json.loads(line)
    # ssh 自己出错时退出代码是 255，其他都是那边的命令出错
    raise LinkError(explain(done.stderr) if done.returncode == 255 else UNKNOWN)


def explain(stderr):
    text = stderr.decode('utf-8', 'replace').strip()
    if 'Host key verification failed' in text:
        return 'SSH 主机密钥验证失败。请先在终端中连接远程电脑，核对主机密钥指纹。'
    if 'Permission denied' in text:
        return 'SSH 登录失败。请检查用户名和密钥配置。'
    # Mac 上的程序第一次访问局域网时系统会询问，没有允许时 ssh 只会说 No route to host
    if 'No route' in text and '.app/Contents/' in __file__:
        return '无法连接到远程电脑。若 macOS 询问是否允许访问本地网络，请点击「允许」，然后重新连接。也可以在「系统设置 → 隐私与安全性 → 本地网络」中允许 MaaDNA。若已允许，请确认远程电脑已开机。'
    if any(s in text for s in ('timed out', 'Could not resolve', 'No route', 'refused')):
        return '无法连接到远程电脑。请确认电脑已开机，并检查网络和 SSH 地址。'
    return f'SSH 连接失败：{text.splitlines()[-1] if text else "未知错误"}'
