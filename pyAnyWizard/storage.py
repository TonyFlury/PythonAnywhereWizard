"""Manage private desktop storage and check the audit database at startup."""

import sqlite3
import getpass
from datetime import datetime, timezone
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryFile

from PySide6.QtCore import QStandardPaths

DATABASE = "audit.sqlite"
APP_ID = 0x5041575A
SCHEMA = {
    "entries": """id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES entries(id),
        installation TEXT NOT NULL, app TEXT NOT NULL, kind TEXT NOT NULL,
        label TEXT NOT NULL, username TEXT NOT NULL, reason TEXT, parameters TEXT,
        started_at TEXT NOT NULL, ended_at TEXT, status TEXT NOT NULL,
        script_sha256 TEXT, console_id TEXT, diagnostic TEXT""",
    "events": """sequence INTEGER PRIMARY KEY, entry_id INTEGER NOT NULL REFERENCES entries(id),
        time TEXT NOT NULL, kind TEXT NOT NULL, data BLOB NOT NULL""",
}


def defaults():
    """Return the personal configuration and data paths for this platform."""
    return tuple(Path(QStandardPaths.writableLocation(place)) for place in (
        QStandardPaths.AppConfigLocation, QStandardPaths.AppLocalDataLocation))


def check_directory(path, create):
    """Check access to a local directory. Create it only during initial setup."""

    # Never interpret a relative path as a new storage location.
    if not path.is_absolute() or str(path).startswith(("//", "\\\\")):
        raise ValueError("Select an absolute path on a local disk.")

    # A missing saved directory can indicate a disconnected disk.
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryFile(dir=path) as test:
        test.write(b"test")
        test.seek(0)
        test.read()


