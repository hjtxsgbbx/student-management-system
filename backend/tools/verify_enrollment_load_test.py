"""Check socket reuse without reusing a student's identity or retrying a write."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from verify_enrollment_load import load_client


def test_reuse_is_per_connection_not_per_student():
    calls = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def do_POST(self):
            self.rfile.read(int(self.headers.get('Content-Length', '0')))
            calls.append((self.client_address, self.headers.get('Authorization'), self.headers.get('Cookie')))
            self.send_response(409 if self.path == '/stale' else 200)
            if self.path == '/stale':
                self.send_header('Connection', 'close')
            self.send_header('Set-Cookie', 'session=old')
            self.send_header('Content-Length', '2')
            self.end_headers()
            self.wfile.write(b'{}')

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with load_client(f'http://127.0.0.1:{server.server_port}', True) as send:
                assert send('POST', '/first', token='one') == (200, {})
                assert send('POST', '/stale', token='two') == (409, {})
                assert send('POST', '/third', body={'loginName': 'demo'}) == (200, {})
        finally:
            server.shutdown()
            worker.join(timeout=5)
    assert [c[1:] for c in calls] == [('Bearer one', None), ('Bearer two', None), (None, None)]
    assert calls[0][0] == calls[1][0] != calls[2][0]


def test_reuse_confined_to_disposable_loopback_service():
    for url in ('https://127.0.0.1:3333', 'http://example.com:1111', 'http://127.0.0.1:3333/name'):
        with pytest.raises(RuntimeError):
            with load_client(url, True):
                pass
