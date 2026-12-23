"""Serve the localhost-only DEMO bank pages on 127.0.0.1:8081 (no form handling)."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parent


class DemoOnlyHandler(SimpleHTTPRequestHandler):
    """Static GET-only handler; rejects POST/PUT so no form data can ever be accepted."""

    def do_POST(self):
        self.send_response(405)
        self.end_headers()
        self.wfile.write(b"DEMO site accepts no form submissions.")

    def log_message(self, format, *args):
        print(f"[demo_site] {format % args}")


def main() -> None:
    handler = partial(DemoOnlyHandler, directory=str(DEMO_DIR))
    server = ThreadingHTTPServer(("127.0.0.1", 8081), handler)
    print("DEMO site serving at http://127.0.0.1:8081/index.html (localhost only)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped demo site.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
