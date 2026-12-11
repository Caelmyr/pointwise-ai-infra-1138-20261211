"""Small JSON HTTP adapter for the renderer and capture terminal."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .contracts import Invalid, check, encode
from .dispatch import READS, WRITES, apply


MAX_BODY = 512 * 1024


class RequestHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def response(self, status, body):
        data = encode(body).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/healthz':
            self.response(200, {'ready': True})
        elif path == '/routes':
            rows = [{'action': action, 'writes': action in WRITES} for action in sorted(set(READS) | set(WRITES))]
            self.response(200, {'routes': rows})
        else:
            self.response(404, {'error': 'unknown route'})

    def do_POST(self):
        segments = urlsplit(self.path).path.split('/')
        try:
            check(len(segments) == 3 and segments[1] == 'v1', 'unknown route', 404)
            amount = self.headers.get('Content-Length', '')
            check(amount.isascii() and amount.isdecimal() and len(amount) < 12, 'invalid request length')
            size = int(amount)
            check(size <= MAX_BODY, 'request is too large', 413)
            packet = json.loads(self.rfile.read(size))
            result = apply(self.server.desk, segments[-1], packet)
        except (UnicodeError, json.JSONDecodeError):
            self.response(400, {'error': 'malformed JSON'})
        except Invalid as exc:
            body = {'error': str(exc)}
            if exc.details is not None:
                body['details'] = exc.details
            self.response(exc.status, body)
        else:
            self.response(200, result)


class RendererServer(ThreadingHTTPServer):
    def __init__(self, address, desk):
        self.desk = desk
        super().__init__(address, RequestHandler)


def serve(desk, host, port):
    with RendererServer((host, port), desk) as service:
        print(encode({'ready': True, 'port': service.server_port}), flush=True)
        try:
            service.serve_forever()
        except KeyboardInterrupt:
            pass
