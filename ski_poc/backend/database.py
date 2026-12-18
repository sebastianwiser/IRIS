"""Small SQLite repository shared by the internal web app, its agent and the public MCP.

Only this file contains SQL. The rest of the app calls these functions, which
makes a later database replacement more straightforward.
"""
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from iris.proposals import Handler, Proposals
from . import config


def open_connection():
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(config.DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


@contextmanager
def connect():
    connection = open_connection()
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def initialize():
    with connect() as db:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS skis (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('lost', 'found')),
                item_type TEXT NOT NULL DEFAULT 'ski' CHECK(item_type IN ('ski', 'snowboard', 'poles')),
                finder_name TEXT, finder_phone TEXT, finder_email TEXT, lift_ticket TEXT,
                revision INTEGER NOT NULL DEFAULT 1
            );
            -- Append-only custody history. Rows are never updated or deleted, so a
            -- pickup stays on record even if the ski is later marked lost again.
            CREATE TABLE IF NOT EXISTS ski_events (
                id INTEGER PRIMARY KEY, ski_id TEXT NOT NULL, at TEXT NOT NULL,
                event TEXT NOT NULL, details TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ski_events_by_ski ON ski_events(ski_id, id);
        ''')
        # Databases created before timestamps existed gain the columns in place.
        columns = {row['name'] for row in db.execute('PRAGMA table_info(skis)')}
        for column in ('created_at', 'updated_at', 'released_at'):
            if column not in columns:
                db.execute(f'ALTER TABLE skis ADD COLUMN {column} TEXT')
        # Records from before snowboards and poles were tracked are skis.
        if 'item_type' not in columns:
            db.execute("ALTER TABLE skis ADD COLUMN item_type TEXT NOT NULL DEFAULT 'ski' "
                       "CHECK(item_type IN ('ski', 'snowboard', 'poles'))")


PUBLIC_FIELDS = 'id, item_type, name, description, status, revision, created_at, released_at'


def list_public():
    """Ski records without pickup contact fields."""
    with connect() as db:
        return [dict(row) for row in db.execute(
            f'SELECT {PUBLIC_FIELDS} FROM skis ORDER BY name COLLATE NOCASE')]


def list_private():
    """Everything, including who picked each ski up. Internal staff and their agent only."""
    with connect() as db:
        return [dict(row) for row in db.execute('SELECT * FROM skis ORDER BY name COLLATE NOCASE')]


def list_lost_for_public():
    """What the public MCP may show: skis currently held as lost. No IDs, pickups or contacts."""
    with connect() as db:
        return [dict(row) for row in db.execute(
            "SELECT item_type, name, description, created_at AS logged_at FROM skis WHERE status='lost' "
            'ORDER BY created_at DESC')]


def history(ski_id):
    """Full custody history, including past pickups. Internal staff and their agent only."""
    with connect() as db:
        return [{**dict(row), 'details': json.loads(row['details'])} for row in db.execute(
            'SELECT at, event, details FROM ski_events WHERE ski_id=? ORDER BY id', (ski_id,))]


def log_event(db, ski_id, event, details):
    db.execute('INSERT INTO ski_events (ski_id, at, event, details) VALUES (?,?,?,?)',
               (ski_id, now(), event, json.dumps(details)))


def add_initial(items):
    """Save a reviewed batch atomically; each pair is a separate record."""
    with connect() as db:
        for item in items:
            insert(db, item)


def insert(db, item):
    # Intake means the desk is now holding the item, so every new record is lost.
    # Pickups happen later, only through a confirmed handoff with pickup details.
    ski_id, stamp = str(uuid.uuid4()), now()
    db.execute('''INSERT INTO skis (id,item_type,name,description,status,created_at,updated_at)
                  VALUES (?,?,?,?,'lost',?,?)''',
               (ski_id, item['item_type'], item['name'], item['description'], stamp, stamp))
    log_event(db, ski_id, 'created', {'item_type': item['item_type'], 'name': item['name'],
                                      'description': item['description'], 'status': 'lost', 'pickup': None})


# Agent changes go through the IRIS proposal engine. These handlers hold the ski
# rules: what a valid change is, what its preview depends on and how to write it.

class SkiHandler(Handler):
    conflict_message = 'This item changed since the proposal. Ask the agent to propose it again.'

    def preview(self, db, operation, ski_id, changes):
        before = db.execute('SELECT id,item_type,name,description,status,revision FROM skis WHERE id=?', (ski_id,)).fetchone() if ski_id else None
        after = {**(dict(before) if before else {}), **changes}
        return {'operation': operation, 'ski_id': ski_id, 'changes': changes,
                'before': dict(before) if before else None, 'after': after,
                'requires_finder': changes.get('status') == 'found'}

    @staticmethod
    def require_finder(details, finder):
        if details['changes'].get('status') == 'found' and not finder:
            raise ValueError('Pickup details are required when marking an item picked up.')


class AddSki(SkiHandler):
    """A new record (ski, snowboard or poles), always logged as lost. It cannot conflict."""
    def prepare(self, db, payload):
        changes = {**payload['changes'], 'status': 'lost'}
        details = self.preview(db, 'add', None, changes)
        if not all(details['after'].get(k) for k in ('item_type', 'name', 'description')):
            raise ValueError('A new item needs a type, name and description.')
        return details

    def apply(self, db, details, finder):
        insert(db, details['changes'])


class UpdateSki(SkiHandler):
    """Change one ski. It depends on that ski's revision, so any later edit blocks it."""
    def prepare(self, db, payload):
        if not payload['changes']:
            raise ValueError('Provide at least one field to change.')
        details = self.preview(db, 'update', payload['ski_id'], payload['changes'])
        if details['before'] is None:
            raise ValueError('Item not found. Read the inventory and use an existing ID.')
        return details

    def snapshot(self, db, details):
        row = db.execute('SELECT revision FROM skis WHERE id=?', (details['ski_id'],)).fetchone()
        return row['revision'] if row else None

    def apply(self, db, details, finder):
        self.require_finder(details, finder)
        changes = details['changes']
        current = db.execute('SELECT * FROM skis WHERE id=?', (details['ski_id'],)).fetchone()
        new = dict(current)
        new.update(changes, updated_at=now())
        pickup = None
        if changes.get('status') == 'found':
            pickup = finder
            new.update(finder_name=finder['full_name'], finder_phone=finder['phone'],
                       finder_email=finder['email'], lift_ticket=finder['lift_ticket'], released_at=new['updated_at'])
        elif changes.get('status') == 'lost' and current['status'] == 'found':
            # The current record clears; the earlier pickup stays in ski_events.
            new.update(finder_name=None, finder_phone=None, finder_email=None, lift_ticket=None, released_at=None)
        db.execute('''UPDATE skis SET item_type=?,name=?,description=?,status=?,finder_name=?,finder_phone=?,finder_email=?,
                      lift_ticket=?,updated_at=?,released_at=?,revision=revision+1 WHERE id=?''',
                   (new['item_type'], new['name'], new['description'], new['status'], new['finder_name'], new['finder_phone'],
                    new['finder_email'], new['lift_ticket'], new['updated_at'], new['released_at'], new['id']))
        if pickup:
            event = 'pickup_corrected' if current['status'] == 'found' else 'released'
        elif changes.get('status') == 'lost' and current['status'] == 'found':
            event = 'returned_to_lost'
        else:
            event = 'updated'
        log_event(db, new['id'], event, {
            'before': {k: current[k] for k in ('item_type', 'name', 'description', 'status')},
            'after': {k: new[k] for k in ('item_type', 'name', 'description', 'status')}, 'pickup': pickup})


# Proposal details hold only public ski fields. Pickup details arrive at confirmation
# and are written to the ski record and its history, never to the proposal.
proposals = Proposals(open_connection, {'add': AddSki(), 'update': UpdateSki()})


def make_proposal(operation, ski_id, changes):
    """Validate and save a preview. Nothing changes until a person confirms."""
    return proposals.propose(operation, {'ski_id': ski_id, 'changes': changes})


def confirm_proposal(proposal_id, finder):
    """Apply a confirmed proposal once, with pickup details collected in the form."""
    result = proposals.confirm(proposal_id, finder)
    return {'status': result['status']}
