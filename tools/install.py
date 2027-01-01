"""在 Windows 上拼出可以直接运行的文件夹：界面、运行库、Python 环境、资源和 agent。
在 Mac 上拼出 MaaDNA.app，只用来远程控制，不需要模型。

用法：uv run --managed-python --no-project --python 3.12 python tools/install.py --mxu <MXU 的 zip，Mac 上是 MXU.app> --ocr <PP-OCR 模型文件夹> [--out install] [--package dist]
模型用 MaaCommonAssets 的 OCR/ppocr_v5/zh_cn，文件夹里是 det.onnx、rec.onnx 和 keys.txt。
"""

import argparse
import hashlib
import json
import os
import plistlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UNUSED_DLLS = (
    'MaaAdbControlUnit',
    'MaaGamepadControlUnit',
    'MaaIOSControlUnit',
    'MaaReplayControlUnit',
    'MaaRecordControlUnit',
    'ViGEmClient',
)
LICENSES = 'THIRD-PARTY.txt'
SKIP = shutil.ignore_patterns('__pycache__', '*.pyc')
# MaaFramework 要用微软的 C++ 运行库，刚装好的 Windows 上没有
RUNTIME = ('msvcp140', 'msvcp140_1', 'msvcp140_atomic_wait', 'concrt140', 'vcruntime140', 'vcruntime140_1')


def copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, target, dirs_exist_ok=True, ignore=SKIP)
    else:
        shutil.copy2(source, target)


def python(out):
    """独立的 Python，装好依赖，返回 python.exe。"""
    exe = out / 'python' / 'python.exe'
    if not exe.exists():
        # 自己就是 uv 装的独立 Python，整个复制过去就能用
        shutil.copytree(sys.base_prefix, out / 'python', ignore=SKIP)
    export = ['uv', 'export', '--quiet', '--locked', '--no-emit-project', '--no-dev', '--project', str(ROOT)]
    needs = subprocess.run(export, check=True, capture_output=True).stdout
    install = ['uv', 'pip', 'install', '--quiet', '--break-system-packages', '--python', str(exe), '-r', '-']
    subprocess.run(install, input=needs, check=True)
    return exe


def mac(mxu, out, to):
    app = out / 'MaaDNA.app'
    shutil.rmtree(app, ignore_errors=True)
    shutil.copytree(mxu, app, symlinks=True)
    if not (app / 'Contents' / 'Resources' / LICENSES).exists():
        sys.exit(f'{mxu} 里缺少 Contents/Resources/{LICENSES}，用 tools/mxu/licenses.py 生成')
    version = json.loads((ROOT / 'assets' / 'interface.json').read_text('utf-8'))['version']
    info = app / 'Contents' / 'Info.plist'
    about = plistlib.loads(info.read_bytes())
    about |= {
        'CFBundleName': 'MaaDNA',
        'CFBundleDisplayName': 'MaaDNA',
        'CFBundleIdentifier': 'io.github.mr-quin.maadna',
        'CFBundleShortVersionString': version.removeprefix('v'),
        'CFBundleVersion': version.removeprefix('v'),
        'NSAppTransportSecurity': {'NSAllowsLocalNetworking': True},
        'NSLocalNetworkUsageDescription': '用于连接局域网中运行 MaaDNA 的电脑。',
    }
    info.write_bytes(plistlib.dumps(about))
    inside = app / 'Contents' / 'Resources'
    copy(ROOT / 'assets', inside)
    copy(ROOT / 'src', inside / 'src')
    copy(ROOT / 'LICENSE', inside / 'LICENSE')
    copy(ROOT / 'NOTICE.md', inside / 'NOTICE.md')
    copy(ROOT / 'licenses', inside / 'licenses')
    shutil.copytree(sys.base_prefix, inside / 'python', symlinks=True, ignore=SKIP)
    # 苹果芯片的 Mac 不运行没有签名的程序。这里没有开发者证书，只能做本机签名
    subprocess.run(['codesign', '--force', '--deep', '--sign', '-', str(app)], check=True)
    to.mkdir(parents=True, exist_ok=True)
    path = to / f'MaaDNA-macos-arm64-{version}.zip'
    subprocess.run(['ditto', '-c', '-k', '--keepParent', str(app), str(path)], check=True)
    print(f'{path} ({path.stat().st_size >> 20} MB)')


def package(out, to, version):
    """发布用的安装包，和远程安装时核对用的 json。"""
    to.mkdir(parents=True, exist_ok=True)
    path = to / f'MaaDNA-win-x86_64-{version}.zip'
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for file in sorted(out.rglob('*')):
            inside = file.relative_to(out)
            # MXU 更新时会把包里有的文件夹整个换掉，放了 config 会丢掉用户的设置
            if file.is_file() and inside.parts[0] not in ('config', 'debug') and '__pycache__' not in inside.parts:
                z.write(file, inside)
    with path.open('rb') as f:
        sha256 = hashlib.file_digest(f, 'sha256').hexdigest()
    about = {'size': path.stat().st_size, 'sha256': sha256}
    (to / f'{path.stem}.json').write_text(json.dumps(about), 'utf-8')
    print(f'{path} ({about["size"] >> 20} MB)')


