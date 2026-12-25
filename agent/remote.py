"""远程客户端通过 SSH 运行这个文件，在这台电脑的桌面上打开 MaaDNA。输出一行 JSON。

python\\python.exe agent\\remote.py look           查看程序是否已打开
python\\python.exe agent\\remote.py open [版本]    没有打开时先打开，第一次会创建用于打开程序的计划任务
python\\python.exe agent\\remote.py close          没有人在用时关闭，用于更新
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.remote.host import Host


def main():
    host = Host(ROOT, os.environ.get('PI_USER_DATA_DIR'))
    does = {'look': host.look, 'open': host.open, 'close': host.close}
    if len(sys.argv) < 2 or sys.argv[1] not in does:
        sys.exit(f'可用的命令：{"、".join(does)}')
    try:
        said = does[sys.argv[1]](*sys.argv[2:])
    except Exception as e:
        said = {'state': 'error', 'why': f'{type(e).__name__}: {e}'}
    print(json.dumps(said))


if __name__ == '__main__':
    main()
