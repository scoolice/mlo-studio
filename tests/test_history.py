"""Undo and redo (snapshots of the whole project)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mlo_studio.history import History  # noqa: E402
from mlo_studio.model import Project, Room  # noqa: E402


class Undo(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.h = History(self.p)

    def edit(self, name):
        self.p.rooms.append(Room(name, 0, 0, 1, 1))
        self.assertTrue(self.h.record(self.p))

    def names(self, p):
        return [r.name for r in p.rooms]

    def test_back_and_forward(self):
        self.edit("a")
        self.edit("b")
        self.assertEqual(self.names(self.h.undo()), ["a"])
        self.assertEqual(self.names(self.h.undo()), [])
        self.assertIsNone(self.h.undo())
        self.assertEqual(self.names(self.h.redo()), ["a"])
        self.assertEqual(self.names(self.h.redo()), ["a", "b"])
        self.assertIsNone(self.h.redo())

    def test_an_edit_after_undo_drops_the_redo(self):
        self.edit("a")
        self.edit("b")
        self.p = self.h.undo()
        self.edit("c")
        self.assertFalse(self.h.can_redo())
        self.assertEqual(self.names(self.h.undo()), ["a"])

    def test_nothing_changed_is_no_step(self):
        self.assertFalse(self.h.record(self.p))
        self.assertFalse(self.h.can_undo())

    def test_unsaved(self):
        self.assertFalse(self.h.dirty)
        self.edit("a")
        self.assertTrue(self.h.dirty)
        self.h.undo()
        self.assertFalse(self.h.dirty)  # back to what was saved
        self.h.redo()
        self.h.mark_saved()
        self.assertFalse(self.h.dirty)
        self.h.reset(self.p, saved=False)  # e.g. an import
        self.assertTrue(self.h.dirty)

    def test_keeps_the_last_steps(self):
        for i in range(History.LIMIT + 20):
            self.edit(f"r{i}")
        steps = 0
        while self.h.undo() is not None:
            steps += 1
        self.assertEqual(steps, History.LIMIT - 1)
        self.assertTrue(self.h.dirty)  # what was saved is gone from the history


if __name__ == "__main__":
    unittest.main()
