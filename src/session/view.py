"""给智能体看的画面：认出是哪个界面，列出文字，盖住账号信息。"""

import re

import numpy as np

from src.nav import screens as S

UID = (0.38, 0.955, 0.64, 1.0)
CHAT = (0.0, 0.94, 0.38, 1.0)
# 大世界里别人的聊天显示在左上角的聊天图标下面，最多三条
WORLD_CHAT = (0.142, 0.06, 0.335, 0.23)
PROFILE = ((0.055, 0.005, 0.335, 0.13), (0.17, 0.13, 0.335, 0.21))


# 账号是一长串数字，出现在哪里都盖住
NUMBER = re.compile(r'\d{8,}')
AROUND = (0.1, 0.02)


def private(screen, items):
    return (*around(screen, items), *usual(screen))


def around(screen, items):
    found = [i for i in items if NUMBER.search(i['t'].replace(' ', ''))]
    dx, dy = AROUND
    boxes = [(max(i['x'] - dx, 0), max(i['y'] - dy, 0), min(i['x'] + dx, 1), min(i['y'] + dy, 1)) for i in found]
    # 弹窗盖在主菜单上时认出来的是弹窗，左上角的名片还看得见
    x0, y0, x1, y1 = PROFILE[0]
    card = screen == 'letters_refreshed' or any(x0 <= i['x'] <= x1 and y0 <= i['y'] <= PROFILE[1][3] for i in found)
    return [*boxes, *(PROFILE if card else ())]


def usual(screen):
    if screen in S.IN_RUN:
        return (UID,)
    return {'main_menu': (UID, *PROFILE), 'world': (UID, WORLD_CHAT)}.get(screen, (UID, CHAT))


def unread(img):
    """没有识别过文字的画面要盖住的地方。大世界和关卡从左上角的图标就认得出来。"""
    icons = (('world', 'world_menu', S.WORLD_MENU_BOX), ('dungeon', 'run_exit', S.RUN_EXIT_BOX))
    return usual(next((screen for screen, *icon in icons if S.icon_score(img, *icon) >= S.ICON_MIN), 'unknown'))


def cover(img, boxes):
    img = np.array(img[..., :3])
    H, W = img.shape[:2]
    for x0, y0, x1, y1 in boxes:
        img[int(y0 * H) : int(np.ceil(y1 * H)), int(x0 * W) : int(np.ceil(x1 * W))] = 0
    return img


def plain(value):
    """classify 给的信息里只留能写成 JSON 的简单值。"""
    return {k: v for k, v in value.items() if isinstance(v, (str, int, float, bool)) or v is None}


class View:
    def __init__(self, scr, atlas):
        self.scr = scr
        self.screen, info = S.classify(scr, atlas)
        self.info = plain(info)
        boxes = private(self.screen, scr.items)
        self.items = [i for i in scr.items if not any(x0 <= i['x'] <= x1 and y0 <= i['y'] <= y1 for x0, y0, x1, y1 in boxes)]
        self.img = cover(scr.img, boxes)

    def said(self):
        texts = [{'t': i['t'], 'x': round(float(i['x']), 3), 'y': round(float(i['y']), 3)} for i in self.items]
        return {'screen': self.screen, 'info': self.info, 'texts': sorted(texts, key=lambda i: (i['y'], i['x']))}
