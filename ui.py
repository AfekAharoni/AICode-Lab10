"""Real-time terminal view: the world ticks on its own while you type.

Layout: header / NOW (trains + who is where, a few lines) / feed / optional inspect panel / input line.
"""

import curses
import time

from commands import handle
from world import MAP


class App:
    def __init__(self, scr, world, tick_seconds):
        self.scr, self.w, self.tick_seconds = scr, world, tick_seconds
        self.paused, self.view, self.inspecting = False, "world", None
        self.buf = ""
        curses.curs_set(1)
        scr.timeout(100)
        self.color = curses.has_colors()
        if self.color:
            curses.use_default_colors()
            curses.init_pair(1, curses.COLOR_CYAN, -1)  # you
            curses.init_pair(2, curses.COLOR_YELLOW, -1)  # trains / PA
            curses.init_pair(3, curses.COLOR_GREEN, -1)  # speech
            curses.init_pair(4, curses.COLOR_RED, -1)  # refusals

    def attr(self, n, extra=0):
        return (curses.color_pair(n) if self.color else 0) | extra

    def put(self, y, x, text, attr=0):
        h, wd = self.scr.getmaxyx()
        if 0 <= y < h and x < wd:
            try:
                self.scr.addnstr(y, x, text, max(0, wd - x - 1), attr)
            except curses.error:
                pass

    def loop(self):
        self.w.reply("You are the Detective. Type 'help' for commands, 'look' to look around.")
        next_tick = time.monotonic() + self.tick_seconds
        while True:
            now = time.monotonic()
            if self.paused:
                next_tick = now + self.tick_seconds
            elif now >= next_tick:
                with self.w.lock:
                    self.w.tick()
                next_tick = now + self.tick_seconds
            try:
                ch = self.scr.get_wch()
            except curses.error:
                ch = None
            if ch is not None and not self.key(ch):
                return
            with self.w.lock:
                self.draw()

    def key(self, ch):
        if ch in ("\n", "\r", curses.KEY_ENTER):
            line, self.buf = self.buf, ""
            with self.w.lock:
                return handle(self.w, line, ui=self)
        if ch in (curses.KEY_BACKSPACE, "\x7f", "\b"):
            self.buf = self.buf[:-1]
        elif ch == "\x1b":
            self.buf = ""
        elif isinstance(ch, str) and ch.isprintable():
            self.buf += ch
        return True

    def draw(self):
        s, w = self.scr, self.w
        s.erase()
        h, wd = s.getmaxyx()
        state = " [PAUSED]" if self.paused else ""
        self.put(0, 0, f" HALVORSEN JUNCTION  {w.clock}  turn {w.turn}{state}  view:{self.view}  log: {w.log.path} ".ljust(wd),
                 curses.A_REVERSE)

        # NOW: a calm summary in a few lines
        y = 1
        trains = "  ".join(f"{t['id']} [{t['state']}, {t['platform'].replace('_', ' ')}]" for t in w.upcoming(3))
        self.put(y, 1, "trains: " + trains, self.attr(2))
        y += 1
        for place in MAP:
            ppl = [("*" if p.name == w.PERSON else "") + p.name for p in w.here(place)]
            items = w.items_at(place)
            if ppl or items:
                line = f"{place:14} {', '.join(ppl)}"
                if items:
                    line += f"   [{', '.join(items)}]"
                self.put(y, 1, line, self.attr(1) if w.PERSON in [p.name for p in w.here(place)] else 0)
                y += 1
        self.put(y, 0, "─" * (wd - 1))
        y += 1

        # inspect panel on the right
        feed_w = wd
        if self.inspecting:
            feed_w = wd // 2
            self.draw_inspect(y, feed_w, h - 3)

        # feed
        rows = h - 2 - y
        if self.view == "world":  # god's eye: what happens, without each inhabitant's copy of it
            items = [e for e in w.feed if e["kind"] != "perceive"]
        else:  # only what the detective perceives or does
            items = [e for e in w.feed if e["mine"]]
        for i, e in enumerate(items[-rows:] if rows > 0 else []):
            a = 0
            if e["kind"] == "reply":
                a = self.attr(4) if e["text"].startswith("can't") else self.attr(1)
            elif e["who"] in ("pa_system",) or "train" in e["text"].lower() or "PA (" in e["text"]:
                a = self.attr(2)
            elif e["kind"] == "message":
                a = self.attr(3)
            elif e["mine"]:
                a = self.attr(1)
            prefix = "  " if e["kind"] == "reply" else f"{e['clock']} "
            self.put(y + i, 1, (prefix + e["text"])[: feed_w - 2], a)

        self.put(h - 2, 0, "─" * (wd - 1))
        self.put(h - 1, 0, "> " + self.buf)
        s.move(h - 1, min(wd - 1, 2 + len(self.buf)))
        s.refresh()

    def draw_inspect(self, top, x, bottom):
        p = self.w.people.get(self.inspecting)
        lines = []
        if not p:
            dep = next((d for d in self.w.departed if d["name"] == self.inspecting), None)
            lines = [f"{self.inspecting} has left the station", f"(boarded the {dep['train']} at {dep['clock']})" if dep else ""]
        else:
            held = self.w.held_by(p.name)
            lines = [f"{p.name} - {p.role}", f"kind: {p.kind}   at: {p.location}",
                     f"holding: {', '.join(held) or 'nothing'}", "", "perceived (newest first):"]
            for m in reversed(p.memory):
                lines.append(f" {m['clock']} {m['how']}: {m['text']}")
        for i, ln in enumerate(lines[: bottom - top]):
            self.put(top + i, x, "│ " + ln, self.attr(1) if i == 0 else 0)


def run(world, tick_seconds):
    curses.wrapper(lambda scr: App(scr, world, tick_seconds).loop())
