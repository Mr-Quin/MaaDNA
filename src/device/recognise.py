"""在一张 BGR 画面上找模板。"""

import json
import math
import os

import cv2

from src.device import picture

ASSETS = os.path.join(os.path.dirname(__file__), 'templates', 'coco.json')
THRESHOLD = 0.8
# 不给区域时，模板可以偏离截取位置这么多，占画面宽高的比例
DRIFT = 0.004


class Templates:
    """assets 里标注好的小图。"""

    def __init__(self, path=ASSETS):
        self.folder = os.path.dirname(path)
        with open(path, encoding='utf-8') as f:
            said = json.load(f)
        images = {i['id']: i['file_name'] for i in said['images']}
        names = {c['id']: c['name'] for c in said['categories']}
        self.marks = {names[a['category_id']]: (images[a['image_id']], a['bbox']) for a in said['annotations']}
        self.size, self.ready = None, {}

    def get(self, label, width, height):
        """这个窗口大小下的模板和它该在的位置：(图, x, y)。"""
        if self.size != (width, height):
            self.size, self.ready = (width, height), {}
        if label not in self.ready:
            if label not in self.marks:
                raise ValueError(f'没有模板「{label}」')
            name, box = self.marks[label]
            whole = picture.read(os.path.join(self.folder, name))
            x, y, w, h = (round(v) for v in box)
            H, W = whole.shape[:2]
            scale = min(width / W, height / H)
            small = cv2.resize(whole[y : y + h, x : x + w], (max(1, round(w * scale)), max(1, round(h * scale))))
            self.ready[label] = small, anchored(x, W, width, scale), anchored(y, H, height, scale)
        return self.ready[label]

    def find(self, img, label, region=None, threshold=None):
        return self.locate(img, label, region, threshold) is not None

    def locate(self, img, label, region=None, threshold=None):
        """找到时返回它在 img 上的 (x, y, 宽, 高)，单位是像素。"""
        H, W = img.shape[:2]
        small, x, y = self.get(label, W, H)
        h, w = small.shape[:2]
        if region is None:
            x0, y0, x1, y1 = x - W * DRIFT, y - H * DRIFT, x + w + W * DRIFT, y + h + H * DRIFT
        else:
            x0, y0, x1, y1 = region[0] * W, region[1] * H, region[2] * W, region[3] * H
        left, top = max(0, round(x0)), max(0, round(y0))
        area = img[top : round(y1), left : round(x1), :3]
        if area.shape[0] < h or area.shape[1] < w:
            return None
        _, score, _, (dx, dy) = cv2.minMaxLoc(cv2.matchTemplate(area, small, cv2.TM_CCOEFF_NORMED))
        return (left + dx, top + dy, w, h) if score >= (threshold or THRESHOLD) else None

    def places(self, img, label, region, threshold=THRESHOLD, zoom=1):
        """region 里每一处和模板对得上的 (相似度, (x0, y0, x1, y1))，最像的在前。小图标放大 zoom 倍再比，不受像素对不齐影响。"""
        H, W = img.shape[:2]
        small = cv2.resize(self.get(label, W, H)[0], None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
        h, w = small.shape[:2]
        left, top = max(0, int(region[0] * W)), max(0, int(region[1] * H))
        area = img[top : math.ceil(region[3] * H), left : math.ceil(region[2] * W), :3]
        area = cv2.resize(area, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
        if area.shape[0] < h or area.shape[1] < w:
            return []
        scores, found = cv2.matchTemplate(area, small, cv2.TM_CCOEFF_NORMED), []
        while True:
            _, best, _, (x, y) = cv2.minMaxLoc(scores)
            if best < threshold:
                return found
            x0, y0 = left + x / zoom, top + y / zoom
            found.append((best, (x0 / W, y0 / H, (x0 + w / zoom) / W, (y0 + h / zoom) / H)))
            scores[max(0, y - h // 2) : y + h // 2 + 1, max(0, x - w // 2) : x + w // 2 + 1] = -1


def anchored(value, before, now, scale):
    """画面比例变了时，靠右靠下的界面元素跟着右边和下边走。"""
    return now - round((before - value) * scale) if value > before / 2 else round(value * scale)
