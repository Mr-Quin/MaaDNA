# 用真正的 MaaFramework 跑「活动」的领奖流水线，活动列表是假的
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import cv2
import numpy as np
from maa.resource import Resource
from maa.tasker import Tasker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402
import custom  # noqa: E402
from custom import claim, screen  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.device.base import Screen  # noqa: E402
from src.run.marks import nearest_text  # noqa: E402
from tests.test_inventory_pipeline import Counter  # noqa: E402

TOP, BOTTOM, ROW, TALLER, NOTCH, BACK = 70, 590, 55.6, 16, 21, 48
NEVER = {'recognition': {'type': 'Custom', 'param': {'custom_recognition': 'Never'}}}


class Events:
    """左边的活动列表。打开的那一个更高，打开时列表还会往回滚一点。"""

    def __init__(self, count, waiting):
        self.names = [f'活动{chr(0x4E10 + n * 7)}{chr(0x5E10 + n)}' for n in range(count)]
        self.waiting, self.opened, self.missed = waiting, [], 0
        self.at, self.now = 0, 0

    def rows(self):
        y = TOP - self.at
        for n in range(len(self.names)):
            high = ROW + (TALLER if n == self.now else 0)
            yield n, y, high
            y += high

    def screen(self):
        img, items = np.zeros((720, 1280, 3), np.uint8), []
        for n, y, high in self.rows():
            if n in self.waiting and TOP <= y + 6 <= BOTTOM:
                spot = (208 if n == self.now else 166, int(y + 6))
                cv2.circle(img, spot, 6, (30, 30, 230), -1)
                cv2.rectangle(img, (spot[0], spot[1] - 3), (spot[0], spot[1] + 3), (255, 255, 255), -1)
            if TOP <= y + high - 14 <= BOTTOM:
                items.append({'t': self.names[n], 'x': 100 / 1280, 'y': (y + high - 14) / 720})
        if self.at:
            # 上面还有带「!」的活动时，箭头也是红底的「!」
            cv2.circle(img, (100, 78), 6, (30, 30, 230), -1)
            cv2.rectangle(img, (100, 75), (100, 81), (255, 255, 255), -1)
        items.append({'t': '限时', 'x': 95 / 1280, 'y': 629 / 720})
        return Screen(img, items)

    def click(self, x, y):
        hit = [n for n, top, high in self.rows() if top <= y < top + high and TOP <= y <= BOTTOM and 32 <= x <= 210]
        if hit:
            self.now, self.at = hit[0], max(0, self.at - BACK)
            self.opened.append(hit[0])
        else:
            self.missed += 1

    def scroll(self, dy):
        most = max(0, ROW * len(self.names) + TALLER - (BOTTOM - TOP))
        self.at = min(most, max(0, self.at - dy / 120 * NOTCH))


class Hands(Counter):
    def screencap(self):
        self.shown = self.shop.screen()
        return self.shown.img

    def click(self, x, y):
        self.shop.click(x, y)
        return True

    def scroll(self, dx, dy):
        self.shop.scroll(dy)
        return True


class ClaimEventsTest(unittest.TestCase):
    def claim(self, page):
        anticheat.tripped.clear()
        screen.look.key = claim.current[0] = None
        game, nodes = Hands(page), check.load([])[0]
        fast = {'pre_delay': 0, 'post_delay': 0, 'rate_limit': 0, 'post_wait_freezes': 0}
        words = {'OCR', 'And'}
        kind = lambda node: (node.get('recognition') or {}).get('type')
        more = {
            n: fast | (NEVER if kind(v) in words or n == 'ClaimEventSubPage' else {})
            for n, v in nodes.items()
            if n.startswith(('Claim', 'Popup'))
        }
        for name in ('ClaimEventsPage', 'ClaimEventScroll'):
            more[name] = fast | {'recognition': {'type': 'DirectHit'}}
        more['ClaimBackToMenu'] = fast | {'next': []}
        resource, tasker = Resource(), Tasker()
        resource.post_bundle(str(check.BASE)).wait()

        def beside(context, image, *spots):
            return [nearest_text(game.shown, x, y) for x, y in zip(spots[::2], spots[1::2])]

        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', lambda context: NS(read=lambda img, *_: list(game.shown.items))),
            patch.object(claim.RedDot, 'words', staticmethod(beside)),
        ):
            custom.register(resource, data)
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            return tasker.post_task('ClaimEventsPage', more).wait().succeeded

    def test_every_marked_event_is_opened_once(self):
        """打开一个以后，下面那个可能就看不见了；再往下滚还有更多。"""
        for count, waiting in ((15, [1, 2, 9, 10]), (15, [14]), (24, [0, 8, 9, 13, 23]), (5, [4]), (9, [])):
            with self.subTest(count=count, waiting=waiting):
                page = Events(count, waiting)
                self.assertTrue(self.claim(page))
                self.assertEqual((page.opened, page.missed), (waiting, 0))


if __name__ == '__main__':
    unittest.main()
