"""从游戏自己的设置里读按键。"""

import os
import re

DIGITS = dict(zip(("Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"), "0123456789"))
NAMES = {
    "LeftShift": "lshift",
    "RightShift": "rshift",
    "LeftControl": "lctrl",
    "RightControl": "rctrl",
    "LeftAlt": "lalt",
    "RightAlt": "ralt",
    "SpaceBar": "space",
}
MAPPING = re.compile(r'ActionName="([^"]+)",bShift=False,bCtrl=False,bAlt=False,bCmd=False,Key=(\w+)\)')


def key_name(ue_key):
    return DIGITS.get(ue_key) or NAMES.get(ue_key) or ue_key.lower()


def game_keys(ini_text):
    keys = {}
    for action, key in MAPPING.findall(ini_text):
        if not key.startswith("Gamepad"):
            keys.setdefault(action, []).append(key_name(key))
    # 同一个动作可以有两个键，程序只会按键盘
    return {action: sorted(names, key=lambda name: 'mouse' in name) for action, names in keys.items()}


def ini_path(exe_path):
    # EM\Binaries\Win64\EM-Win64-Shipping.exe -> EM\Saved\Config\WindowsNoEditor\Input.ini
    em = os.path.dirname(os.path.dirname(os.path.dirname(exe_path)))
    return os.path.join(em, "Saved", "Config", "WindowsNoEditor", "Input.ini")


# 游戏自带的按键，没改过的动作不会写进 Input.ini
DEFAULT_KEYS = {"combat": "e", "ultimate": "q", "geniemon": "z", "dodge": "lshift", "interact": "f"}
RUN_ACTIONS = {"combat": "Skill1", "ultimate": "Skill2", "geniemon": "Skill3", "dodge": "Avoid", "interact": "Interactive"}


def keys_from_game(exe_path):
    """打关卡用的键，照游戏里的设置来。"""
    try:
        with open(ini_path(exe_path), encoding="utf-8") as f:
            game = game_keys(f.read())
    except (FileNotFoundError, TypeError):
        game = {}
    return {name: game.get(action, [DEFAULT_KEYS[name]])[0] for name, action in RUN_ACTIONS.items()}
