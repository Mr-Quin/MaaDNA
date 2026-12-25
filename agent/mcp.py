"""让智能体接入 MaaDNA（MCP，标准输入输出）。

    python\\python.exe agent\\mcp.py                      程序在这台电脑上
    ssh 电脑名称 "<程序目录>\\python\\python.exe" "<程序目录>\\agent\\mcp.py"    程序在另一台电脑上

加上 status 或 stop 时，只查看运行情况，或停止正在运行的任务，然后退出：

    python\\python.exe agent\\mcp.py status

「智能体操作」任务运行时才接受操作。没运行时工具照样列得出来，调用时才报错。查看情况和停止不受影响。
"""

import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.run.record import Unknown, lines, request_stop, status
from src.session.protocol import error, failed, reply, said

DATA = os.environ.get('PI_USER_DATA_DIR') or ROOT
MARK = os.path.join(DATA, 'config', 'agent.json')
# 比程序自己等一次操作的时间长
ANSWER_WAIT = 180
CLOSED = '「智能体操作」任务未运行。请让用户在 MaaDNA 中启动此任务。'


def forward(name, given, mark=MARK):
    try:
        with open(mark, encoding='utf-8') as f:
            where = json.load(f)
        port, token = int(where['port']), where['token']
    except (OSError, ValueError, KeyError, TypeError):
        return failed(CLOSED)
    body = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': name, 'arguments': given}}
    headers = {'content-type': 'application/json', 'authorization': f'Bearer {token}'}
    try:
        asked = urllib.request.Request(f'http://127.0.0.1:{port}/mcp', json.dumps(body).encode(), headers)
        # 系统设了代理时，默认会把发给本机的请求也交给代理
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(asked, timeout=ANSWER_WAIT) as got:
            answer = json.load(got)
    except ConnectionRefusedError:
        return failed(CLOSED)
    except (OSError, ValueError) as e:
        if isinstance(getattr(e, 'reason', None), ConnectionRefusedError):
            return failed(CLOSED)
        return failed(f'与 MaaDNA 的连接失败，操作可能已执行：{e}')
    return answer.get('result') or failed(answer['error']['message'])


def answer(name, given):
    """查看情况和停止不需要「智能体操作」任务，在这里就能答。"""
    try:
        return answered(name, given)
    except (Unknown, OSError) as e:
        return failed(f'{e}')


def answered(name, given):
    if name == 'stop_run':
        stopped, note = request_stop(DATA)
        return said({'stopped': stopped, 'note': note})
    if name != 'get_status':
        return forward(name, given)
    run = status(DATA)
    closed = {'anti_cheat_stop': run['anti_cheat_stop'], 'session': None, 'scan': None}
    got = forward(name, given)
    return said({**(closed if got.get('isError') else json.loads(got['content'][0]['text'])), 'run': run})


def command(word):
    if word == 'status':
        print('\n'.join(lines(status(DATA))))
        return 0
    if word == 'stop':
        stopped, note = request_stop(DATA)
        print(note)
        return 0 if stopped else 1
    print(f'未知命令：{word}。可用的命令：status、stop', file=sys.stderr)
    return 2


def main():
    # 协议规定用 UTF-8，Windows 上默认不是
    sys.stdin.reconfigure(encoding='utf-8')
    sys.stdout.reconfigure(encoding='utf-8', newline='\n')
    sys.stderr.reconfigure(encoding='utf-8')
    if len(sys.argv) > 1:
        try:
            sys.exit(command(sys.argv[1]))
        except Unknown as e:
            sys.exit(f'{e}')
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            got = reply(json.loads(line), answer)
        except json.JSONDecodeError:
            got = error(None, -32700, 'Parse error')
        if got is not None:
            print(json.dumps(got, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
