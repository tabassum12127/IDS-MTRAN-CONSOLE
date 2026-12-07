"""Loopback self-test: a few ordinary web requests to a throwaway server on 127.0.0.1.

Run the sensor on the loopback interface (lo0 on macOS, lo on Linux) in one window and
`python -m idsc.capture --selftest` in another; the Live page should show the requests.
Everything stays inside this computer: the server listens on 127.0.0.1 only and the client
asks it for one small page. This is the one file in idsc/capture allowed to open a socket.
"""

from __future__ import annotations

import http.server
import socketserver
import threading
import urllib.request

REQUESTS = 5


class _Quiet(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (the standard library names it)
        body = b"IDS-MTran self-test\n"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_) -> None:
        pass


class _Server(http.server.ThreadingHTTPServer):
    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)  # skip the reverse name lookup, which can hang
        self.server_name, self.server_port = "127.0.0.1", self.server_address[1]


def run(requests: int = REQUESTS) -> int:
    """Serve on 127.0.0.1, fetch the page a few times, stop; return an exit code."""
    server = _Server(("127.0.0.1", 0), _Quiet)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never via a proxy
    try:
        for _ in range(requests):
            with direct.open(f"http://127.0.0.1:{port}/", timeout=5) as r:
                r.read()
    finally:
        server.shutdown()
        server.server_close()
    print(f"Self-test done: {requests} requests to 127.0.0.1:{port}. With the sensor on the "
          "loopback interface they appear on the Live page within about 30 seconds.")  # fmt: skip
    return 0
