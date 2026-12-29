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
        self.img = shot(name)

    def frame(self):
        return self.img

    def find(self, img, label, region=None, threshold=None):
        return TEMPLATES.find(img, label, region, threshold)

    def sleep(self, seconds):
        pass
