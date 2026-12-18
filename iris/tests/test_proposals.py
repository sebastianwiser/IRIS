"""The guarantees IRIS gives every application, shown with a tiny made-up domain."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from iris.proposals import Handler, Proposals


class SetCount(Handler):
    """Test domain: change the count of one item."""
    def prepare(self, db, payload):
        row = db.execute("SELECT count FROM items WHERE id = ?", (payload["id"],)).fetchone()
        if row is None:
            raise ValueError("No such item.")
        return {"id": payload["id"], "before": row["count"], "after": payload["count"]}

    def snapshot(self, db, details):
        return db.execute("SELECT count FROM items WHERE id = ?", (details["id"],)).fetchone()["count"]

    def apply(self, db, details, data):
        if data == "reject":
            raise ValueError("Rejected at confirmation.")
        db.execute("UPDATE items SET count = ? WHERE id = ?", (details["after"], details["id"]))


class ProposalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.db"
        with self.connect() as db:
            db.executescript("CREATE TABLE items (id TEXT PRIMARY KEY, count INTEGER); INSERT INTO items VALUES ('a', 5), ('b', 1);")
        self.proposals = Proposals(self.connect, {"set_count": SetCount()})

    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def count(self, item_id="a"):
        with self.connect() as db:
            return db.execute("SELECT count FROM items WHERE id = ?", (item_id,)).fetchone()[0]

    def status(self, proposal_id):
        with self.connect() as db:
            return db.execute("SELECT status FROM iris_proposals WHERE id = ?", (proposal_id,)).fetchone()[0]

    def test_proposal_changes_nothing_until_confirmed_then_applies_once(self):
        proposal = self.proposals.propose("set_count", {"id": "a", "count": 3})
        self.assertEqual(proposal["status"], "awaiting_confirmation")
        self.assertEqual(self.count(), 5)
        self.assertEqual(self.proposals.confirm(proposal["proposal_id"])["status"], "applied")
        self.assertEqual(self.proposals.confirm(proposal["proposal_id"])["status"], "already_applied")
        self.assertEqual(self.count(), 3)

    def test_changed_state_is_rejected_and_stays_pending(self):
        proposal = self.proposals.propose("set_count", {"id": "a", "count": 3})
        with self.connect() as db:
            db.execute("UPDATE items SET count = 4 WHERE id = 'a'")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.proposals.confirm(proposal["proposal_id"])
        self.assertEqual(self.count(), 4)
        self.assertEqual(self.status(proposal["proposal_id"]), "pending")

    def test_unrelated_change_does_not_block(self):
        proposal = self.proposals.propose("set_count", {"id": "a", "count": 3})
        with self.connect() as db:
            db.execute("UPDATE items SET count = 9 WHERE id = 'b'")
        self.assertEqual(self.proposals.confirm(proposal["proposal_id"])["status"], "applied")

    def test_failed_apply_rolls_back_and_stays_pending(self):
        proposal = self.proposals.propose("set_count", {"id": "a", "count": 3})
        with self.assertRaisesRegex(ValueError, "Rejected"):
            self.proposals.confirm(proposal["proposal_id"], "reject")
        self.assertEqual(self.count(), 5)
        self.assertEqual(self.status(proposal["proposal_id"]), "pending")

    def test_invalid_missing_and_wrong_kind_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "No such item"):
            self.proposals.propose("set_count", {"id": "zzz", "count": 1})
        with self.assertRaisesRegex(ValueError, "not found"):
            self.proposals.confirm("missing")
        proposal = self.proposals.propose("set_count", {"id": "a", "count": 3})
        with self.assertRaisesRegex(ValueError, "not found"):
            self.proposals.confirm(proposal["proposal_id"], kinds={"other_kind"})
        self.assertEqual(self.count(), 5)

    def test_timestamps_are_recorded(self):
        proposal = self.proposals.propose("set_count", {"id": "a", "count": 3})
        self.proposals.confirm(proposal["proposal_id"])
        with self.connect() as db:
            row = db.execute("SELECT created_at, applied_at FROM iris_proposals").fetchone()
        self.assertTrue(row["created_at"] and row["applied_at"])


if __name__ == "__main__":
    unittest.main()
