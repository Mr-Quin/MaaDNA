"""每次录制一个文件夹：trace.jsonl 一行一件事，截图存在旁边，只留最新的几个。"""

import json
import os
import shutil
import time

import cv2

TRACE = 'trace.jsonl'
WIDTH = 1280


class Folder:
    def __init__(self, root, keep, clock=time.localtime):
        os.makedirs(root, exist_ok=True)
        stamp = time.strftime('%Y%m%d-%H%M%S', clock())
        self.folder = os.path.join(root, stamp)
        n = 1
        while os.path.exists(self.folder):
            n += 1
            self.folder = os.path.join(root, f'{stamp}-{n}')
        os.makedirs(self.folder)
        prune(root, keep)

    def event(self, **what):
        """记不下来不影响操作游戏。"""
        try:
            line = json.dumps({'at': round(time.time(), 2), **what}, ensure_ascii=False)
            with open(os.path.join(self.folder, TRACE), 'a', encoding='utf-8') as f:
                f.write(line + '\n')
        except (OSError, TypeError, ValueError):
            pass


def run_ids(root):
    """新的在前。"""
    if not os.path.isdir(root):
        return []
    return sorted((d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))), reverse=True)


def shot_path(root, run, name):
    # 名字是智能体给的，只认列得出来的
    folder = os.path.join(root, run)
    if run not in run_ids(root) or not name.endswith('.jpg') or name not in os.listdir(folder):
        raise ValueError(f'未找到截图「{name}」。')
    return os.path.join(folder, name)


def events_in(folder):
    with open(os.path.join(folder, TRACE), encoding='utf-8') as f:
        for line in f:
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                # 正在写的那一行，或程序中途退出时没写完的
                continue


def jpg(frame, width=WIDTH):
    """压不了时返回 None。"""
    h, w = frame.shape[:2]
    if w > width:
        frame = cv2.resize(frame, (width, round(h * width / w)), interpolation=cv2.INTER_AREA)
    ok, data = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return data.tobytes() if ok else None


def save_jpg(path, frame, width=WIDTH):
    data = jpg(frame, width)
    if data:
        # cv2.imwrite 写不了带中文的路径，自己写字节
        with open(path, 'wb') as f:
            f.write(data)
    return bool(data)


def prune(root, keep):
    runs = sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)))
    for old in runs[:-keep]:
        shutil.rmtree(os.path.join(root, old), ignore_errors=True)