def main():
    args = argparse.ArgumentParser()
    args.add_argument('--mxu', type=Path, required=True)
    args.add_argument('--ocr', type=Path, required=sys.platform == 'win32')
    args.add_argument('--out', type=Path, default=Path('install'))
    args.add_argument('--version')
    args.add_argument('--package', type=Path)
    args = args.parse_args()
    out = args.out.resolve()
    if sys.platform == 'darwin':
        return mac(args.mxu, out, args.package or Path('dist'))
    # 下面会先清掉旧的 src、assets 等文件夹，输出到别的项目里会删错东西
    if out.exists() and any(out.iterdir()) and not (out / 'MaaDNA.exe').exists():
        sys.exit(f'{out} 不是空文件夹，也不是以前生成的 MaaDNA，请换一个输出位置')
    # 用过的文件夹里有账号的截图和记录
    if args.package and out.exists() and any(out.iterdir()):
        sys.exit(f'生成安装包时，{out} 必须是空文件夹')
    with zipfile.ZipFile(args.mxu) as z:
        window = [z.read(item) for item in z.namelist() if item.lower().endswith('mxu.exe')]
        licenses = z.read(LICENSES) if LICENSES in z.namelist() else None
    if len(window) != 1:
        sys.exit(f'{args.mxu} 里应该有一个 mxu.exe，找到 {len(window)} 个')
    if args.package and not licenses:
        sys.exit(f'{args.mxu} 里缺少 {LICENSES}，用 tools/mxu/licenses.py 生成')
    if missing := [name for name in ('det.onnx', 'rec.onnx', 'keys.txt') if not (args.ocr / name).is_file()]:
        sys.exit(f'{args.ocr} 里缺少 {"、".join(missing)}')

    for name in ('agent', 'resource', 'tasks', 'src', 'assets', 'licenses'):
        shutil.rmtree(out / name, ignore_errors=True)
    copy(ROOT / 'assets', out)
    copy(ROOT / 'agent', out / 'agent')
    copy(ROOT / 'src', out / 'src')
    copy(ROOT / 'LICENSE', out / 'LICENSE')
    copy(ROOT / 'NOTICE.md', out / 'NOTICE.md')
    copy(ROOT / 'licenses', out / 'licenses')
    copy(args.ocr, out / 'resource' / 'base' / 'model' / 'ocr')
    if args.version:
        file = out / 'interface.json'
        file.write_text(json.dumps({**json.loads(file.read_text('utf-8')), 'version': args.version}, ensure_ascii=False, indent=4), 'utf-8')

    exe = python(out)
    # 里面的命令写死了这台电脑上的路径，换个地方就不能用
    shutil.rmtree(exe.parent / 'Scripts', ignore_errors=True)
    # 界面和 agent 共用一份运行库，agent/main.py 会指过去
    bundled = exe.parent / 'Lib' / 'site-packages' / 'maa' / 'bin'
    if bundled.exists():
        shutil.rmtree(out / 'maafw', ignore_errors=True)
        bundled.rename(out / 'maafw')
    for name in UNUSED_DLLS:
        (out / 'maafw' / f'{name}.dll').unlink(missing_ok=True)
    for name in RUNTIME:
        copy(Path(os.environ['SystemRoot'], 'System32', f'{name}.dll'), out / 'maafw' / f'{name}.dll')
    # 用来控制安卓设备，MaaDNA 用不到
    for unused in exe.parent.glob('Lib/site-packages/[Mm]aa[Aa]gent[Bb]inary*'):
        shutil.rmtree(unused)
    # OpenCV 读写视频用的 FFmpeg，30 MB，MaaDNA 用不到
    for unused in exe.parent.glob('Lib/site-packages/cv2/opencv_videoio_ffmpeg*.dll'):
        unused.unlink()
    (out / 'MaaDNA.exe').write_bytes(window[0])
    if licenses:
        (out / LICENSES).write_bytes(licenses)
    settings = out / 'config' / 'mxu-MaaDNA.json'
    if not settings.exists():
        settings.parent.mkdir(exist_ok=True)
        # 网页界面没有密码，能运行本机的程序，浏览器里的网站也连得到，所以默认不开。运行时游戏在前台，快捷键要全局才能停下任务
        first = {'webServerEnabled': False, 'hotkeys': {'startTasks': 'F10', 'stopTasks': 'F11', 'globalEnabled': True}}
        settings.write_text(json.dumps({'version': '1.0', 'instances': [], 'settings': first}), 'utf-8')
    option = out / 'config' / 'maa_option.json'
    if not option.exists():
        # 界面启动框架时读这个文件。出错时框架存的截图没有遮挡账号，「导出日志」会一起打包，所以不存
        option.write_text(json.dumps({'save_on_error': False}), 'utf-8')
    test = 'import sys, os; os.environ["MAAFW_BINARY_PATH"] = "maafw"; sys.path[:0] = ["agent", "."]; import custom; from maa.library import Library; print(Library.version())'
    subprocess.run([str(exe), '-c', test], cwd=out, check=True)
    print(f'{out} ({sum(f.stat().st_size for f in out.rglob("*")) >> 20} MB)')
    if args.package:
        package(out, args.package, json.loads((out / 'interface.json').read_text('utf-8'))['version'])


if __name__ == '__main__':
    sys.exit(main())
