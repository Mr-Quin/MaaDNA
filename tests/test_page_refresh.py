import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'agent'), ROOT]

from custom import report  # noqa: E402


class RefreshTest(unittest.TestCase):
    def test_an_old_page_is_written_again(self):
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder, report.PAGE)
            report.refresh(folder)
            self.assertFalse(page.exists())
            Path(folder, 'inventory.json').write_text(json.dumps({'version': 1}), 'utf-8')
            page.write_text('旧样式', 'utf-8')
            report.refresh(folder)
            self.assertIn('持有清单', page.read_text('utf-8'))
            page.write_text('同一版本' + report.stamp(), 'utf-8')
            report.refresh(folder)
            self.assertTrue(page.read_text('utf-8').startswith('同一版本'))


if __name__ == '__main__':
    unittest.main()
