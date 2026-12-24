"""Browser view: a live floor plan of the station. Standard library only.

The world ticks in the main thread; HTTP requests arrive in others. Everything that touches the world
holds the world's lock. The page polls GET /state and sends the detective's actions to POST /command.
"""

import json
import os
import shutil
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from commands import handle
from world import MAP

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "index.html")


class WebUI:
    def __init__(self, world, tick_seconds):
        self.w, self.tick_seconds = world, tick_seconds
        self.paused, self.view, self.inspecting = False, "world", None  # commands.handle() sets these
        self.lock = world.lock
        self.stop = threading.Event()

    def state(self, since=0, inspect=None):
        """Everything the page needs to draw one frame (call with the lock held)."""
        w = self.w
        return {
            "run": w.log.path, "clock": w.clock, "minutes": w.minutes, "turn": w.turn,
            "paused": self.paused, "speed": self.tick_seconds, "me": w.PERSON,
            "map": MAP,
            "people": [{"name": p.name, "role": p.role, "kind": p.kind, "at": p.location,
                        "holding": w.held_by(p.name), "thinking": getattr(p, "thinking", False)} for p in w.people.values()],
            "items": [{"name": n, "at": it["at"]} for n, it in w.items.items() if it["at"]],
            "trains": [{k: t[k] for k in ("id", "dest", "platform", "arrive", "depart", "state")}
                       for t in w.upcoming(4)],
            "feed": [e for e in w.feed if e["id"] > since],
            "inspect": self.inspect(inspect) if inspect else None,
        }

    def inspect(self, name):
        p = self.w.people.get(name)
        if p:
            calls = getattr(p, "calls", [])
            return {"name": name, "memory": list(p.memory)[::-1], "calls": len(calls),
                    "total_usd": sum(c["cost_usd"] or 0 for c in calls), "last_call": calls[-1] if calls else None}
        gone = next((d for d in self.w.departed if d["name"] == name), None)
        return {"name": name, "gone": gone or True}

    def command(self, line):
        """Run one command; return the lines the world answered with."""
        last = self.w.feed[-1]["id"] if self.w.feed else 0
        if not handle(self.w, line, ui=self):
            self.stop.set()
        return [e["text"] for e in self.w.feed if e["id"] > last and e["kind"] == "reply"]


def make_handler(ui):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", f"{ctype}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/":
                with open(PAGE, "rb") as f:
                    self.send(200, f.read(), "text/html")
            elif url.path == "/state":
                q = parse_qs(url.query)
                since = q.get("since", ["0"])[0]
                with ui.lock:
                    state = ui.state(int(since) if since.isdigit() else 0, q.get("inspect", [None])[0])
                self.send(200, state)
            else:
                self.send(404, {"error": "not found"})

        def do_POST(self):
            # Requiring JSON stops other websites from posting commands to this local server.
            if self.path != "/command" or self.headers.get("Content-Type") != "application/json":
                return self.send(400, {"error": "bad request"})
            try:
                line = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))["line"]
                line = " ".join(str(line).split())[:500]
            except (ValueError, KeyError, TypeError):
                return self.send(400, {"error": "bad request"})
            with ui.lock:
                if ui.stop.is_set():
                    return self.send(409, {"error": "the run has ended"})
                lines = ui.command(line)
            self.send(200, {"lines": lines})

    return Handler


def open_browser(url):
    if shutil.which("cmd.exe"):  # WSL: use the Windows browser
        subprocess.Popen(["cmd.exe", "/c", "start", url], cwd="/mnt/c",
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(url)


def serve(ui, port):
    for p in range(port, port + 10):  # an older run may still hold the port
        try:
            return ThreadingHTTPServer(("127.0.0.1", p), make_handler(ui))
        except OSError:
            continue
    raise SystemExit(f"no free port between {port} and {port + 9}")


def run(world, tick_seconds, port=8010, browser=True):
    ui = WebUI(world, tick_seconds)
    server = serve(ui, port)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://localhost:{server.server_address[1]}"
    print(f"Halvorsen Junction is open at {url}  (Ctrl+C to end the run)")
    if browser:
        open_browser(url)
    next_tick = time.monotonic() + ui.tick_seconds
    try:
        while not ui.stop.wait(0.05):
            now = time.monotonic()
            if ui.paused:
                next_tick = now + ui.tick_seconds
            elif now >= next_tick:
                with ui.lock:
                    if not ui.stop.is_set():
                        world.tick()
                next_tick = now + ui.tick_seconds
            else:
                next_tick = min(next_tick, now + ui.tick_seconds)  # a new, faster speed applies at once
        time.sleep(0.3)  # let the last reply reach the page
    except KeyboardInterrupt:
        print()
    finally:
        server.shutdown()
