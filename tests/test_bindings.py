import os
import tempfile
import unittest

from src.run import bindings as K

INI = """[/Script/Engine.InputSettings]
ActionMappings=(ActionName="Avoid",bShift=False,bCtrl=False,bAlt=False,bCmd=False,Key=RightMouseButton)
ActionMappings=(ActionName="Avoid",bShift=False,bCtrl=False,bAlt=False,bCmd=False,Key=RightShift)
ActionMappings=(ActionName="Skill1",bShift=False,bCtrl=False,bAlt=False,bCmd=False,Key=One)
ActionMappings=(ActionName="Skill2",bShift=False,bCtrl=False,bAlt=False,bCmd=False,Key=Gamepad_RightShoulder)
ActionMappings=(ActionName="Skill2",bShift=False,bCtrl=False,bAlt=False,bCmd=False,Key=X)
ActionMappings=(ActionName="Skill3",bShift=False,bCtrl=False,bAlt=False,bCmd=False,Key=LeftAlt)
ActionMappings=(ActionName="Interactive",bShift=False,bCtrl=False,bAlt=False,bCmd=False,Key=G)
"""


class TestBindings(unittest.TestCase):
    def keys(self, ini):
        with tempfile.TemporaryDirectory() as root:
            exe = os.path.join(root, 'EM', 'Binaries', 'Win64', 'EM-Win64-Shipping.exe')
            path = os.path.join(root, 'EM', 'Saved', 'Config', 'WindowsNoEditor', 'Input.ini')
            if ini is not None:
                os.makedirs(os.path.dirname(path))
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(ini)
            return K.keys_from_game(exe)

    def test_changed_keys_are_read(self):
        self.assertEqual(self.keys(INI), {'combat': '1', 'ultimate': 'x', 'geniemon': 'lalt', 'dodge': 'rshift', 'interact': 'g'})

    def test_unchanged_keys_keep_the_default(self):
        default = {'combat': 'e', 'ultimate': 'q', 'geniemon': 'z', 'dodge': 'lshift', 'interact': 'f'}
        # 没改过任何按键的游戏没有这个文件
        self.assertEqual(self.keys(None), default)
        only_dodge = ''.join(line for line in INI.splitlines(True) if 'Skill' not in line and 'Interactive' not in line)
        self.assertEqual(self.keys(only_dodge), {**default, 'dodge': 'rshift'})


if __name__ == '__main__':
    unittest.main()
