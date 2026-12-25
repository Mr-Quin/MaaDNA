"""由界面程序运行，负责连到运行 MaaDNA 的电脑。不识图也不操作游戏，Mac 上也能用。

界面程序每次从标准输入发来一行 JSON，这里在标准输出回一行。
"""

import json
import os
import sys

from src.remote.link import Link
from src.remote.machines import MachineError, Machines

STORE = os.path.join(os.path.expanduser('~'), '.config', 'dna-autopilot', 'machines.json')


class Client:
    CALLS = ('state', 'save', 'remove', 'connect')

    def __init__(self, path=STORE, link=None):
        self.machines, self.link = Machines(path), link or Link()

    def state(self, asked):
        return {'machines': self.machines.read(), 'link': self.link.state()}

    def save(self, asked):
        """name 是保存后的名称，没有填名称时会用 SSH 地址。"""
        try:
            return {'problem': '', 'name': self.machines.save(asked.get('machine') or {}, str(asked.get('old') or ''))}
        except MachineError as e:
            return {'problem': str(e), 'name': ''}

    def remove(self, asked):
        self.machines.remove(str(asked.get('name')))
        return {}

    def connect(self, asked):
        self.link.connect(self.machines.find(str(asked.get('name'))))
        return {}

    def answer(self, line):
        try:
            said = json.loads(line)
            if said['call'] not in self.CALLS:
                raise ValueError(f'unknown call {said["call"]}')
            return {'ok': getattr(self, said['call'])(said.get('asked') or {})}
        except Exception as e:
            return {'error': str(e)}


def main(input=sys.stdin.buffer, output=sys.stdout.buffer):
    client = Client()
    # 改为控制本机时，界面程序会关掉输入。它自己不管怎么退出，输入也会断
    for line in input:
        output.write(json.dumps(client.answer(line)).encode() + b'\n')
        output.flush()
    client.link.disconnect(wait=5)


if __name__ == '__main__':
    main()
