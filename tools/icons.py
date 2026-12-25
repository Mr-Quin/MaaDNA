# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "opencv-python-headless"]
# ///
"""下载持有清单用的图标，缩小后放进 assets/icons。已经有的不再下载。

用法：uv run tools/icons.py
图标是游戏的美术素材，版权属于游戏的制作方，所以不提交到仓库。
"""

import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'assets' / 'icons'
RAW = 'https://raw.githubusercontent.com/pa001024/dna-builder/{commit}/apps/web/public/imgs/{folder}/{name}.webp'
SIZE = 96


def fetch(url):
    for wait in (1, 3, None):
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                return r.read()
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)


def save(url, path):
    image = cv2.imdecode(np.frombuffer(fetch(url), np.uint8), cv2.IMREAD_UNCHANGED)
    small = cv2.resize(image, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
    path.write_bytes(cv2.imencode('.webp', small, [cv2.IMWRITE_WEBP_QUALITY, 85])[1])


def main():
    catalog = json.loads((ROOT / 'src' / 'inventory' / 'catalog.json').read_text('utf-8'))
    folders = {'wedges': 'webp', 'weapons': 'webp', 'characters': 'webp', 'materials': 'res'}
    wanted = {row[-1]: folder for part, folder in folders.items() for row in catalog[part]}
    OUT.mkdir(exist_ok=True)
    missing = {name: folder for name, folder in wanted.items() if not (OUT / f'{name}.webp').exists()}
    with ThreadPoolExecutor(8) as pool:
        jobs = {
            name: pool.submit(save, RAW.format(commit=catalog['commit'], folder=folder, name=name), OUT / f'{name}.webp')
            for name, folder in missing.items()
        }
    failed = [f'{name}：{job.exception()}' for name, job in jobs.items() if job.exception()]
    print(f'图标共 {len(wanted)} 个，新下载 {len(jobs) - len(failed)} 个')
    if failed:
        sys.exit('以下图标没有下载成功，请重新运行：\n' + '\n'.join(failed))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    main()
