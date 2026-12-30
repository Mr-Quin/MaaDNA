# 用真正的 MaaFramework 跑会花东西的流水线，画面是假的
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from maa.resource import Resource
from maa.tasker import Tasker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'agent'), os.path.join(ROOT, 'tools')]

import check  # noqa: E402
import custom  # noqa: E402
from custom import collect, screen, unlock  # noqa: E402
from custom import forge as desk  # noqa: E402

from src.device import anticheat  # noqa: E402
from src.inventory import forge as F  # noqa: E402
from tests.telling import Focus  # noqa: E402
from tests.test_inventory_pipeline import OTHER, QUICK, Counter, Words, finished, on_the_way, reading, walking  # noqa: E402


class Hands(Counter):
    def screencap(self):
        self.shown = self.taken(self.shop.screen())
        return self.shown.img

    def click(self, x, y):
        if self.alarm and self.alarm():
            self.after.append((x, y))
        self.shop.click(x / 1280, y / 720)
        return True

    def scroll(self, dx, dy):
        self.shop.scroll(dy < 0)
        return True

    def click_key(self, keycode):
        self.keys.append(keycode)
        self.shop.back()
        return True


# 点之前要看到的标题和按钮
SEEN = tuple(f'__{pay}{part}' for pay in ('ForgePay', 'BatchPay', 'RecallPay', 'SourcePay') for part in ('Title', 'Button'))


class SpendCase(unittest.TestCase):
    def run_task(self, page, entry, start, *cases, attach=None, tamper=None, saved=None, alarm=None, patience=60000, **walk):
        """walk 是从哪里开始，见 Walking。不写时已经在要去的界面，结束后也不离开。"""
        anticheat.tripped.clear()
        desk.bench.__init__()
        unlock.DESK.start(None)
        screen.look.key = None
        nodes = check.load([])[0]
        game, said, override = walking(Hands, page, **walk) if walk else Hands(page), [], on_the_way(nodes) if walk else {}
        game.alarm = alarm
        with open(check.ASSETS / 'tasks' / 'Inventory.json', encoding='utf-8') as f:
            options = json.load(f)['option']

        def add(changes):
            for node, what in changes.items():
                mine = override.setdefault(node, {})
                mine['attach'] = {**mine.get('attach', {}), **what.get('attach', {})}
                mine.update({k: v for k, v in what.items() if k != 'attach'})

        for option, case in cases:
            add(next(c for c in options[option]['cases'] if c['name'] == case).get('pipeline_override', {}))
        add({start: {'attach': attach or {}}})
        for name in nodes:
            if name.startswith(('Forge', 'Unlock')):
                override.setdefault(name, {}).update(QUICK, timeout=5000 if tamper else patience, post_wait_freezes=0)
        for node in (*SEEN, 'ForgeMakeClaim'):
            override.setdefault(node, {}).update(reading(nodes[node]))
        if tamper:
            override[tamper] = reading(nodes[tamper], OTHER[tamper])
        if not walk:
            override['InForge'] = override['InLoadout'] = {'recognition': {'type': 'DirectHit'}}
            for node in ('ForgeMakeFinish', 'UnlockFinish'):
                override[node].update(next=[])
        resource, tasker = Resource(), Tasker()
        resource.post_bundle(str(check.BASE)).wait()
        tell = lambda context, text, **_: said.append(text)
        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(screen, 'Reader', lambda context: NS(read=lambda img, *_: list(game.shown.items))),
            patch.object(desk, 'enlarged', lambda context, image, region: F.text(game.shown, region)),
            patch.object(collect, 'enlarged', lambda context, image, *regions: ''.join(F.text(game.shown, r) for r in regions)),
            patch.object(desk, 'say', tell),
            patch.object(unlock, 'say', tell),
            patch.object(screen, 'say', tell),
            patch.object(collect, 'FrameClock', lambda: screen.FrameClock(game.time)),
        ):
            path = os.path.join(data, 'inventory', 'inventory.json')
            if saved:
                os.makedirs(os.path.dirname(path))
                with open(path, 'w', encoding='utf-8') as f:
                    json.dump({'version': 1, **saved}, f)
            custom.register(resource, data)
            resource.register_custom_recognition('Words', Words(game))
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            tasker.add_context_sink(Focus(said))
            done = finished(tasker, entry, override)
            self.saved = {}
            if os.path.exists(path):
                with open(path, encoding='utf-8') as f:
                    self.saved = json.load(f)
            self.locked = os.path.exists(os.path.join(data, 'config', 'anticheat_stop'))
        self.said, self.game, self.keys, self.after = '\n'.join(said), game, game.keys, game.after
        return done
