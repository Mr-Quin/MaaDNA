# 更新程序后重新生成持有清单页面
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'agent'), ROOT]

from custom import report  # noqa: E402


class RefreshTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.page, self.store = Path(folder.name, 'inventory.html'), Path(folder.name, 'inventory.json')

    def test_an_old_page_is_written_again_only_once(self):
        report.refresh(self.folder)
        self.assertFalse(self.page.exists())
        self.store.write_text(json.dumps({'version': 1}), 'utf-8')
        self.page.write_text('旧样式', 'utf-8')
        report.refresh(self.folder)
        self.assertIn('持有清单', self.page.read_text('utf-8'))
        with patch.object(report, 'publish') as publish:
            report.refresh(self.folder)
        publish.assert_not_called()

    def test_a_page_that_cannot_be_written_keeps_the_old_one(self):
        self.store.write_text(json.dumps({'version': 1, 'wedges': '坏了'}), 'utf-8')
        self.page.write_text('旧样式', 'utf-8')
        report.refresh(self.folder)
        self.assertEqual(self.page.read_text('utf-8'), '旧样式')


if __name__ == '__main__':
    unittest.main()
