"""What happened and why, in order. Each entry includes the hash of the one before
it, so editing or deleting an old entry breaks the chain."""
import hashlib
import json
import threading


def _hash(entry: dict) -> str:
    content = {key: value for key, value in entry.items() if key != "hash"}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


class EventLog:
    def __init__(self, on_event=None):
        self.entries = []
        self._on_event = on_event  # called with each new entry (printing, dashboard pacing)
        self._lock = threading.Lock()  # a human can press Stop while agents are working

    def add(self, kind: str, who: str, what: str, why: str = "") -> None:
        with self._lock:
            entry = {
                "number": len(self.entries) + 1,
                "kind": kind,  # info, good, bad or human
                "who": who,
                "what": what,
                "why": why,
                "previous": self.entries[-1]["hash"] if self.entries else "",
            }
            entry["hash"] = _hash(entry)
            self.entries.append(entry)
        if self._on_event:
            self._on_event(entry)

    def is_intact(self) -> bool:
        previous = ""
        for entry in self.entries:
            if entry["previous"] != previous or entry["hash"] != _hash(entry):
                return False
            previous = entry["hash"]
        return True
