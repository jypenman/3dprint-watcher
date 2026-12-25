"""Small JSON store of what has been seen and processed."""
from __future__ import annotations

import json
import os

from .config import HOME


class State:
    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(HOME, "state.json")
        self.data = {"baseline_done": False, "seen": {}, "pending": {}, "files": {}, "assess": {},
                     "decisions": {}}
        if os.path.exists(self.path):
            with open(self.path) as f:
                self.data.update(json.load(f))

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.data, f, indent=1, default=str)
        os.replace(tmp, self.path)

    @property
    def files(self) -> dict:
        return self.data["files"]
