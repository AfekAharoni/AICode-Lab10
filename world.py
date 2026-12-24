"""Halvorsen Junction: the place, its clock, its trains, and the rules of who perceives what."""

import random
import re
import threading
from collections import deque

from runlog import RunLog

MAP = {
    "entrance": {
        "desc": "Glass doors onto a wet street. Taxis idle outside.",
        "exits": ["ticket_hall"],
    },
    "ticket_hall": {
        "desc": "A ticket machine, a departures board, a bench under a big clock.",
        "exits": ["entrance", "concourse"],
    },
    "concourse": {
        "desc": "The wide hall everything opens onto. Pigeons in the rafters.",
        "exits": ["ticket_hall", "platform_1", "platform_2", "cafe", "lost_property", "office"],
    },
    "platform_1": {"desc": "Platform 1, northbound. A yellow line and a long bench.", "exits": ["concourse"]},
    "platform_2": {"desc": "Platform 2, southbound. A broken vending machine.", "exits": ["concourse"]},
    "cafe": {"desc": "A narrow cafe that smells of burnt coffee. Three stools.", "exits": ["concourse"]},
    "lost_property": {"desc": "Shelves of umbrellas, gloves and one lonely trombone.", "exits": ["concourse"]},
    "office": {"desc": "The station office. The public address microphone sits on the desk.", "exits": ["concourse"]},
}

DESTINATIONS = ["Northgate", "Saltmere", "Eastbrook", "Kellin Bay"]


def norm_place(text):
    t = text.strip().lower().replace(" ", "_").replace("-", "_")
    aliases = {"p1": "platform_1", "p2": "platform_2", "lost": "lost_property", "tickets": "ticket_hall",
               "hall": "ticket_hall", "platform1": "platform_1", "platform2": "platform_2"}
    return aliases.get(t, t)


def next_step(start, goal):
    """First step on the shortest path from start to goal (None if already there or unreachable)."""
    if start == goal:
        return None
    seen, frontier = {start: None}, deque([start])
    while frontier:
        cur = frontier.popleft()
        for nxt in MAP[cur]["exits"]:
            if nxt not in seen:
                seen[nxt] = cur
                if nxt == goal:
                    while seen[nxt] != start:
                        nxt = seen[nxt]
                    return nxt
                frontier.append(nxt)
    return None


def pretty(place):
    return place.replace("_", " ")


HOW_VERB = {"seen": "saw", "heard": "heard", "told": "was told", "overheard": "overheard", "felt": "felt"}


def fmt_clock(minutes):
    return f"{minutes // 60 % 24:02d}:{minutes % 60:02d}"


