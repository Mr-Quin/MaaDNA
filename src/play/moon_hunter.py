"""狩月人之阶的一局。"""

from src.play.level import Level

DODGE = 'dodge'
ROUTE = (
    (0.5286, 'w', True),
    (0.3853, DODGE, True),
    (0.4403, DODGE, False),
    (0.9652, DODGE, True),
    (0.8642, DODGE, False),
    (0.4469, DODGE, True),
    (0.3370, DODGE, False),
    (0.0844, 'w', False),
    (0.0051, 'd', True),
    (0.3361, DODGE, True),
    (0.4116, DODGE, False),
    (0.4571, 'd', False),
)


class MoonHunter(Level):
    results = ('syr_hud_restart',)

    def route(self):
        return [(wait, self.keys.get(key, key), down) for wait, key, down in ROUTE]
