# 录制的文件夹：重名时另起一个，只留最新的几个，截图缩小了存。智能体只能看到录制里的东西
import base64
import json
import os
import tempfile
import time
import unittest
from types import SimpleNamespace as NS

import cv2
import numpy as np

from src.session.files import Folder, save_jpg
from src.session.recording import DONE, Recording
from src.session.tools import Tools

NOON = time.struct_time((2026, 11, 2, 12, 0, 0, 0, 306, -1))


def frame():
    return np.zeros((1440, 2560, 3), np.uint8)


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = os.path.join(folder.name, 'recordings')
        os.mkdir(self.root)


class FolderTest(Case):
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


class RecordingTest(Case):
    def setUp(self):
        super().setUp()
        self.live = ''
        self.tools = Tools(NS(recordings=self.root, live=lambda: self.live))

    def ask(self, name, **given):
        answer = self.tools.call(name, given)
        text = answer['content'][0]['text']
        return text if answer.get('isError') else json.loads(text)

    def record(self, goal, steps=1):
        made = Recording('甲', goal, self.root)
        seen = NS(img=frame(), said=lambda: {'screen': 'world', 'info': {}, 'texts': [{'t': '外观', 'x': 0.1, 'y': 0.3}]})
        for _ in range(steps):
            entry = made.begin({'do': 'look'}, '看看')
            entry.before(seen)
            entry.after(seen, True)
        return made

    def test_the_newest_comes_first_with_how_it_ended(self):
        done, cut = self.record('第一次'), self.record('第二次', 2)
        done.end(DONE, '看完了')
        with open(os.path.join(cut.folder, 'trace.jsonl'), 'a', encoding='utf-8') as f:
            f.write('{"at": 1, "action"')
        self.live = self.record('第三次').id
        found = self.ask('list_recordings')
        self.assertEqual(
            [(one['goal'], one['state'], one['why'], one['count']) for one in found],
            [('第三次', '进行中', '', 1), ('第二次', '中断', '', 2), ('第一次', '已完成', '看完了', 1)],
        )
        self.assertEqual([one['end'] is None for one in found], [True, False, False])

    def test_texts_and_pictures_come_only_when_asked_for(self):
        run = self.record('看看').id
        step, whole = self.ask('get_recording', id=run)['steps'][0], self.ask('get_recording', id=run, texts=True)['steps'][0]
        self.assertEqual(step['before'], {'screen': 'world', 'shot': '0001-before.jpg'})
        self.assertEqual(whole['before']['texts'][0]['t'], '外观')
        picture = self.tools.call('get_recording', {'id': run, 'shot': '0001-after.jpg'})['content'][1]
        with open(os.path.join(self.root, run, '0001-after.jpg'), 'rb') as f:
            self.assertEqual(base64.b64decode(picture['data']), f.read())

    def test_nothing_outside_the_recordings_can_be_read(self):
        run = self.record('看看').id
        for place in (os.path.dirname(self.root), self.root):
            save_jpg(os.path.join(place, 'secret.jpg'), frame())
        for name, shot in (
            (run, '../secret.jpg'),
            ('..', 'secret.jpg'),
            ('.', 'secret.jpg'),
            (run, 'trace.jsonl'),
            (run, '0009-after.jpg'),
        ):
            self.assertIn('未找到截图', self.ask('get_recording', id=name, shot=shot), (name, shot))
        self.assertIn('未找到录制', self.ask('get_recording', id='..'))


if __name__ == '__main__':
    unittest.main()
