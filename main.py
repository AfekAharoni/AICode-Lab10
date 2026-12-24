"""Halvorsen Junction - a small train station full of inhabitants.

  python3 main.py                       live floor plan in the browser (one game minute every 7 s)
  python3 main.py --tick 3              faster (the page also has a speed menu)
  python3 main.py --terminal            the old text view
  python3 main.py --headless --turns 40 --do "go ticket_hall; wait 5; look"
                                         no UI: run a script of commands, print the feed
"""

import argparse

from commands import handle
from inhabitants import populate
from world import World


def headless(w, turns, script):
    from agents import settle

    shown = 0

    def flush():
        nonlocal shown
        feed = list(w.feed)
        for e in feed[shown:]:
            if e["kind"] != "perceive":
                print(("    " if e["kind"] == "reply" else f"{e['clock']} ") + e["text"])
        shown = len(feed)

    for cmd in [c.strip() for c in script.split(";") if c.strip()]:
        if cmd.startswith("wait"):
            for _ in range(int(cmd.split()[1]) if len(cmd.split()) > 1 else 1):
                with w.lock:
                    w.tick()
                turns -= 1
        else:
            print(f"> {cmd}")
            with w.lock:
                handle(w, cmd)
            settle(w)  # let the agents answer before time moves on
        flush()
    for _ in range(max(0, turns)):
        with w.lock:
            w.tick()
    flush()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tick", type=float, default=7.0, help="real seconds per turn (one game minute)")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--port", type=int, default=8010)
    ap.add_argument("--no-browser", action="store_true", help="don't open the browser automatically")
    ap.add_argument("--terminal", action="store_true", help="text view in the terminal instead of the browser")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--turns", type=int, default=30)
    ap.add_argument("--do", default="", help="commands separated by ';' (use 'wait N' to let turns pass)")
    args = ap.parse_args()

    print("Opening the station (the first start can take half a minute)...", flush=True)
    w = World(seed=args.seed)
    w.record("event", "world", f"A new run begins at Halvorsen Junction at {w.clock}.", cause="startup",
             where=["station"], seed=args.seed, tick_seconds=args.tick)
    populate(w)
    try:
        if args.headless:
            headless(w, args.turns, args.do)
        elif args.terminal:
            import ui
            ui.run(w, args.tick)
        else:
            import webui
            webui.run(w, args.tick, port=args.port, browser=not args.no_browser)
    finally:
        w.close()
        print(f"log written to {w.log.path}")


if __name__ == "__main__":
    main()
