"""Try Jobba on your own computer: python dev.py  then open http://localhost:3000"""
import functools
import os
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "api"))
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines():
        if "=" in line and not line.startswith("#"):
            name, value = line.split("=", 1)
            os.environ.setdefault(name.strip(), value.strip())
import search  # noqa: E402


class Dev(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.split("?")[0] == "/api/search":
            search.handler.do_GET(self)
        else:
            super().do_GET()


if __name__ == "__main__":
    print("Jobba is running at http://localhost:3000 (press Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", 3000), functools.partial(Dev, directory=str(ROOT / "public"))).serve_forever()
