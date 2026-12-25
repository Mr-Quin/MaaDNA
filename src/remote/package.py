"""远程电脑上没有 MaaDNA 时，下载和本机相同的版本，传过去装好。

安装包先下载到本机再用 scp 传过去：运行游戏的电脑不一定能连上 GitHub，传过去之前也能先核对。
"""

import hashlib
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request

from src.remote import ssh
from src.remote.host import OWN, TASK

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
URL = 'https://github.com/Mr-Quin/dna-autopilot/releases/download/{version}/{name}'
STORE = os.path.join(os.path.expanduser('~'), '.config', 'dna-autopilot', 'packages')
CHUNK = 1 << 18
SEND_WAIT, INSTALL_WAIT = 3600, 600

# 智能体的 MCP 进程在程序关闭时也会占着文件夹。换不了就不用先传安装包。
# MaaDNA 自己可以开着，换之前才关闭
IN_USE = r'''
$dir = "$env:LOCALAPPDATA\{own}\"
$using = Get-Process -ErrorAction SilentlyContinue | Where-Object {{
  $_.Path -and $_.Path.StartsWith($dir, 'OrdinalIgnoreCase') -and $_.Path -ne "$($dir)MaaDNA.exe"
}}
if ($using) {{ '{{"state": "busy"}}' }} else {{ '{{"state": "free"}}' }}
'''

# 用户的文件先移进新版本，最后才换成 $dir。所以 $dir 总是完整的：要么是旧版本，要么是带着设置的新版本。
# 断在中间时没有 $dir，客户端下次会重新安装，开头的 Restore 先把旧版本拼回来。
# 安全软件会短暂占用刚解压的文件，所以移动文件夹时要多试几次。
# 关闭和重新打开都在这里做：客户端随时可能断开，不能让那边的 MaaDNA 一直关着，错过定时执行
UNPACK = r'''
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$zip = "$env:USERPROFILE\{name}"
$dir = "$env:LOCALAPPDATA\{own}"; $new = "$dir.new"; $old = "$dir.old"
function Swap($from, $to) {{
  for ($i = 1; ; $i++) {{
    try {{ [IO.Directory]::Move($from, $to); return }} catch {{ if ($i -eq 10) {{ throw }}; Start-Sleep -Milliseconds 500 }}
  }}
}}
function Carry($from, $to) {{
  Get-ChildItem -LiteralPath $from -Force | ForEach-Object {{
    if (-not (Test-Path -LiteralPath "$to\$($_.Name)")) {{ Move-Item -LiteralPath $_.FullName $to }}
  }}
}}
function Restore {{
  if ((Test-Path -LiteralPath $dir) -or -not (Test-Path -LiteralPath $old)) {{ return }}
  if (Test-Path -LiteralPath $new) {{ Carry $new $old }}
  Swap $old $dir
}}
$said = 'failed'
$closed = $null
try {{
  if ((Get-FileHash -LiteralPath $zip).Hash -ne '{sha256}') {{ $said = 'damaged'; throw }}
  Restore
  foreach ($left in $new, $old) {{ if (Test-Path -LiteralPath $left) {{ Remove-Item -LiteralPath $left -Recurse -Force }} }}
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  [IO.Compression.ZipFile]::ExtractToDirectory($zip, $new)
  if (-not (Test-Path -LiteralPath "$new\MaaDNA.exe")) {{ throw }}
  if (Test-Path -LiteralPath $dir) {{
    if (Test-Path -LiteralPath "$dir\agent\remote.py") {{
      $closed = & "$dir\python\python.exe" "$dir\agent\remote.py" close | ConvertFrom-Json
      if ($closed.state -ne 'closed') {{ $said = 'running'; throw }}
    }}
    try {{ Swap $dir $old }} catch {{ $said = 'busy'; throw }}
    Carry $old $new
  }}
  Swap $new $dir
  $said = 'installed'
  Remove-Item -LiteralPath $old -Recurse -Force -ErrorAction SilentlyContinue
}} catch {{ try {{ Restore }} catch {{ }} }}
if ($closed.was_open) {{ Start-ScheduledTask -TaskName '{task}' -TaskPath '\' -ErrorAction SilentlyContinue }}
Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
"{{""state"": ""$said""}}"
'''

SAID = {
    'damaged': '安装包在传输过程中损坏。请重新连接。',
    'busy': '远程电脑上的 MaaDNA 文件正在使用中。请退出使用这些文件的程序（如已接入 MaaDNA 的智能体），然后重新连接。',
    'running': '远程电脑上的 MaaDNA 正在使用中。请在任务结束并关闭窗口后重新连接。',
    'failed': '无法在远程电脑上安装 MaaDNA。请检查远程电脑的磁盘空间，以及安全软件是否拦截了安装。',
}


def version():
    """本机的版本。从源码运行时文件在 assets 里。"""
    for folder in (ROOT, os.path.join(ROOT, 'assets')):
        try:
            with open(os.path.join(folder, 'interface.json'), encoding='utf-8') as f:
                return json.load(f)['version']
        except FileNotFoundError:
            pass
    raise ssh.LinkError('无法读取本机 MaaDNA 的版本。请重新安装 MaaDNA。')


