"""tests/images 里的界面图和在完整画面上读到的文字。

图是 1280x720，只留下要认的按钮和图标，位置不变，其余涂成灰色。画面上没有的东西在这里测不出来。
words.json 是文字识别读完整画面的结果，去掉了角色名称和账号的各种数量，幕数是编的。
"""

import json
import os

import cv2

from src.device.base import Device
from src.device.recognise import Templates

IMAGES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'images')
TEMPLATES = Templates()


def shot(name):
    return cv2.imread(os.path.join(IMAGES, f'{name}.png'))


def words(name):
    with open(os.path.join(IMAGES, 'words.json'), encoding='utf-8') as f:
        return [{'t': t, 'x': x, 'y': y} for t, x, y in json.load(f)[name]]


class Still(Device):
    def __init__(self, name):
        self.name, self.img = name, shot(name)

    def frame(self):
        return self.img

    def find(self, img, label, region=None, threshold=None):
        return TEMPLATES.find(img, label, region, threshold)

    def ocr(self, crop):
        # crop 是 self.img 的一块，从内存位置算出它在画面中的范围
        start = (crop.ctypes.data - self.img.ctypes.data) // 3
        top, left = divmod(start, self.img.shape[1])
        bottom, right = top + crop.shape[0], left + crop.shape[1]
        H, W = self.img.shape[:2]
        return [i for i in words(self.name) if left <= i['x'] * W < right and top <= i['y'] * H < bottom]

    def sleep(self, seconds):
        pass
