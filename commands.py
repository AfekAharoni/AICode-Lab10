"""What the person (the detective) can do while the world runs."""

from world import MAP, norm_place, pretty

HELP = """commands:
  look                 what is here         go <place>          walk next door (go concourse, go p1)
  say <words>          speak to the room    ask <name> <question>  question someone here
  greet <name>         make someone here stop for a moment
  take <item>          pick up              drop <item>         put down
  announce <words>     use the PA (office only)
  inspect <name>       open someone's panel close               close it
  view world|me        everything / only what you perceive
  map   pause   speed <seconds per turn>   help   quit"""


def handle(w, line, ui=None):
    """Run one command line. Returns False to quit."""
    line = line.strip()
    if not line:
        return True
    cmd, _, rest = line.partition(" ")
    cmd, rest = cmd.lower(), rest.strip()
    me = w.people[w.PERSON]
    result, ok = "", True

    if cmd in ("quit", "exit", "q"):
        w.record("person", w.PERSON, "The detective leaves the station (the run stops).", command=line)
        return False
    elif cmd in ("help", "?"):
        for ln in HELP.splitlines():
            w.reply(ln)
        return True
    elif cmd == "map":
        for place, info in MAP.items():
            w.reply(f"{place:14} -> {', '.join(info['exits'])}")
        return True
    elif cmd == "look":
        result = describe(w, me.location)
        for ln in result:
            w.reply(ln)
        w.record("person", w.PERSON, f"The detective looks around the {me.location}.", feed=False,
                 command=line, accepted=True, result=result)
        return True
    elif cmd == "go":
        ok, result = w.move(w.PERSON, rest) if rest else (False, "go where?")
        if ok:
            result += " - " + describe(w, me.location)[1]
    elif cmd == "say":
        if rest:
            w.say(w.PERSON, rest)
            result = "you speak"
        else:
            ok, result = False, "say what?"
    elif cmd == "ask":
        name, _, question = rest.partition(" ")
        target = w.find(name) if name else None
        if not target or target.name == w.PERSON:
            ok, result = False, f"no one called {name or '?'} here"
        elif target.location != me.location:
            ok, result = False, f"{target.name} is not here (they are in the {pretty(target.location)})"
        elif not question:
            ok, result = False, f"ask {target.name} what?"
        elif target.kind == "agent":  # hearing the question wakes it; the answer comes when it has thought
            w.say(w.PERSON, question, to=[target.name])
            result = f"{target.name} thinks about it"
        else:
            ans = target.answer(w, w.PERSON, question)
            w.say(w.PERSON, question, to=[target.name])
            w.say(target.name, ans, to=[w.PERSON])
            result = f"{target.name} answers"
    elif cmd == "greet":  # they stop for a few turns, so they don't walk off while you type
        target = w.find(rest) if rest else None
        if not target or target.name == w.PERSON or target.location != me.location:
            ok, result = False, f"no one called {rest or '?'} here"
        else:
            target.wait = max(target.wait, 5)
            result = f"you catch {target.name}'s eye"
    elif cmd == "take":
        ok, result = w.take(w.PERSON, rest)
    elif cmd == "drop":
        ok, result = w.drop(w.PERSON, rest)
    elif cmd == "announce":
        if me.location != "office":
            ok, result = False, "the PA microphone is in the office"
        elif not rest:
            ok, result = False, "announce what?"
        else:
            w.announce(w.PERSON, rest)
            result = "your voice booms through the station"
    elif cmd == "inspect" and ui:
        target = w.find(rest)
        if target:
            ui.inspecting = target.name
            result = f"inspecting {target.name}"
        else:
            ok, result = False, f"no one called {rest}"
    elif cmd == "close" and ui:
        ui.inspecting = None
        return True
    elif cmd == "view" and ui and rest in ("world", "me"):
        ui.view = rest
        return True
    elif cmd == "pause" and ui:
        ui.paused = not ui.paused
        w.reply("paused" if ui.paused else "running")
        return True
    elif cmd == "speed" and ui:
        try:
            ui.tick_seconds = max(0.2, float(rest))
            w.reply(f"one turn every {ui.tick_seconds:g}s")
        except ValueError:
            w.reply("speed <seconds>")
        return True
    else:
        ok, result = False, f"unknown command '{cmd}' (type help)"

    w.reply(result if ok else f"can't: {result}")
    verdict = "" if ok else f" (refused: {result})"
    w.record("person", w.PERSON, f"The detective tries '{line}'{verdict}.", feed=False,
             command=line, accepted=ok, result=result)
    return True


def describe(w, place):
    lines = [f"{pretty(place)}: {MAP[place]['desc']}"]
    others = [f"{p.name} ({p.role})" for p in w.here(place, exclude=(w.PERSON,))]
    lines.append("here: " + (", ".join(others) if others else "nobody"))
    items = w.items_at(place)
    if items:
        lines.append("on the floor: " + ", ".join(items))
    held = w.held_by(w.PERSON)
    if held:
        lines.append("you hold: " + ", ".join(held))
    tr = w.train_at(place)
    if tr:
        lines.append(f"the {tr['id']} is standing at the platform")
    lines.append("exits: " + ", ".join(MAP[place]["exits"]) + "   (type them with _ or a space)")
    return lines
