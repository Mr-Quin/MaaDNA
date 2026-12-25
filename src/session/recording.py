"""录制：一次会话做了什么。每次会话一个文件夹，trace.jsonl 里一行一件事，配操作前后的画面。

  {'session': {'id', 'agent', 'goal'}}
  {'action': {'do': 'click', 'text', 'x', 'y'}, 'why', 'before': {...}, 'after': {...}, 'changed', 'error', 'refused'}
  {'end': 结果, 'why'}
before 和 after 是 {'screen', 'info', 'texts', 'shot'}，以后要把录制整理成预设，靠的就是它们。
"""

import os

from src.session.files import TRACE, Folder, events_in, run_ids, save_jpg, shot_path

KEEP = 50
DONE, LEFT, TAKEN, TROUBLE, LIVE, LOST = '已完成', '已超时', '用户接管', '出错', '进行中', '中断'


class Entry:
    def __init__(self, recording, what, why):
        self.recording, self.number = recording, recording.number
        self.said = {'action': what, 'why': why}

    def side(self, name, view):
        shot = f'{self.number:04d}-{name}.jpg'
        if not save_jpg(os.path.join(self.recording.folder, shot), view.img):
            shot = ''
        self.said[name] = {**view.said(), 'shot': shot}

    def before(self, view):
        self.side('before', view)

    def after(self, view, changed):
        self.side('after', view)
        self.write(changed=changed)

    def failed(self, error, refused=False):
        self.write(error=error, refused=refused)

    def write(self, **more):
        self.recording.files.event(**self.said, **more)


class Recording:
    def __init__(self, agent, goal, root, keep=KEEP):
        self.files = Folder(root, keep)
        self.folder = self.files.folder
        self.id = os.path.basename(self.folder)
        self.number = 0
        self.files.event(session={'agent': agent, 'goal': goal})

    def begin(self, what, why):
        self.number += 1
        return Entry(self, what, why)

    def end(self, state, why):
        self.files.event(end=state, why=why)


def listed(root, live=''):
    """新的在前。"""
    return [glance(root, name, name == live) for name in run_ids(root)]


def glance(root, name, live=False):
    said = read(root, name, live)
    return {**{k: said[k] for k in ('id', 'agent', 'goal', 'start', 'end', 'state', 'why')}, 'count': len(said['steps'])}


def read(root, name, live=False):
    if name not in run_ids(root):
        raise ValueError(f'未找到录制「{name}」，请刷新后重试。')
    folder = os.path.join(root, name)
    said = {
        'id': name,
        'agent': '',
        'goal': '',
        'start': None,
        'end': None,
        'state': LIVE if live else LOST,
        'why': '',
        'steps': [],
    }
    for e in events_in(folder) if os.path.exists(os.path.join(folder, TRACE)) else []:
        said['start'] = said['start'] or e['at']
        if 'session' in e:
            said.update(e['session'])
        elif 'action' in e:
            said['steps'].append(e)
        elif 'end' in e:
            said.update(state=e['end'], why=e['why'], end=e['at'])
    if said['end'] is None and not live and said['steps']:
        said['end'] = said['steps'][-1]['at']
    return said


def brief(said):
    """只看经过时不需要整屏的文字。"""

    def side(part):
        return {k: v for k, v in part.items() if k in ('screen', 'shot')}

    steps = [{k: side(v) if k in ('before', 'after') else v for k, v in step.items()} for step in said['steps']]
    return {**said, 'steps': steps}


def shot(root, name, picture):
    with open(shot_path(root, name, picture), 'rb') as f:
        return f.read()
