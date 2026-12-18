"""IRIS proposal engine: an agent proposes, a person confirms, the change applies once.

Every IRIS application changes its records the same way. An agent tool calls
`propose`. That validates the change and saves a preview, but writes nothing to
the records. A person reviews the preview, and the app's confirmation endpoint
calls `confirm`.

IRIS owns the workflow: storage, the write transaction, the conflict check,
at-most-once application and timestamps. Each application registers a Handler
for every kind of change. The handler owns the domain rules: what is valid, what
the preview depends on and how to write it.

The conflict rule is the same for every handler. `snapshot` records the state
the preview was based on. If that state is different at confirmation, the change
is rejected and the person asks for a new proposal.
"""
import json
import uuid
from contextlib import closing
from datetime import datetime, timezone

SCHEMA = """CREATE TABLE IF NOT EXISTS iris_proposals (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    details TEXT NOT NULL,
    expected TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    applied_at TEXT
)"""


class Handler:
    """One kind of change in one application. Subclass and implement prepare and apply."""
    conflict_message = "The records changed since this proposal was shown. Ask for a new proposal."

    def prepare(self, db, payload) -> dict:
        """Validate the request and return the details shown to the person. Never write records."""
        raise NotImplementedError

    def snapshot(self, db, details):
        """Return the JSON-serializable state this preview depends on. None means nothing."""
        return None

    def apply(self, db, details, data):
        """Check confirmation-time input, then write. May return updated details."""
        raise NotImplementedError


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _encode(state):
    return json.dumps(state, sort_keys=True, separators=(",", ":"), default=str)


class Proposals:
    """The proposals for one application database.

    `connect` returns a new sqlite3 connection that uses sqlite3.Row rows.
    `handlers` maps each kind of change to its Handler.
    """

    def __init__(self, connect, handlers):
        self.connect = connect
        self.handlers = handlers

    def _open(self):
        db = self.connect()
        db.execute(SCHEMA)
        return db

    def propose(self, kind, payload):
        """Validate and save a preview. Raises ValueError if the domain rejects it."""
        handler = self.handlers[kind]
        with closing(self._open()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            details = handler.prepare(db, payload)
            proposal_id = str(uuid.uuid4())
            db.execute("INSERT INTO iris_proposals (id, kind, details, expected, created_at) VALUES (?,?,?,?,?)",
                       (proposal_id, kind, json.dumps(details), _encode(handler.snapshot(db, details)), _now()))
            return {"proposal_id": proposal_id, **details, "status": "awaiting_confirmation"}

    def confirm(self, proposal_id, data=None, *, kinds=None):
        """Apply a person-confirmed proposal at most once, in one transaction.

        `data` is input collected at confirmation, such as edited receipt lines
        or pickup details. `kinds` limits which proposals this endpoint may apply.
        Any ValueError rolls back the whole change, so the proposal stays pending.
        """
        with closing(self._open()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM iris_proposals WHERE id = ?", (proposal_id,)).fetchone()
            if row is None or (kinds is not None and row["kind"] not in kinds) or row["kind"] not in self.handlers:
                raise ValueError("Proposal not found.")
            details = json.loads(row["details"])
            if row["status"] == "applied":
                return {**details, "status": "already_applied"}
            handler = self.handlers[row["kind"]]
            if _encode(handler.snapshot(db, details)) != row["expected"]:
                raise ValueError(handler.conflict_message)
            details = handler.apply(db, details, data) or details
            db.execute("UPDATE iris_proposals SET status = 'applied', applied_at = ?, details = ? WHERE id = ?",
                       (_now(), json.dumps(details), proposal_id))
            return {**details, "status": "applied"}
