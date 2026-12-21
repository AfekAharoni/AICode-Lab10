"""JSON Lines run log: one file per run in logs/, one object per line, flushed as it goes."""

import json
import os
from datetime import datetime


class RunLog:
    def __init__(self, log_dir="logs"):
        os.makedirs(log_dir, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d-%H-%M-%S")
        self.path = os.path.join(log_dir, f"run-{stamp}.jsonl")
        n = 1
        while os.path.exists(self.path):  # two runs in the same second keep separate files
            self.path = os.path.join(log_dir, f"run-{stamp}-{n}.jsonl")
            n += 1
        self._f = open(self.path, "a", encoding="utf-8", buffering=1)

    def write(self, *, turn, clock, kind, who, text, **fields):
        entry = {
            "time": datetime.now().strftime("%H:%M:%S"),
            "turn": turn,
            "clock": clock,
            "kind": kind,
            "who": who,
            "text": text,
        }
        entry.update(fields)
        self._f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self._f.flush()
        return entry

    def close(self):
        self._f.close()
