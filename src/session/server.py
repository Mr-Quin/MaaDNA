"""让本机的 agent.py 连进来的小服务。端口和口令写在 mark 文件里，每次都换，服务停了就删掉。

只收带口令的请求：浏览器里别的网站碰得到本机端口，但读不到这个文件。
"""

import contextlib
import hmac
import json
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from src.session.protocol import error, reply

LIMIT = 1 << 20


@contextlib.contextmanager
def serving(call, mark):
    """with 里面时接受请求。call(工具名, 参数) 返回工具的答复，会从别的线程里调。"""
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def log_message(self, *_):
            pass

        def do_POST(self):
            if not hmac.compare_digest(self.headers.get('authorization', '').encode(), f'Bearer {token}'.encode()):
                return self.answer(403)
            size = self.headers.get('content-length', '')
            if not size.isdigit() or int(size) > LIMIT:
                return self.answer(413)
            try:
                message = json.loads(self.rfile.read(int(size)))
            except ValueError:
                return self.answer(400, error(None, -32700, 'Parse error'))
            answer = reply(message, call)
            self.answer(202 if answer is None else 200, answer)

        def answer(self, code, value=None):
            body = b'' if value is None else json.dumps(value).encode()
            self.send_response(code)
            self.send_header('content-type', 'application/json')
            self.send_header('content-length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name='agent-server', daemon=True).start()
    try:
        write(mark, {'port': server.server_port, 'token': token})
        yield server.server_port
    finally:
        with contextlib.suppress(OSError):
            os.remove(mark)
        server.shutdown()
        server.server_close()


def write(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    half = f'{path}.{os.getpid()}'
    with open(half, 'w', encoding='utf-8') as f:
        json.dump(value, f)
    os.replace(half, path)
