# 录制的文件夹：重名时另起一个，只留最新的几个，截图缩小了存
import os
import tempfile
import time
import unittest

import cv2
import numpy as np

from src.session.files import Folder, save_jpg

NOON = time.struct_time((2026, 11, 2, 12, 0, 0, 0, 306, -1))


def frame():
    return np.zeros((1440, 2560, 3), np.uint8)


class FolderTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def test_screenshots_are_shrunk(self):
        path = os.path.join(self.root, '截图.jpg')
        self.assertTrue(save_jpg(path, frame()))
        with open(path, 'rb') as f:
            img = cv2.imdecode(np.frombuffer(f.read(), np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(img.shape[:2], (720, 1280))

    def test_two_runs_in_the_same_second_get_separate_folders(self):
        first = Folder(self.root, 5, clock=lambda: NOON)
        second = Folder(self.root, 5, clock=lambda: NOON)
        self.assertNotEqual(first.folder, second.folder)

    def test_only_the_newest_runs_are_kept(self):
        for minute in range(4):
            Folder(self.root, 2, clock=lambda: time.struct_time((2026, 11, 2, 12, minute, 0, 0, 306, -1)))
        self.assertEqual(sorted(os.listdir(self.root)), ['20261102-120200', '20261102-120300'])


if __name__ == '__main__':
    unittest.main()
