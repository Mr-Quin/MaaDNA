# NOTICE.md 写的组件和版本，要和安装包里真正放进去的一样
import json
import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def text(*path):
    return ROOT.joinpath(*path).read_text('utf-8')


def one(pattern, where):
    (found,) = set(re.findall(pattern, where))
    return found


class NoticeTest(unittest.TestCase):
    def test_every_component_is_listed_with_the_version_in_the_package(self):
        build = text('.github', 'workflows', 'build.yml')
        # maaagentbinary 由 install.py 删去
        left_out = {'maadna', 'maaagentbinary'}
        want = {p['name']: p['version'] for p in tomllib.loads(text('uv.lock'))['package'] if p['name'] not in left_out}
        want |= {name: one(rf'repository: MaaXYZ/{name}\n\s+ref: (\S+)', build) for name in ('MXU', 'MaaCommonAssets')}
        want |= {
            'Python': one(r'--managed-python --no-project --python (\S+)', build),
            'DNA Builder': json.loads(text('src', 'inventory', 'catalog.json'))['commit'],
            'ok-duet-night-abyss': one(r'BnanZ0/ok-duet-night-abyss\) (v[\d.]+\d)', text('README.md')),
        }
        self.assertEqual(dict(re.findall(r'^\| \[(.+?)\]\(.+?\) \| (\S+) \|', text('NOTICE.md'), re.M)), want)


if __name__ == '__main__':
    unittest.main()
