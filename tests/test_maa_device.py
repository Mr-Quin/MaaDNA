# MaaFramework 上的设备：按键总会松开，不该动时不动；认字和找模板的换算
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import cv2
import numpy as np

from src.device import Device, Screen, anticheat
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

    def inputs(self):
        return {
            'click': lambda: self.device.click(0.5, 0.5),
            'attack': lambda: self.device.attack(),
            'key': lambda: self.device.key('f'),
            'key_down': lambda: self.device.key_down('w'),
            'turn': lambda: self.device.turn(5, 0),
            'scroll': lambda: self.device.scroll(0.5, 0.5, 2),
        }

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
        for name, do in self.inputs().items():
            with self.subTest(name), self.assertRaises(anticheat.AntiCheat):
                do()
        self.assertEqual((self.names(), self.window.mock_calls), ([], []))

    def test_no_input_when_told_not_to_act(self):
        def refuse():
            raise PermissionError

        self.device.before_input = refuse
        for name, do in {**self.inputs(), 'park': self.device.park}.items():
            with self.subTest(name), self.assertRaises(PermissionError):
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

    def test_a_stop_while_the_game_comes_to_the_front_does_not_turn(self):
        def refuse():
            raise PermissionError

        def bring_to_front():
            self.device.before_input = refuse
            return True

        self.window.bring_to_front = bring_to_front
        with self.assertRaises(PermissionError):
            self.device.turn(5, 0)
        self.window.move_mouse.assert_not_called()

    def test_failed_operations_are_reported(self):
        for broken, do in {
            'post_screencap': self.device.frame,
            'post_touch_down': self.inputs()['click'],
            'post_touch_up': self.inputs()['attack'],
            'post_key_down': self.inputs()['key'],
            'post_key_up': self.inputs()['key'],
        }.items():
            self.controller.broken = {broken}
            with self.subTest(broken), self.assertRaises(DeviceError):
                do()

    def test_key_names(self):
        self.assertEqual([code(k) for k in ('w', 'ESC', '4', 'lshift', 'f1', 'f5')], [0x57, 0x1B, 0x34, 0xA0, 0x70, 0x74])
        with self.assertRaises(ValueError):
            code('；')


class SettleTest(unittest.TestCase):
    """画面的亮度按时间变，钟跟着 sleep 走。"""

    def settle(self, bright):
        device, now = Device(), [0.0]
        device.sleep = lambda seconds: now.__setitem__(0, now[0] + seconds)
        device.frame = lambda: np.full((90, 160, 3), bright(now[0]), np.uint8)
        with patch('src.device.base.time', NS(perf_counter=lambda: now[0])):
            return device.settle(device.thumb()), now[0]

    def test_waits_for_a_slow_reaction_and_for_the_animation_to_end(self):
        changed, took = self.settle(lambda t: 0 if t < 0.4 else min(200, 200 * t))
        self.assertTrue(changed)
        self.assertGreaterEqual(took, 1.0)
        self.assertLess(took, 1.2)

    def test_a_screen_that_does_not_react_is_reported_soon(self):
        changed, took = self.settle(lambda t: 80)
        self.assertFalse(changed)
        self.assertAlmostEqual(took, 0.7, delta=0.1)

    def test_a_screen_that_never_stops_moving_does_not_hold_the_run(self):
        changed, took = self.settle(lambda t: int(t * 1000) % 250)
        self.assertTrue(changed)
        self.assertAlmostEqual(took, 3.2, delta=0.1)


class OcrRegionTest(unittest.TestCase):
    def test_a_tall_strip_is_read_in_pieces_and_put_back_in_place(self):
        class Bars(Device):
            sides = []

            def ocr(self, img, threshold=None):
                """每条白线读成一个「55」。"""
                self.sides.append(max(img.shape[:2]))
                rows = np.flatnonzero(img[:, 0, 0] > 128)
                bars = np.split(rows, np.flatnonzero(np.diff(rows) > 1) + 1) if rows.size else []
                return [{'t': '55', 'x': 0.5, 'y': bar.mean() / len(img)} for bar in bars]

        img = np.zeros((1000, 400, 3), np.uint8)
        for y in (200, 480, 700):
            cv2.line(img, (0, y), (400, y), (255, 255, 255), 9)
        device = Bars()
        found = device.ocr_region(Screen(img, []), 0.2, 0.1, 0.4, 0.9)
        self.assertLessEqual(max(device.sides), 960)
        self.assertGreater(len(device.sides), 1)
        # 第二条在两块重叠的地方，只算一次
        self.assertEqual(
            [(i['t'], round(i['x'], 2), round(i['y'], 2)) for i in found], [('55', 0.3, 0.2), ('55', 0.3, 0.48), ('55', 0.3, 0.7)]
        )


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

    def test_the_place_to_click_is_where_the_template_was_found(self):
        templates = Templates()
        small, _, _ = templates.get('lv_text', 1600, 900)
        h, w = small.shape[:2]
        img = np.zeros((900, 1600, 3), np.uint8)
        img[500 : 500 + h, 700 : 700 + w] = small
        self.assertEqual(templates.locate(img, 'lv_text', region=(0.25, 0.25, 0.75, 0.75)), (700, 500, w, h))

    def test_things_on_the_right_stay_by_the_right_edge(self):
        self.assertEqual((anchored(100, 1600, 2000, 1), anchored(1500, 1600, 2000, 1)), (100, 1900))


if __name__ == '__main__':
    unittest.main()
