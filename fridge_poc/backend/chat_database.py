"""Local conversations. A turn is a completed question and answer, saved together."""
import sqlite3
import json
from contextlib import closing, contextmanager

from backend.config import PROJECT_DIR

DB_PATH = PROJECT_DIR / "data" / "chat.db"


@contextmanager
def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB_PATH)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                revision INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS turns (
                id INTEGER PRIMARY KEY,
                chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                question TEXT NOT NULL,
                answer TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS turns_by_chat ON turns(chat_id, id);
        """)
        # Existing chats remain readable. Old turns have no captured activity.
        columns = {row["name"] for row in db.execute("PRAGMA table_info(turns)")}
        if "activity" not in columns:
            db.execute("ALTER TABLE turns ADD COLUMN activity TEXT")
        yield db


def list_chats():
    # Derive the title so clearing messages also clears the question in the sidebar.
    with connect() as db:
        return [dict(row) for row in db.execute("""
            SELECT id, updated_at,
                (SELECT substr(question, 1, 80) FROM turns
                 WHERE chat_id = chats.id ORDER BY id LIMIT 1) AS title
            FROM chats ORDER BY updated_at DESC, id DESC
        """)]


def get_chat(chat_id):
    with connect() as db:
        db.execute("BEGIN")
        chat = db.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
        if chat is None:
            return None
        rows = db.execute("SELECT question, answer, activity FROM turns WHERE chat_id = ? ORDER BY id", (chat_id,))
        return {**dict(chat), "turns": [
            {"question": row["question"], "answer": row["answer"],
             "activity": json.loads(row["activity"]) if row["activity"] else None}
            for row in rows
        ]}


def save_turn(chat_id, revision, question, answer, activity=None):
    with connect() as db:
        if chat_id is None:
            chat_id = db.execute("INSERT INTO chats DEFAULT VALUES").lastrowid
        # Don't resurrect messages if the user cleared or deleted a chat while waiting.
        changed = db.execute("""
            UPDATE chats SET revision = revision + 1, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND revision = ?
        """, (chat_id, revision))
        if not changed.rowcount:
            return None
        db.execute("INSERT INTO turns(chat_id, question, answer, activity) VALUES (?, ?, ?, ?)",
                   (chat_id, question, answer, json.dumps(activity) if activity is not None else None))
        return chat_id


def clear_chat(chat_id):
    with connect() as db:
        changed = db.execute("""
            UPDATE chats SET revision = revision + 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?
        """, (chat_id,))
        db.execute("DELETE FROM turns WHERE chat_id = ?", (chat_id,))
        return bool(changed.rowcount)


def delete_chat(chat_id):
    with connect() as db:
        return bool(db.execute("DELETE FROM chats WHERE id = ?", (chat_id,)).rowcount)
