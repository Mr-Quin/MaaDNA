"""检查仓库里有没有不该公开的东西：没看过的图片和别的二进制文件、运行时写的文件、本机路径、邮箱、内网地址。

加一张看过的图片：git add -f 图片，然后 python .github/check_repo.py --accept
"""

import hashlib
import re
import subprocess
import sys
from pathlib import Path

LIST = Path(__file__).with_name('reviewed-files.txt')
PRIVATE = {
    '本机用户目录': re.compile(r'[A-Za-z]:[\\/]+Users[\\/]+\w+|/Users/\w+|/home/\w+'),
    '邮箱': re.compile(r'[\w.+-]+@[\w-]+\.(?:com|cn|net|org|me|io|fish)\b'),
    '内网地址': re.compile(
        r'\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01])|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7]))\.\d{1,3}\.\d{1,3}\b'
    ),
}
# 程序运行时写在这里，里面有画面上读到的名字和聊天，还有会话的令牌
RUNTIME = {'config', 'inventory', 'traces', 'recordings', 'debug', 'install'}
EXAMPLES = {'me@192.168.1.5', '192.168.1.5'}
# licenses/ 里的许可证原文带有作者的邮箱
AUTHORS = {'jseward@acm.org', 'Todd.Miller@courtesan.com'}


def tracked():
    out = subprocess.run(['git', 'ls-files', '-z'], capture_output=True, check=True).stdout.decode('utf-8')
    return [Path(name) for name in out.split('\0') if name and Path(name).is_file()]


def main():
    binary, found = {}, []
    for path in tracked():
        if path.parts[0] in RUNTIME:
            found.append(f'{path.as_posix()} 是程序运行时写的文件，不能提交')
        data = path.read_bytes()
        try:
            text = data.decode('utf-8')
        except UnicodeDecodeError:
            text = None
        if text is None or '\0' in text:
            binary[path.as_posix()] = hashlib.sha256(data).hexdigest()
            continue
        for number, line in enumerate(text.splitlines(), 1):
            for what, pattern in PRIVATE.items():
                found += [f'{path.as_posix()}:{number} {what}：{hit}' for hit in pattern.findall(line) if hit not in EXAMPLES | AUTHORS]
    if '--accept' in sys.argv:
        LIST.write_text(''.join(f'{digest}  {name}\n' for name, digest in sorted(binary.items())), encoding='utf-8', newline='\n')
        return 0
    reviewed = dict(reversed(line.split('  ', 1)) for line in LIST.read_text(encoding='utf-8').splitlines())
    found += [
        f'{name} 是没有登记过的二进制文件，请先确认里面没有个人信息' for name, digest in binary.items() if reviewed.get(name) != digest
    ]
    print('\n'.join(found) or '没有发现问题')
    return 1 if found else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