class AuditTrail:
    """Keep SQLite access separate from the desktop widgets."""

    def __init__(self, path, create=False):
        """Open and verify an audit file. Reject missing or unknown databases."""
        self.path = path

        # Create a private file exclusively to avoid replacing a saved history.
        if create and not path.exists():
            path.touch(mode=0o600, exist_ok=False)
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                for name, fields in SCHEMA.items():
                    db.execute(f"CREATE TABLE {name} ({fields})")
                db.execute("CREATE INDEX children ON entries(parent_id)")
                db.execute("CREATE INDEX history ON events(entry_id, sequence)")
                db.execute(f"PRAGMA application_id={APP_ID}")
                db.execute("PRAGMA user_version=1")

        # Use read/write mode without creation for all subsequent opens.
        with self.connection("rw") as db:
            identity = db.execute("PRAGMA application_id").fetchone()[0]
            version = db.execute("PRAGMA user_version").fetchone()[0]

            # Version 1 is the first schema. No older formats are registered.
            if identity != APP_ID or version != 1:
                raise ValueError(f"Unknown audit database or schema version {version}. "
                                 "Select the original database directory.")
            for name, fields in SCHEMA.items():
                actual = db.execute("SELECT sql FROM sqlite_master WHERE name=?", (name,)).fetchone()

                # Reject incomplete schemas before restoring any windows.
                if not actual or actual[0] != f"CREATE TABLE {name} ({fields})":
                    raise ValueError(f"Unexpected structure in the {name} table.")

            # Stop if the file contains broken pages or invalid parent references.
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok" or db.execute(
                    "PRAGMA foreign_key_check").fetchone():
                raise ValueError("The audit database failed its integrity check.")
            db.execute("BEGIN IMMEDIATE")
            db.rollback()

    def connection(self, mode):
        """Return a connection that closes after the requested operation."""
        db = sqlite3.connect(f"{self.path.as_uri()}?mode={mode}", uri=True, timeout=1)
        db.row_factory = sqlite3.Row
        return closing(db)

    def entries(self, site, app):
        """Return records in creation order. Empty filters include all targets."""
        with self.connection("ro") as db:
            return db.execute(
                "SELECT entries.*, julianday(started_at) AS start_day, "
                "(SELECT data FROM events WHERE entry_id=entries.id AND kind='console_type' "
                "ORDER BY sequence DESC LIMIT 1) AS console_type FROM entries "
                "WHERE (?='' OR installation=?) AND (?='' OR app=?) ORDER BY id",
                (site, site, app, app)).fetchall()

    @staticmethod
    def _save_type(db, entry, session, timestamp):
        """Save the console type with the entry in the current transaction."""
        name = session.get("console_type") or session.get("executable")

        # Leave the type unknown if the server did not identify the program.
        if name:
            db.execute("INSERT INTO events(entry_id,time,kind,data) VALUES(?,?,'console_type',?)",
                       (entry, timestamp, Path(name).name))

    def record_input(self, spec, command, *, verification=False):
        """Save a user command or automatic check before transmission. Return its audit ID."""
        kind = "command"

        # Identify checks before submission so a timeout cannot make one look like user input.
        if verification:
            kind = "verification"
        timestamp = datetime.now(timezone.utc).isoformat()
        identity = (spec["site"], spec["app"], getpass.getuser(), spec["item"])
        with self.connection("rw") as db, db:
            db.execute("BEGIN IMMEDIATE")
            session = db.execute(
                "SELECT id FROM entries WHERE kind='session' AND installation=? AND app=? "
                "AND username=? AND console_id=? AND parameters=?", (*identity, spec["id"])
            ).fetchone()

            # Group the commands from one console pane under one session.
            if session is None:
                details = spec.get("session", {})
                parent = db.execute(
                    "INSERT INTO entries(installation,app,username,console_id,parameters,kind,"
                    "label,started_at,status) VALUES(?,?,?,?,?,'session',?,?,'interactive')",
                    (*identity, spec["id"], f"Console #{spec['item']}", details.get("started") or timestamp)
                ).lastrowid
                self._save_type(db, parent, details, timestamp)
            else:
                parent = session[0]
            return db.execute(
                "INSERT INTO entries(installation,app,username,console_id,parent_id,kind,label,"
                "started_at,status) VALUES(?,?,?,?,?,?,?,?,'unknown')",
                (*identity, parent, kind, command, timestamp)
            ).lastrowid

    def record_response(self, entry, status, output):
        """Save the observed output and delivery status without inferring command success."""
        timestamp = datetime.now(timezone.utc).isoformat()
        with self.connection("rw") as db, db:
            db.execute("UPDATE entries SET status=?, ended_at=? WHERE id=? AND ended_at IS NULL",
                       (status, timestamp, entry))
            db.execute("INSERT INTO events(entry_id,time,kind,data) VALUES(?,?,'output',?)",
                       (entry, timestamp, output))

    def events(self, entry):
        """Return the selected entry's messages and output in sequence."""
        with self.connection("ro") as db:
            return db.execute("SELECT * FROM events WHERE entry_id=? ORDER BY sequence",
                              (entry,)).fetchall()

    def session_event(self, spec, event, replacement=""):
        """Record a session change and close unfinished commands with an unknown result."""
        session = spec["session"]
        timestamp = datetime.now(timezone.utc).isoformat()
        identifier = replacement or spec["item"]
        label = f"Console #{spec['item']} · {event}"

        kind = "recovery"

        # Keep manual termination separate from automatic recovery.
        if event.startswith("termination") or event == "terminated":
            kind = "console"

        # A first allocation has no previous remote ID.
        if not spec["item"]:
            kind = "console"
            label = f"{session['console_type']} · {session['name'] or spec['app']} · {event}"

        # Link the two IDs without changing the ID on earlier commands.
        if replacement:
            label += f" · #{replacement}"
        with self.connection("rw") as db, db:
            db.execute("BEGIN IMMEDIATE")

            # Preserve completed command results when the original session ends.
            if event in ("closed", "terminated"):
                db.execute("UPDATE entries SET ended_at=?,status=CASE WHEN kind IN ('command','verification') "
                           "THEN 'unknown' ELSE 'closed' END WHERE installation=? AND console_id=? "
                           "AND ended_at IS NULL AND kind IN ('command','verification','session')",
                           (timestamp, spec["site"], identifier))
            entry = db.execute("INSERT INTO entries(installation,app,username,console_id,parameters,kind,"
                       "label,started_at,ended_at,status) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (spec["site"], spec["app"], getpass.getuser(), identifier, session["wizard"], kind,
                        label, session["started"], timestamp, event)).lastrowid
            self._save_type(db, entry, session, timestamp)

    def begin_step(self, site, app, kind, label, *, parent=None, reason=None, parameters=None,
                   digest=None, console=None, source=None):
        """Commit a run or step before work starts. Return its new audit ID."""
        with self.connection("rw") as db, db:
            return db.execute(
                "INSERT INTO entries(installation,app,username,kind,label,parent_id,reason,parameters,"
                "script_sha256,console_id,diagnostic,started_at,status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'running')",
                (site, app, getpass.getuser(), kind, label, parent, reason, parameters, digest, console,
                 source, datetime.now(timezone.utc).isoformat())).lastrowid

    def step_parameters(self, entry, values):
        """Save the masked parameters for the specified invocation."""
        with self.connection("rw") as db, db:
            db.execute("UPDATE entries SET parameters=? WHERE id=?", (values, entry))

    def step_output(self, entry, data, kind="output"):
        """Store one output block or message in sequence for an active step."""
        with self.connection("rw") as db, db:
            db.execute("INSERT INTO events(entry_id,time,kind,data) VALUES(?,?,?,?)",
                       (entry, datetime.now(timezone.utc).isoformat(), kind, data))

    def finish_step(self, entry, status, diagnostic=""):
        """Record the end time, status and diagnostic without changing earlier entries."""
        with self.connection("rw") as db, db:
            db.execute("UPDATE entries SET ended_at=?,status=?,diagnostic=trim(coalesce(diagnostic,'')||' '||?) "
                       "WHERE id=? AND ended_at IS NULL",
                       (datetime.now(timezone.utc).isoformat(), status, diagnostic, entry))

    def transcript(self, entry, site, app, *, first=None, last=None):
        """Return recorded output for one target. Limit an activity to its first and last entry IDs."""
        with self.connection("ro") as db:
            return db.execute("""
                WITH RECURSIVE steps(id) AS (
                    SELECT id FROM entries WHERE id=? AND installation=? AND app=?
                    UNION SELECT e.id FROM entries e JOIN steps s ON e.parent_id=s.id
                    WHERE e.installation=? AND e.app=?
                )
                SELECT e.id, e.kind, e.label, e.console_id, e.status, v.data
                FROM steps s JOIN entries e ON s.id=e.id
                LEFT JOIN events v ON v.entry_id=e.id AND v.kind='output'
                WHERE (? IS NULL OR e.id >= ?) AND (? IS NULL OR e.id <= ?)
                ORDER BY e.id, v.sequence
            """, (entry, site, app, site, app, first, first, last, last)).fetchall()
