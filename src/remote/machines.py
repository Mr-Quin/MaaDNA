"""记在自己电脑上的远程电脑。"""

import json
import os
import re

FIELDS = ('name', 'host', 'folder')
# 主机名会直接交给 ssh，开头是 - 会被当成选项
HOST = re.compile(r'^[^\s\x00-\x1f-][^\s\x00-\x1f]*$')


class MachineError(ValueError):
    pass


def clean(raw):
    machine = {k: str(raw.get(k) or '').strip() for k in FIELDS}
    # 资源管理器的「复制为路径」带引号，有人也会把 ssh 一起粘进来
    machine['folder'] = machine['folder'].strip('"\'').strip()
    machine['host'] = machine['host'].removeprefix('ssh ').strip()
    if not HOST.match(machine['host']):
        raise MachineError("SSH 地址格式不正确。请输入主机名、IP 地址或「用户名@地址」。如需指定端口，请先在 SSH 配置文件中设置主机别名。")
    if any(c in v for v in machine.values() for c in '\r\n\0'):
        raise MachineError("请删除输入内容中的换行符或空字符。")
    machine['name'] = machine['name'] or machine['host']
    return machine


def usable(entries):
    """手改文件改坏一条，不影响别的。"""
    for raw in entries:
        try:
            yield clean(raw)
        except (MachineError, AttributeError):
            pass


class Machines:
    def __init__(self, path):
        self.path = path

    def read(self):
        try:
            with open(self.path, encoding='utf-8') as f:
                return list(usable(json.load(f)['machines']))
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def write(self, machines):
        os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
        half = self.path + '.new'
        with open(half, 'w', encoding='utf-8') as f:
            json.dump({'machines': machines}, f, ensure_ascii=False, indent=1)
        os.replace(half, self.path)

    def save(self, raw, old=''):
        machine, machines = clean(raw), self.read()
        others = [m for m in machines if m['name'] != old]
        if any(m['name'] == machine['name'] for m in others):
            raise MachineError(f"电脑名称「{machine['name']}」已被使用，请更换名称。")
        at = next((i for i, m in enumerate(machines) if m['name'] == old), len(others))
        others.insert(at, machine)
        self.write(others)
        return machine['name']

    def remove(self, name):
        self.write([m for m in self.read() if m['name'] != name])

    def find(self, name):
        for machine in self.read():
            if machine['name'] == name:
                return machine
        raise MachineError(f"未找到远程电脑「{name}」，请检查电脑名称。")