def digest(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def opener(url, start):
    context = ssl.create_default_context()
    if sys.platform == 'darwin':
        # 放进程序里的 Python 自己找不到系统的根证书
        context.load_verify_locations('/etc/ssl/cert.pem')
    headers = {'User-Agent': 'dna-autopilot', **({'Range': f'bytes={start}-'} if start else {})}
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30, context=context)


def about(version, store=STORE, opener=opener):
    """安装包的大小和校验值。tools/install.py 把它们写在同名的 json 里，和安装包一起发布。"""
    name = f'MaaDNA-win-x86_64-{version}.zip'
    path = os.path.join(store, name.replace('.zip', '.json'))
    if not os.path.exists(path):
        try:
            with opener(URL.format(version=version, name=os.path.basename(path)), 0) as got:
                said = checked(got.read())
        except urllib.error.HTTPError as e:
            raise ssh.LinkError(f'无法下载 MaaDNA {version}（HTTP {e.code}）。') from None
        except OSError as e:
            raise ssh.LinkError(f'无法连接 GitHub。请检查网络后重新连接。（{getattr(e, "reason", e)}）') from None
        os.makedirs(store, exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(said, f)
    with open(path, encoding='utf-8') as f:
        return {'version': version, 'name': name, **checked(f.read())}


def checked(text):
    """这两个会写进在那边运行的脚本。"""
    said = json.loads(text)
    return {'size': int(said['size']), 'sha256': bytes.fromhex(said['sha256']).hex()}


def download(package, say, stopped, store=STORE, opener=opener):
    """返回安装包的路径。中断后下次接着下载。"""
    path = os.path.join(store, package['name'])
    if os.path.exists(path) and digest(path) == package['sha256']:
        return path
    os.makedirs(store, exist_ok=True)
    part = path + '.part'
    have = os.path.getsize(part) if os.path.exists(part) else 0
    if have != package['size']:
        try:
            with opener(URL.format(**package), have) as got, open(part, 'ab' if got.status == 206 else 'wb') as f:
                have = f.tell()
                while chunk := got.read(CHUNK):
                    if stopped.is_set():
                        raise ssh.LinkError('已取消')
                    f.write(chunk)
                    have += len(chunk)
                    say(f'正在下载 MaaDNA：{have * 100 // package["size"]}%')
        except urllib.error.HTTPError as e:
            # 416 是上次留下的文件比安装包还大
            if e.code == 416:
                os.remove(part)
            raise ssh.LinkError(f'无法下载 MaaDNA {package["version"]}（HTTP {e.code}）。') from None
        except OSError as e:
            raise ssh.LinkError(
                f'下载 MaaDNA 时连接中断。请检查网络后重新连接，下载会从中断处继续。（{getattr(e, "reason", e)}）'
            ) from None
    if digest(part) != package['sha256']:
        if os.path.getsize(part) >= package['size']:
            os.remove(part)
            # 发布的安装包可能换过，校验值也要重新下载
            about_it = path.replace('.zip', '.json')
            if os.path.exists(about_it):
                os.remove(about_it)
        raise ssh.LinkError('MaaDNA 安装包下载不完整。请重新连接。')
    os.replace(part, path)
    kept = (package['name'], package['name'].replace('.zip', '.json'))
    for name in os.listdir(store):
        if re.fullmatch(r'MaaDNA-.+\.(zip|zip\.part|json)', name) and name not in kept:
            os.remove(os.path.join(store, name))
    return path


def send(host, path, stopped):
    """传到那边登录后所在的用户文件夹。"""
    # scp 用冒号分开地址和路径，IPv6 地址要放在方括号里
    user, at, address = host.rpartition('@')
    to = f'{user}{at}[{address}]' if ':' in address else host
    done = ssh.run(['scp', '-q', *ssh.OPTIONS, '--', path, f'{to}:{os.path.basename(path)}'], SEND_WAIT, stopped)
    if done.returncode:
        raise ssh.LinkError(ssh.explain(done.stderr))


def script(which, **package):
    return ssh.powershell(which.format(own='\\'.join(OWN), task=TASK, **package))


def tell(host, command, wait):
    said = ssh.answer(ssh.run([*ssh.SSH, '--', host, command], wait))['state']
    if said in SAID:
        raise ssh.LinkError(SAID[said])


def install(machine, say, stopped):
    tell(machine['host'], script(IN_USE), 60)
    package = about(version())
    path = download(package, say, stopped)
    say(f'正在传输 MaaDNA（{package["size"] >> 20} MB）')
    send(machine['host'], path, stopped)
    say('正在远程电脑上安装 MaaDNA')
    # 从这里开始不能取消，断在半路会留下没换完的文件夹
    tell(machine['host'], script(UNPACK, **package), INSTALL_WAIT)
