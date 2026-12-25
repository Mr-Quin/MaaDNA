"""把一张截图当成游戏画面，用 agent 实际用的文字识别和模板。"""

import functools
import sys
from pathlib import Path

import cv2
import numpy as np

from src.device.base import Device
from src.device.recognise import Templates

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / 'assets' / 'resource' / 'base' / 'model' / 'ocr'
TEMPLATES = Templates()
# MaaFramework 给的画面短边都是 720
HEIGHT = 720

if str(ROOT / 'agent') not in sys.path:
    sys.path.insert(0, str(ROOT / 'agent'))


@functools.cache
def reader():
    from maa.controller import CustomController
    from maa.resource import Resource
    from maa.tasker import Tasker

    from device import Reader

    class Nothing(CustomController):
        def connect(self):
            return True

        def request_uuid(self):
            return 'still'

        def screencap(self):
            return np.zeros((HEIGHT, 1280, 3), np.uint8)

    class Context:
        def __init__(self):
            self.resource, self.controller, self.tasker = Resource(), Nothing(), Tasker()
            self.resource.use_cpu()
            self.controller.post_connection().wait()
            if not self.resource.post_ocr_model(MODEL).wait().succeeded or not self.tasker.bind(self.resource, self.controller):
                raise RuntimeError(f'无法加载 {MODEL} 里的文字识别模型')

        def run_recognition_direct(self, kind, param, img):
            detail = self.tasker.post_recognition(kind, param, np.ascontiguousarray(img)).wait().get()
            return detail.nodes[0].recognition if detail and detail.nodes else None

    return Reader(Context())


class Still(Device):
    def __init__(self, path):
        img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
        self.img = cv2.resize(img, (round(img.shape[1] * HEIGHT / img.shape[0]), HEIGHT), interpolation=cv2.INTER_AREA)

    def frame(self):
        return self.img

    def ocr(self, img, threshold=None):
        return reader().read(img, HEIGHT, threshold)

    def line(self, img, threshold=0.6):
        return reader().line(img, threshold)

    def find(self, img, label, region=None, threshold=None):
        return TEMPLATES.find(img, label, region, threshold)

    def sleep(self, seconds):
        pass
