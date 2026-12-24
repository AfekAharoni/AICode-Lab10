"""The scripted inhabitants of Halvorsen Junction: each one only does what its code plans for (agents: agents.py)."""

import re
from collections import deque

from world import HOW_VERB, MAP, next_step

STOPWORDS = {"what", "where", "when", "who", "whose", "which", "have", "there", "this", "that", "with", "about",
             "your", "you", "did", "does", "anyone", "anything", "know", "seen", "saw", "the", "and", "for"}

PASSENGER_NAMES = ["Hana", "Oskar", "Priya", "Mateo", "Yusuf", "Greta", "Lior", "Ana", "Kofi", "Zara",
                   "Dmitri", "Noa", "Felix", "Amara", "Sven", "Tamar", "Ravi", "Elsa", "Jonah", "Mira"]


class Inhabitant:
    kind = "scripted"  # later: "agent" (Claude Agent SDK) or "d3" (local decision model)
    perceives = True

    def __init__(self, name, role, location):
        self.name, self.role, self.location = name, role, location
        self.memory = deque(maxlen=60)  # what this inhabitant perceived, newest last
        self.wait = 0

    def step(self, w):
        pass

    def notice(self, w, memory):
        """Something was just perceived. Agents override this to decide what wakes them."""

    def did(self, w, how, text, cause):
        """This inhabitant itself just acted or spoke. Agents override this to remember it."""

    def walk_toward(self, w, goal):
        nxt = next_step(self.location, goal)
        if nxt:
            w.move(self.name, nxt)
        return nxt is None  # True when already there

    def answer(self, w, asker, question):
        """Scripted answer: repeat the newest memory that shares a word with the question."""
        words = {x for x in re.findall(r"[a-z]+", question.lower()) if len(x) > 2 and x not in STOPWORDS}
        for m in reversed(self.memory):
            if m["source"] == asker:
                continue  # don't repeat the asker's own words back
            if words & set(re.findall(r"[a-z]+", m["text"].lower())):
                return f"At {m['clock']} I {HOW_VERB.get(m['how'], m['how'])} this: {m['text']}"
        return "Sorry, I don't know anything about that."


class Person(Inhabitant):
    """The detective, played by the human at the keyboard."""

    kind = "person"


class RoutineWalker(Inhabitant):
    """Walks a fixed loop of places, pausing at each."""

    def __init__(self, name, role, location, route, pause=2):
        super().__init__(name, role, location)
        self.route, self.i, self.pause = route, 0, pause

    def step(self, w):
        if self.wait > 0:
            self.wait -= 1
            return
        if self.walk_toward(w, self.route[self.i]):
            self.i = (self.i + 1) % len(self.route)
            self.wait = self.pause


class CafeOwner(Inhabitant):
    def step(self, w):
        customers = [p for p in w.here(self.location, exclude=(self.name,)) if isinstance(p, Passenger)]
        if customers and w.rng.random() < 0.3:
            c = w.rng.choice(customers)
            w.say(self.name, w.rng.choice(["Coffee?", "Mind the cups.", "Your train's not for a while, love."]),
                  to=[c.name])


class Cleaner(Inhabitant):
    """Wanders; any bag left alone with no owner nearby goes to lost property."""

    def __init__(self, name, role, location):
        super().__init__(name, role, location)
        self.carrying_to_lost = None

    def step(self, w):
        if self.carrying_to_lost:
            if self.walk_toward(w, "lost_property"):
                w.drop(self.name, self.carrying_to_lost)
                self.carrying_to_lost = None
            return
        for it in w.items_at(self.location):
            owner = w.items[it]["owner"]
            if self.location != "lost_property" and (owner is None or owner not in [p.name for p in w.here(self.location)]):
                w.say(self.name, f"Whose is this {it}? No one? Lost property, then.")
                w.take(self.name, it)
                self.carrying_to_lost = it
                return
        if w.rng.random() < 0.5:
            w.move(self.name, w.rng.choice(MAP[self.location]["exits"]))


class Pigeon(Inhabitant):
    """Plain code. Perceives nothing worth keeping."""

    kind = "code"
    perceives = False

    def step(self, w):
        if w.rng.random() < 0.4:
            w.move(self.name, w.rng.choice(MAP[self.location]["exits"]))

    def answer(self, w, asker, question):
        return "Coo."


class Passenger(Inhabitant):
    """entrance -> ticket hall (buy ticket) -> maybe cafe -> platform -> boards the train."""

    def __init__(self, name, location, dest, forgets=None):
        super().__init__(name, f"passenger to {dest}", location)
        self.dest, self.state, self.forgets = dest, "ticket", forgets

    def step(self, w):
        if self.wait > 0:
            self.wait -= 1
            return
        if self.state == "ticket":
            if self.walk_toward(w, "ticket_hall"):
                w.emit(f"{self.name} buys a ticket to {self.dest} at the machine.", where=self.location,
                       cause="routine", who=self.name)
                self.state = "cafe" if (self.forgets or w.rng.random() < 0.4) else "platform"
        elif self.state == "cafe":
            if self.walk_toward(w, "cafe"):
                w.emit(f"{self.name} orders a coffee.", where=self.location, cause="routine", who=self.name)
                if self.forgets and self.forgets in w.held_by(self.name):
                    w.drop(self.name, self.forgets)  # ...and walks off without it
                self.state, self.wait = "platform", w.rng.randint(1, 3)
        elif self.state == "platform":
            tr = w.train_for(self.dest, w.minutes)
            if tr and self.walk_toward(w, tr["platform"]):
                self.state = "waiting"
        elif self.state == "waiting" and w.rng.random() < 0.1:
            w.say(self.name, w.rng.choice(["Is it late again?", "Cold today.", f"Is this the {self.dest} train?"]))


def maybe_spawn_passenger(w):
    if w.turn % 4 != 0 or w.rng.random() < 0.3:
        return
    used = set(w.people) | {d["name"] for d in w.departed}
    free = [n for n in PASSENGER_NAMES if n not in used]
    if free:
        w.add(Passenger(w.rng.choice(free), "entrance", w.rng.choice(["Northgate", "Saltmere", "Eastbrook", "Kellin Bay"])))


def populate(w):
    w.add(Person(w.PERSON, "detective", "entrance"), why="steps in")
    w.add(RoutineWalker("Ines", "station master", "office",
                        ["office", "concourse", "platform_1", "concourse", "platform_2", "concourse"]))
    w.add(Inhabitant("Rafi", "ticket clerk", "ticket_hall"))
    w.add(CafeOwner("Bea", "cafe owner", "cafe"))
    from agents import AgentCleaner, Brain, Swindler
    w.brain = Brain()
    w.add(AgentCleaner("Tomas", "cleaner", "concourse", w.brain))
    w.add(Pigeon("pigeon", "pigeon", "concourse"))
    w.arrivals.append((6, lambda: Swindler("Corvin", "traveller", "entrance", w.brain)))
    # The seed of a mystery: Mr. Lind leaves his red suitcase in the cafe and catches his train without it.
    lind = Passenger("Lind", "ticket_hall", "Saltmere", forgets="red suitcase")
    w.add(lind)
    w.items["red suitcase"] = {"at": None, "holder": "Lind", "owner": "Lind", "proof": "metronome",
                               "feel": "something inside it clicks when it tilts"}
    # Only Lind knows what is inside, so whoever wants to prove the bag is theirs must catch him before his train.
    lind.memory.append({"clock": w.clock, "how": "packed", "source": "Lind",
                        "text": "a brass metronome, inside my red suitcase."})
