# MaaFramework 上的设备：按键总会松开，不该动时不动；认字和找模板的换算
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np

from src.device import anticheat
from src.device.maa import DeviceError, MaaDevice, code
from src.device.recognise import Templates, anchored


class Controller:
    """记下叫过什么；名字在 broken 里的操作算失败。"""

    def __init__(self, img):
        self.img, self.sent, self.broken = img, [], set()

    def __getattr__(self, name):
        def post(*args):
            if name != 'post_screencap':
                self.sent.append((name.removeprefix('post_'), *args))
            job = NS(succeeded=name not in self.broken, get=lambda: self.img)
            job.wait = lambda: job
            return job

        return post


class MaaDeviceTest(unittest.TestCase):
    def setUp(self):
        self.controller = Controller(np.zeros((901, 1601, 3), np.uint8))
        self.items, self.now = [], 0.0
        self.reader = NS(read=lambda *_: self.items)
        self.window = Mock()
        self.device = MaaDevice(self.controller, self.window, self.reader, NS(), sleep=lambda s: None, clock=lambda: self.now)

    def names(self):
        return [s[0] for s in self.controller.sent]

    def test_click_goes_to_the_spot(self):
        self.device.click(0.5, 0.25)
        self.assertEqual(self.controller.sent, [('touch_down', 800, 225), ('touch_up',)])

    def test_everything_held_is_released_when_the_task_is_stopped(self):
        def stop(seconds):
            if seconds > 0:
                raise KeyboardInterrupt

        self.device.wait = stop
        for do in (lambda: self.device.key('w', 1), lambda: self.device.attack(1), lambda: self.device.click(0, 0)):
            with self.assertRaises(KeyboardInterrupt):
                do()
        self.assertEqual(self.names(), ['key_down', 'key_up', 'touch_down', 'touch_up', 'touch_down', 'touch_up'])

    def test_park_moves_the_real_cursor_off_the_buttons(self):
        self.device.park()
        self.window.rest_mouse.assert_called_once_with(0.97, 0.5)

    def test_anti_cheat_message_stops_input(self):
        self.addCleanup(anticheat.tripped.clear)
        self.items = [{'t': '反作弊组件异常', 'x': 0.5, 'y': 0.5}]
        for do in (lambda: self.device.click(0.5, 0.5), lambda: self.device.key('f'), lambda: self.device.turn(1, 0)):
            with self.assertRaises(anticheat.AntiCheat):
                do()
        self.assertEqual(self.controller.sent, [])

    def test_no_input_when_told_not_to_act(self):
        def refuse():
            raise PermissionError

        self.device.before_input = refuse
        for do in (lambda: self.device.scroll(0.5, 0.5, 2), lambda: self.device.key_down('w'), lambda: self.device.turn(5, 0)):
            with self.assertRaises(PermissionError):
                do()
        self.assertEqual((self.names(), self.window.mock_calls), ([], []))
        self.device.key_up('w')
        self.assertEqual(self.names(), ['key_up'])

    def test_scroll_goes_where_it_was_aimed(self):
        self.device.wheel = Mock()
        self.device.scroll(0.5, 0.25, -2)
        self.device.wheel.assert_called_once_with(800, 225, -240)
        self.assertEqual(self.controller.sent, [])

    def test_the_camera_only_turns_when_the_game_is_in_front(self):
        self.device.turn(100.4, -5)
        self.window.move_mouse.assert_called_once_with(100, -5)
        self.window.bring_to_front.return_value = False
        with self.assertRaises(DeviceError):
            self.device.turn(1, 0)
        self.window.move_mouse.assert_called_once()

    def test_failed_operations_are_reported(self):
        self.controller.broken = {'post_screencap'}
        with self.assertRaises(DeviceError):
            self.device.frame()

    def test_key_names(self):
        self.assertEqual([code(k) for k in ('w', 'ESC', '4', 'lshift', 'f1', 'f5')], [0x57, 0x1B, 0x34, 0xA0, 0x70, 0x74])
        with self.assertRaises(ValueError):
            code('；')


class TemplatesTest(unittest.TestCase):
    def test_a_template_is_found_where_it_belongs_at_any_size(self):
        templates = Templates()
        for width, height in ((1600, 900), (3200, 1800)):
            small, x, y = templates.get('lv_text', width, height)
            img = np.zeros((height, width, 3), np.uint8)
            self.assertFalse(templates.find(img, 'lv_text'))
            img[y : y + small.shape[0], x : x + small.shape[1]] = small
            self.assertTrue(templates.find(img, 'lv_text'))
            self.assertFalse(templates.find(img, 'lv_text', region=(0.9, 0.9, 0.901, 0.901)))

    def test_things_on_the_right_stay_by_the_right_edge(self):
        self.assertEqual((anchored(100, 1600, 2000, 1), anchored(1500, 1600, 2000, 1)), (100, 1900))


if __name__ == '__main__':
    unittest.main()
