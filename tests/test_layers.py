# src 里只有 src/device/maa.py 能碰 MaaFramework，也不依赖上层的 MaaDNA
import ast
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / 'src'
FORBIDDEN = {'maa', 'agent', 'custom'}
ADAPTER = SRC / 'device' / 'maa.py'


def imported(path):
    for node in ast.walk(ast.parse(path.read_text('utf-8'), str(path))):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.module


def reaching(top):
    return {(path.relative_to(SRC).as_posix(), name) for path in top.rglob('*.py') if path != ADAPTER for name in imported(path)}


class LayerTest(unittest.TestCase):
    def test_only_the_device_touches_the_framework(self):
        self.assertEqual({(path, name) for path, name in reaching(SRC) if name.split('.')[0] in FORBIDDEN}, set())

    def test_the_lower_layers_do_not_reach_up(self):
        upper = ('src.session', 'src.play')
        for layer in ('device', 'nav', 'walk', 'run'):
            self.assertEqual({(path, name) for path, name in reaching(SRC / layer) if name.startswith(upper)}, set())


if __name__ == '__main__':
    unittest.main()
