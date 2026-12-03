"""Undo and redo: snapshots of the whole project.

After each edit the app records the project (as the JSON it saves), so
undo brings back exactly what was there, imported Rockstar XML included,
without every tool needing its own undo.
"""
from __future__ import annotations

import json

from .model import Project


def _snapshot(p: Project) -> str:
    return json.dumps(p.to_dict(), sort_keys=True)


class History:
    LIMIT = 100  # steps kept

    def __init__(self, p: Project):
        self.reset(p)

    def reset(self, p: Project, saved: bool = True) -> None:
        """Start again from this project (just opened, so saved, or not)."""
        self.states = [_snapshot(p)]
        self.pos = 0
        self.saved = 0 if saved else None

    def record(self, p: Project) -> bool:
        """After an edit. False if nothing actually changed."""
        s = _snapshot(p)
        if s == self.states[self.pos]:
            return False
        del self.states[self.pos + 1:]  # an edit after undo drops the redo steps
        if self.saved is not None and self.saved > self.pos:
            self.saved = None
        self.states.append(s)
        if len(self.states) > self.LIMIT:
            self.states.pop(0)
            if self.saved is not None:
                self.saved = self.saved - 1 if self.saved > 0 else None
        self.pos = len(self.states) - 1
        return True

    def can_undo(self) -> bool:
        return self.pos > 0

    def can_redo(self) -> bool:
        return self.pos < len(self.states) - 1

    def undo(self) -> Project | None:
        if not self.can_undo():
            return None
        self.pos -= 1
        return Project.from_dict(json.loads(self.states[self.pos]))

    def redo(self) -> Project | None:
        if not self.can_redo():
            return None
        self.pos += 1
        return Project.from_dict(json.loads(self.states[self.pos]))

    def mark_saved(self) -> None:
        self.saved = self.pos

    @property
    def dirty(self) -> bool:
        """Different from what was last saved."""
        return self.saved != self.pos
