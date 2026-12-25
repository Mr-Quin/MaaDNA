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

    def test_changed_keys_are_read_and_the_rest_keep_the_default(self):
        self.assertEqual(self.keys(INI), {**K.DEFAULT_KEYS, 'combat': '1', 'ultimate': 'x', 'dodge': 'rshift'})

    def test_a_game_with_no_changes_has_no_file(self):
        self.assertEqual(self.keys(None), K.DEFAULT_KEYS)


if __name__ == '__main__':
    unittest.main()
