# 红点和「!」的识别
import unittest

import cv2
import numpy as np

from src.device import Screen
from src.nav import text_zh as T
from src.run import marks as M

W, H = 1600, 900


def screen(texts=(), dots=(), badges=(), blobs=()):
    """dots 是红点中心，badges 是中间有白色「!」的，blobs 是比红点大得多的红色块。"""
    img = np.zeros((H, W, 3), np.uint8)
    for x, y in (*dots, *badges):
        cv2.circle(img, (int(x * W), int(y * H)), 8, (40, 40, 230), -1)
    for x, y in badges:
        cv2.line(img, (int(x * W), int(y * H) - 4), (int(x * W), int(y * H) + 4), (255, 255, 255), 1)
    for x, y in blobs:
        cv2.rectangle(img, (int(x * W), int(y * H)), (int(x * W) + 80, int(y * H) + 40), (40, 40, 230), -1)
    return Screen(img, [{'t': t, 'x': x, 'y': y} for t, x, y in texts])


class MarksTest(unittest.TestCase):
    def test_finds_dots_and_ignores_larger_red_areas(self):
        scr = screen(dots=[(0.3, 0.2), (0.6, 0.7)], blobs=[(0.1, 0.5)])
        dots = M.red_dots(scr)
        self.assertEqual(len(dots), 2)
        self.assertAlmostEqual(dots[0][0], 0.3, places=2)
        self.assertEqual(M.red_dots(scr, (0.5, 0.5, 1, 1)), dots[1:])

    def test_only_red_dots_with_a_mark_are_badges(self):
        self.assertEqual(len(M.badges(screen(badges=[(0.5, 0.5)], dots=[(0.3, 0.3)]), (0, 0, 1, 1))), 1)

    def test_the_nearest_text_must_be_close(self):
        scr = screen([('购买', 0.5, 0.5), ('领取', 0.52, 0.5)])
        self.assertEqual(M.nearest_text(scr, 0.53, 0.5), '领取')
        self.assertEqual(M.nearest_text(scr, 0.8, 0.5), '')

    def test_the_reward_popup_is_found_when_ocr_drops_a_character(self):
        self.assertTrue(screen([('点击空区域关闭', 0.5, 0.82)]).find(T.CLOSE_ON_BLANK))


if __name__ == '__main__':
    unittest.main()