class World:
    PERSON = "Detective"

    def __init__(self, seed=None, log_dir="logs", start="07:30"):
        self.rng = random.Random(seed)
        h, m = map(int, start.split(":"))
        self.minutes = h * 60 + m
        self.turn = 0
        self.log = RunLog(log_dir)
        self.lock = threading.RLock()  # agents and the browser act from other threads
        self.closed = False
        self.arrivals = []  # (turn, function that makes an inhabitant): people who turn up later
        self.brain = None  # runs the SDK agents, if there are any (agents.Brain)
        self.people = {}  # name -> Inhabitant (insertion order = acting order)
        self.items = {}  # name -> {"at": place or None, "holder": name or None, "owner": name or None,
        #          "proof": word a claimant must have said, "feel": what its carrier notices}
        self.trains = self._make_schedule()
        self.feed = deque(maxlen=300)  # what the UI shows: {"id","clock","kind","who","text","mine",...}
        self._feed_id = 0
        self.departed = []  # passengers who left on a train

    # ----- time ---------------------------------------------------------------------------------
    @property
    def clock(self):
        return fmt_clock(self.minutes)

    def _make_schedule(self):
        trains, t = [], self.minutes + 8
        for i in range(40):
            dest = DESTINATIONS[i % len(DESTINATIONS)]
            platform = "platform_1" if dest in ("Northgate", "Eastbrook") else "platform_2"
            trains.append({"id": f"{fmt_clock(t + 2)} to {dest}", "dest": dest, "platform": platform,
                           "arrive": t, "depart": t + 2, "state": "scheduled"})
            t += 5
        return trains

    def upcoming(self, n=3):
        return [tr for tr in self.trains if tr["state"] != "departed"][:n]

    def train_for(self, dest, after_minutes):
        for tr in self.trains:
            if tr["dest"] == dest and tr["state"] != "departed" and tr["depart"] >= after_minutes:
                return tr
        return None

    def train_at(self, place):
        for tr in self.trains:
            if tr["platform"] == place and tr["state"] == "boarding":
                return tr
        return None

    # ----- logging and the UI feed --------------------------------------------------------------
    def record(self, kind, who, text, feed=True, mine=False, **fields):
        if self.closed:  # an agent finished thinking after the run ended
            return None
        entry = self.log.write(turn=self.turn, clock=self.clock, kind=kind, who=who, text=text, **fields)
        if feed:
            extra = {k: fields[k] for k in ("cause", "words", "channel") if k in fields}
            self._show(kind, who, text, mine, **extra)
        return entry

    def _show(self, kind, who, text, mine, **extra):
        self._feed_id += 1
        self.feed.append({"id": self._feed_id, "clock": self.clock, "kind": kind, "who": who, "text": text,
                          "mine": mine, **extra})

    def reply(self, text):
        """A line shown to the person (result of a command); not a world event."""
        self._show("reply", self.PERSON, text, True)

    # ----- people and things --------------------------------------------------------------------
    def add(self, inh, why="arrives"):
        self.people[inh.name] = inh
        self.emit(f"{inh.name} ({inh.role}) {why} at the {pretty(inh.location)}.", where=inh.location,
                  cause="spawn", who=inh.name, kind_of=inh.kind)

    def remove(self, name, text, cause):
        inh = self.people.pop(name)
        for item in self.items.values():
            if item["holder"] == name:
                item["holder"] = None
                item["at"] = None  # it left with them
        self.emit(text, where=inh.location, cause=cause, who=name)
        return inh

    def find(self, name):
        name = name.strip().lower()
        for n, p in self.people.items():
            if n.lower() == name or n.lower().startswith(name):
                return p
        return None

    def here(self, place, exclude=()):
        return [p for p in self.people.values() if p.location == place and p.name not in exclude]

    def items_at(self, place):
        return [n for n, it in self.items.items() if it["at"] == place and it["holder"] is None]

    def held_by(self, name):
        return [n for n, it in self.items.items() if it["holder"] == name]

    # ----- perception ---------------------------------------------------------------------------
    def emit(self, text, where, cause, who="world", reach="local", heard_text=None, **fields):
        """Something changed in the world. Who perceives it depends on where they are.

        reach: local    -> only people in `where` see it
               adjacent -> people next door hear `heard_text`
               station  -> everyone in the station hears it
        """
        places = [where] if isinstance(where, str) else list(where)
        self.record("event", who, text, where=places, cause=cause, reach=reach, **fields)
        near = {x for pl in places for x in MAP[pl]["exits"]} - set(places)
        for p in list(self.people.values()):
            if p.name == who:
                p.did(self, "did", text, cause)
                continue
            if p.location in places:
                self.perceive(p, text, "seen", who)
            elif reach == "adjacent" and p.location in near:
                self.perceive(p, heard_text or text, "heard", who)
            elif reach == "station":
                self.perceive(p, heard_text or text, "heard", who)

    def perceive(self, p, text, how, source, pa=False, whisper=False):
        if not p.perceives:
            return
        memory = {"clock": self.clock, "how": how, "text": text, "source": source}
        if pa:
            memory["pa"] = True
        if whisper:
            memory["whisper"] = True  # an agent answers a whisper with a whisper
        p.memory.append(memory)
        mine = p.name == self.PERSON
        self.record("perceive", p.name, f"{p.name} {HOW_VERB.get(how, how)}: {text}", feed=mine, mine=mine,
                    how=how, source=source, perceived=text, where=p.location)
        p.notice(self, memory)

    def say(self, speaker, words, to=None, channel="spoken"):
        """Speech reaches the room. A whisper reaches only `to`; the others just see that someone whispered."""
        sp = self.people[speaker]
        listeners = self.here(sp.location, exclude=(speaker,))
        to = [t for t in (to or []) if t != speaker]
        whisper = channel == "whisper" and bool(to)
        overheard = [] if whisper else [p.name for p in listeners if p.name not in to]
        target = ", ".join(to) if to else "the room"
        text = f'{speaker} {"whispers" if whisper else "says"} to {target}: "{words}"'
        if overheard and to:
            text += f" ({', '.join(overheard)} overhear{'s' if len(overheard) == 1 else ''})"
        self.record("message", speaker, text, to=to, channel=channel, overheard_by=overheard,
                    words=words, where=sp.location, mine=speaker == self.PERSON)
        sp.did(self, "said", f'"{words}" to {target}', "say")
        for p in listeners:
            how = "told" if (p.name in to or not to) else "overheard"
            if whisper and p.name not in to:
                self.perceive(p, f"{speaker} whispers something to {target}", "seen", speaker)
            else:
                self.perceive(p, f'{speaker} {"whispered" if whisper else "said"} "{words}"', how, speaker,
                              whisper=whisper)

    def converse(self, speaker, name, words, channel="spoken"):
        """Say something to one person here. A scripted person answers at once; an agent answers after thinking."""
        me, target = self.people[speaker], self.find(name) if name else None
        if not target or target is me or target.location != me.location:
            others = ", ".join(p.name for p in self.here(me.location, exclude=(speaker,)))
            return False, f"{name or 'that person'} is not here (here now: {others or 'nobody'})"
        if not words:
            return False, "say what?"
        answer = None if target.kind in ("agent", "person") else target.answer(self, speaker, words)
        self.say(speaker, words, to=[target.name], channel=channel)
        if answer is None:
            return True, f"{target.name} thinks about it" if target.kind == "agent" else f"{target.name} has heard you and may answer"
        self.say(target.name, answer, to=[speaker], channel=channel)
        return True, f"{target.name} answers: {answer}"

    def announce(self, speaker, words):
        text = f'PA ({speaker}): "{words}"'
        self.record("message", speaker, text, to=["everyone"], channel="pa", overheard_by=[], words=words,
                    where="station")
        for p in list(self.people.values()):
            if p.name != speaker:
                self.perceive(p, f'The loudspeaker: "{words}"', "heard", speaker, pa=True)

    # ----- actions (the world checks them; returns (ok, reason)) --------------------------------
    def move(self, name, to):
        p = self.people[name]
        to = norm_place(to)
        if to not in MAP:
            return False, f"there is no place called {to}"
        if to not in MAP[p.location]["exits"]:
            return False, f"the {pretty(to)} is not next to the {pretty(p.location)}"
        frm, p.location = p.location, to
        self.emit(f"{name} walks from the {pretty(frm)} to the {pretty(to)}.", where=[frm, to], cause="move", who=name,
                  frm=frm, to=to)
        return True, f"you walk to the {pretty(to)}"

    def take(self, name, item):
        p = self.people[name]
        match = [n for n in self.items_at(p.location) if item and (item.lower() in n or n in item.lower())]
        if not match:
            return False, f"there is no {item} here"
        if p.location == "lost_property":
            return False, "the shelves are behind the counter; Tomas has to hand it to you"
        it = match[0]
        self.items[it]["holder"], self.items[it]["at"] = name, None
        self.emit(f"{name} picks up the {it} in the {pretty(p.location)}.", where=p.location, cause="take",
                  who=name, item=it)
        return True, f"you take the {it}"

    def drop(self, name, item):
        p = self.people[name]
        match = [n for n in self.held_by(name) if n.startswith(item.lower())]
        if not match:
            return False, f"you are not holding a {item}"
        it = match[0]
        self.items[it]["holder"], self.items[it]["at"] = None, p.location
        self.emit(f"{name} puts down the {it} in the {pretty(p.location)}.", where=p.location, cause="drop",
                  who=name, item=it)
        return True, f"you put down the {it}"

    def hand_over(self, giver, to, item, inside):
        """Give a bag to someone here. The rule is code: they must have told the giver what is inside."""
        g, r = self.people[giver], self.find(to) if to.strip() else None
        if not r or r is g or r.location != g.location:
            return False, f"{to or 'that person'} is not here"
        words = set(re.findall(r"[a-z]+", item.lower()))
        match = [n for n in self.held_by(giver) + self.items_at(g.location) if words & set(n.split())]
        if not match:
            return False, f"there is no {item} here to hand over"
        it = match[0]
        proof = self.items[it].get("proof")
        if proof:
            told = " ".join(m["text"].lower() for m in g.memory if m["source"] == r.name and m["how"] != "seen")
            if proof not in inside.lower():
                return False, f"you lift the lid for a look, and that is not what is inside the {it}"
            if proof not in told:
                return False, f"{r.name} never told you that themselves"
        self.items[it]["holder"], self.items[it]["at"] = r.name, None
        self.emit(f"{giver} hands the {it} to {r.name}.", where=g.location, cause="hand_over", who=giver, item=it,
                  to=r.name)
        return True, f"you hand the {it} to {r.name}"

    def board(self, name):
        """Leave on the train standing here, with everything one carries."""
        p = self.people[name]
        tr = self.train_at(p.location)
        if not tr:
            return False, "no train is standing here"
        loot = self.held_by(name)
        with_what = f" with the {' and the '.join(loot)}" if loot else ""
        self.remove(name, f"{name} boards the {tr['id']}{with_what}.", cause="board")
        self.departed.append({"name": name, "train": tr["id"], "clock": self.clock})
        return True, f"you are on the {tr['id']}, and gone"

    # ----- the turn -----------------------------------------------------------------------------
    def tick(self):
        self.turn += 1
        self.minutes += 1
        self._step_trains()
        for p in list(self.people.values()):
            if p.name in self.people:
                p.step(self)
        from inhabitants import maybe_spawn_passenger
        maybe_spawn_passenger(self)
        for turn, make in list(self.arrivals):
            if self.turn >= turn:
                self.arrivals.remove((turn, make))
                self.add(make())

    def _step_trains(self):
        for tr in self.trains:
            pl = tr["platform"].replace("_", " ")
            if tr["state"] == "scheduled" and self.minutes >= tr["arrive"] - 3:
                tr["state"] = "announced"
                self.announce("pa_system", f"The {tr['id']} will arrive at {pl} in three minutes.")
            elif tr["state"] == "announced" and self.minutes >= tr["arrive"]:
                tr["state"] = "boarding"
                self.emit(f"The {tr['id']} pulls into {pl}.", where=tr["platform"], cause="schedule",
                          reach="adjacent", heard_text=f"A train screeches into {pl}.", train=tr["id"])
            elif tr["state"] == "boarding" and self.minutes >= tr["depart"]:
                self._depart(tr)

    def _depart(self, tr):
        tr["state"] = "departed"
        boarders = [p for p in self.here(tr["platform"]) if getattr(p, "dest", None) == tr["dest"]]
        for p in boarders:
            self.remove(p.name, f"{p.name} boards the {tr['id']}.", cause="board")
            self.departed.append({"name": p.name, "train": tr["id"], "clock": self.clock})
        pl = tr["platform"].replace("_", " ")
        self.emit(f"The {tr['id']} leaves {pl} with {len(boarders)} new passenger(s).", where=tr["platform"],
                  cause="schedule", reach="adjacent", heard_text=f"A train pulls out of {pl}.", train=tr["id"],
                  boarded=[p.name for p in boarders])

    def close(self):
        if self.brain:
            self.brain.close()
        self.record("event", "world", f"The run ends at {self.clock}, turn {self.turn}.", cause="shutdown",
                    where=["station"])
        self.closed = True
        self.log.close()
