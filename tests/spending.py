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
from tests.test_inventory_pipeline import Counter  # noqa: E402


class Hands(Counter):
    def screencap(self):
        self.shown = self.shop.screen()
        return self.shown.img

    def click(self, x, y):
        self.shop.click(x / 1280, y / 720)
        return True

    def scroll(self, dx, dy):
        self.shop.scroll(dy < 0)
        return True

    def click_key(self, keycode):
        self.keys.append(keycode)
        self.shop.back()
        return True


# 按钮在假的画面里没有画出来：{节点: 按钮的范围}
SEEN = {
    '__ForgePayTitle': [307, 266, 205, 40],
    '__ForgePayButton': [759, 406, 20, 20],
    '__BatchPayTitle': [307, 184, 205, 38],
    '__BatchPayButton': [758, 490, 20, 20],
    '__RecallPayTitle': [51, 0, 77, 36],
    '__RecallPayButton': [1160, 594, 20, 20],
    '__SourcePayTitle': [1024, 72, 180, 34],
    '__SourcePayButton': [1100, 675, 20, 20],
}
MISSING = {'recognition': {'type': 'OCR', 'param': {'roi': [0, 0, 60, 60], 'expected': ['没有这个字']}}}


class SpendCase(unittest.TestCase):
    def run_task(self, page, entry, start, *cases, attach=None, tamper=None, saved=None, more=None):
        anticheat.tripped.clear()
        desk.bench.__init__()
        unlock.DESK.start(None)
        screen.look.key = None
        game, said, override = Hands(page), [], {}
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
        for name in check.load([])[0]:
            if name.startswith(('Forge', 'Unlock')):
                override.setdefault(name, {}).update(post_delay=0, rate_limit=0, timeout=4000 if not tamper else 1200)
        for node, roi in SEEN.items():
            override[node] = {'recognition': {'type': 'DirectHit', 'param': {'roi': roi}}}
        if tamper:
            override[tamper] = MISSING
        override['InForge'] = override['InLoadout'] = {'recognition': {'type': 'DirectHit'}}
        for node in ('ForgeMakeFinish', 'UnlockFinish'):
            override[node].update(next=[])
        for node, what in (more or {}).items():
            override.setdefault(node, {}).update(what)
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
        ):
            path = os.path.join(data, 'inventory', 'inventory.json')
            if saved:
                os.makedirs(os.path.dirname(path))
                with open(path, 'w', encoding='utf-8') as f:
                    json.dump({'version': 1, **saved}, f)
            custom.register(resource, data)
            self.assertTrue(game.post_connection().wait().succeeded)
            tasker.bind(resource, game)
            job = tasker.post_task(entry, override).wait()
            self.saved = {}
            if os.path.exists(path):
                with open(path, encoding='utf-8') as f:
                    self.saved = json.load(f)
        self.said, self.keys = '\n'.join(said), game.keys
        return job.succeeded
