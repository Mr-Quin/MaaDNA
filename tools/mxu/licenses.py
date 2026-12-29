"""收集编译进界面程序的 Rust 和 npm 组件的许可证，写成一个文本文件，内容相同的许可证只写一次。

用法：python tools/mxu/licenses.py <MXU 文件夹> <输出文件>
在构建所用的系统上运行，并且已经装好依赖。各系统用到的 Rust 组件不一样。
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

NAMES = ('LICENSE', 'LICENCE', 'COPYING', 'NOTICE', 'UNLICENSE')


def run(folder, *command):
    # Windows 上 pnpm 是 .cmd，要用完整路径才能启动
    done = subprocess.run([shutil.which(command[0]), *command[1:]], cwd=folder, check=True, capture_output=True)
    return json.loads(done.stdout)


def crates(folder):
    host = subprocess.run(['rustc', '-vV'], check=True, capture_output=True, text=True).stdout
    target = next(line.split()[1] for line in host.splitlines() if line.startswith('host:'))
    found = run(folder, 'cargo', 'metadata', '--format-version', '1', '--locked', '--filter-platform', target)
    packages = {p['id']: p for p in found['packages']}
    uses = {n['id']: n['deps'] for n in found['resolve']['nodes']}
    root = found['resolve']['root']
    left, seen = [root], set()
    while left:
        name = left.pop()
        if name not in seen:
            seen.add(name)
            # kind 为空的是普通依赖，其余只在构建和测试时使用
            left += [d['pkg'] for d in uses[name] if any(k['kind'] is None for k in d['dep_kinds'])]
    for name in seen - {root}:
        p = packages[name]
        yield p['name'], p['version'], p['license'], p['repository'], Path(p['manifest_path']).parent


def modules(folder):
    for license, packages in run(folder, 'pnpm', 'licenses', 'list', '--prod', '--json').items():
        for p in packages:
            for version, path in zip(p['versions'], p['paths'], strict=True):
                yield p['name'], version, license, p.get('homepage'), Path(path)


def collect(packages):
    lines, texts = [], {}
    for name, version, license, home, path in sorted(packages, key=lambda p: p[:2]):
        lines.append(f'{name} {version}  {license or "见许可证文件"}  {home or ""}'.rstrip())
        for file in sorted(path.iterdir()):
            if file.is_file() and file.name.upper().startswith(NAMES):
                text = '\n'.join(line.rstrip() for line in file.read_text('utf-8', 'replace').strip().splitlines())
                texts.setdefault(text, []).append(f'{name} {version}')
    return lines, texts


def main(mxu, out):
    lines, texts = collect([*crates(mxu / 'src-tauri'), *modules(mxu)])
    parts = ['MaaDNA 的界面程序包含以下 Rust 和 npm 组件，许可证全文见列表之后。\n\n' + '\n'.join(lines)]
    parts += [f'{"、".join(names)}\n\n{text}' for text, names in texts.items()]
    out.write_text(f'\n\n{"=" * 78}\n\n'.join(parts) + '\n', 'utf-8')
    print(f'{len(lines)} 个组件，{len(texts)} 份许可证，{out.stat().st_size >> 10} KB')


if __name__ == '__main__':
    main(Path(sys.argv[1]), Path(sys.argv[2]))
