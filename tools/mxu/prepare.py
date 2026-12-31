"""把下载好的 MXU 源码改成 MaaDNA 用的：应用补丁，放进我们自己的文件和图标。

用法：python tools/mxu/prepare.py <MXU 源码文件夹>
"""

import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ICONS = HERE.parent.parent / 'icons'
# MXU 的皮肤角色图有的禁止商用且须署名，有的权利不明，不能放进安装包
SKINS = (
    'src/assets/skins',
    'src/components/skins',
    'src/components/SettingsPage.tsx',
    'src/components/settings/AppearanceSection.tsx',
)


def main():
    mxu = Path(sys.argv[1]).resolve()
    # 有些补丁改了相同的文件，要按文件名的顺序
    subprocess.run(['git', 'apply', *sorted(map(str, HERE.glob('*.patch')))], cwd=mxu, check=True)
    for path in SKINS:
        target = mxu / path
        shutil.rmtree(target) if target.is_dir() else target.unlink()
    shutil.copytree(HERE / 'new', mxu, dirs_exist_ok=True)
    shutil.copytree(HERE / 'ui', mxu / 'src' / 'maadna')
    for icon in ('icon.png', 'icon.ico'):
        shutil.copy2(ICONS / icon, mxu / 'src-tauri' / 'icons')


if __name__ == '__main__':
    main()
