Audit trail interface
=====================

This proposal defines the Python interface for the SQLite audit trail.
The desktop UI and the script engine use one public class, ``AuditTrail``.
A private class, ``_SchemaManager``, checks the database before the
application restores windows or accepts commands.

The first release uses a private SQLite database for one user on one
computer. A future release can add a service for users on different
computers and operating systems. Keep the public interface independent
of SQLite so that callers can use it with either storage method.
The service design and hosting location remain open decisions.

Example
-------

The operator has confirmed the run in this example. Each write returns
only after the database commits the change. Send the remote command only
after the Wizard records it. The example shows a successful response.
The engine supplies the source bytes in ``main_source`` and ``child_source``.

.. code-block:: python

   from hashlib import sha256

   with AuditTrail.open(path) as audit:
       run = audit.start_run(
           installation="production", app="portal", script="upgrade.paw",
           script_sha256=sha256(main_source).hexdigest(),
           username="Tony", reason="Scheduled upgrade",
           parameters={"release": "v2.4.1"},
       )
       child = audit.add_entry(
           run, "subscript", "checks.paw",
           script_sha256=sha256(child_source).hexdigest(),
       )
       command = audit.add_entry(child, "command", "python manage.py check",
                                 console_id="42", line=7)
       audit.append_output(command, b"System check passed.\r\n")
       audit.log(child, "Application checks complete.")
       audit.finish(command, "success", return_code=0, code_source="console")
       audit.finish(child, "success")
       audit.finish(run, "success")

The audit window loads one level at a time. Use the entry ID to restore
expanded nodes after a restart. Opening the same script twice creates
two separate entries.

.. code-block:: python

   with AuditTrail.open(path) as audit:
       for root in audit.roots(installation="production", app="portal"):
           for entry in audit.children(root.id):
               print(entry.id, entry.kind, entry.label)

       for event in audit.read_log(run, recursive=True):
           print(event.sequence, event.entry_id, event.data)

Public class
------------

The following signatures use Python 3.11 notation. They describe the
contract. They do not implement the database. The application owns the
open instance. A window must not close the shared instance.

.. code-block:: python

   class AuditTrail:
       """Record and read the execution history of the Wizard."""

       @classmethod
       def open(cls, path: Path) -> Self:
           """Create or check the database and return a ready audit trail."""

       def start_run(self, *, installation: str, app: str, script: str,
                     script_sha256: str,
                     username: str, reason: str, parameters: Mapping[str, str],
                     profile: str | None = None) -> int:
           """Save the confirmed run details and return the root ID."""

       def start_session(self, *, installation: str, app: str, username: str,
                         console_id: str, name: str) -> int:
           """Record an interactive session and return the root ID."""

       def add_entry(self, parent_id: int, kind: str, label: str, *,
                     script_sha256: str | None = None,
                     console_id: str | None = None, line: int | None = None,
                     details: Mapping[str, str] | None = None) -> int:
           """Add a child to an active entry and return the new ID."""

       def log(self, entry_id: int, message: str, *, level: str = "info") -> int:
           """Append a message to the entry and return its sequence number."""

       def append_output(self, entry_id: int, data: bytes) -> int:
           """Save terminal bytes in arrival order and return the sequence number."""

       def finish(self, entry_id: int, status: str, *,
                  return_code: int | None = None, code_source: str | None = None,
                  diagnostic: str | None = None) -> None:
           """Record the outcome and end time. Reject a second completion."""

       def get_entry(self, entry_id: int) -> AuditEntry:
           """Return one entry without its children or output."""

       def roots(self, *, installation: str | None = None,
                 app: str | None = None) -> Iterator[AuditEntry]:
           """Yield matching runs and interactive sessions, newest first."""

       def children(self, entry_id: int) -> Iterator[AuditEntry]:
           """Yield immediate children in execution order."""

       def read_log(self, entry_id: int, *, recursive: bool = False,
                    after: int = 0) -> Iterator[AuditEvent]:
           """Yield later events in order. Optionally include descendants."""

       def close(self) -> None:
           """Release database resources. Leave remote sessions unchanged."""

       def __enter__(self) -> Self:
           """Return this open audit trail."""

       def __exit__(self, exc_type, exc_value, traceback) -> None:
           """Close the audit trail and propagate any exception."""

Entries and events
------------------

Use two immutable record types. The database assigns permanent integer
entry IDs. An event has a separate sequence number that increases across
the database. Use this number to order events with the same timestamp.

``AuditEntry``
   Fields are ``id``, ``parent_id``, ``kind``, ``label``, ``installation``,
   ``app``, ``profile``, ``username``, ``reason``, ``parameters``, ``details``,
   ``script_sha256``, ``console_id``, ``line``, ``started_at``, ``ended_at``, ``duration_ms``,
   ``status``, ``return_code``, ``code_source`` and ``diagnostic``.
   Use UTC timestamps. A root has no parent. Children inherit the run
   context. Keep a snapshot of the confirmed repository, tag and commit
   in the run parameters. Store subscript arguments in the child details.

``AuditEvent``
   Fields are ``sequence``, ``entry_id``, ``time``, ``kind``, ``level`` and
   ``data``. A message contains text. Terminal output contains bytes.
   The start and finish events identify the operation and its outcome.
   Record these events in the same transaction as the entry change.

A run or an interactive session is a root. Use child entries for
subscripts, commands, uploads, reloads and error handlers. A command
has one parent even when a script uses an interactive console. Use
the console ID to identify the source session. Keep individual messages
and output chunks out of the navigation tree.

By default, ``read_log`` returns only the selected entry's events.
Use ``recursive=True`` for the complete history of a run. Each call
reads up to the last committed sequence at the start of the query.
For live updates, pass the last sequence received as ``after``.
Exclude that sequence from the next result. Read in bounded batches.
Do not hold a transaction open while the UI waits for more output.

Script identity
---------------

Store ``script_sha256`` on each run and each subscript entry before
execution. Require 64 lowercase hexadecimal digits for these entries.
Raise ``ValueError`` for an invalid digest. Each call has its own entry,
even when repeated calls have the same digest. Other entry types use
``None``.

Show the full digest in the audit details. During a database upgrade,
leave the field null for old entries that have no recorded digest.
Show **Unavailable** for these entries. A later file can contain
different source code.

Write rules and failures
------------------------

* Start each entry with status ``running``. Finish with ``success``,
  ``failed``, ``cancelled`` or ``unknown``. Use ``unknown`` for lost output
  or a command with no verified outcome. Never repeat a remote command
  to repair an audit record.
* Reject a blank manual reason, an invalid status or an invalid parent
  with ``ValueError``. Raise ``KeyError`` for an unknown entry ID.
  Reject writes to a finished entry. Finish all children before the parent.
* Mask secrets before storage. Apply this rule to parameters, commands,
  diagnostics and output. Keep terminal control bytes where possible.
  Mark any redactions in the recording.
* Raise ``AuditWriteError`` if a write fails. Stop further remote actions
  and report any output that could not be saved. Never hold a write
  transaction open during a network request.
* Run database operations on a dedicated worker thread. Create and use
  the SQLite connection on that thread. Return records to the UI.
  Keep database connections and SQL private.

Startup and schema upgrades
---------------------------

Only ``AuditTrail.open(path)`` calls ``_SchemaManager.prepare()``. This
operation returns the previous version, current version and optional
backup path for the startup log. Use a fixed SQLite ``application_id``
to identify this database. Use ``user_version`` for its schema version.
The application release number is independent of the schema version.

.. list-table:: Startup decisions
   :header-rows: 1
   :widths: 35 65

   * - Database state
     - Action
   * - First use with a new path
     - Create the current schema and set both identifiers in one transaction.
   * - Expected database missing
     - Report the missing file. Offer recovery before creating an empty history.
   * - Current version
     - Verify the required tables, columns and indexes. Open without migration.
   * - Known older version
     - Verify the old schema. Back it up and apply the complete upgrade chain.
   * - No version or no application ID
     - Upgrade only a recognised legacy schema. Reject an unknown file.
   * - Newer version, foreign database or corrupt file
     - Stop startup for this database. Preserve the file and report the cause.

Keep one ordered migration for each supported transition, for example
``1 → 2`` and ``2 → 3``. A migration accepts a SQLite connection.
It must not commit, close the connection or execute remote commands.
The schema manager owns the transaction.

#. Obtain exclusive access for the upgrade. If another Wizard instance
   uses the file, report the conflict. Recheck the version under the lock.
#. Verify that all necessary migrations exist before changing any data.
#. Use the SQLite backup API to make a separate backup. Verify the backup
   before the first change. Stop if the backup fails.
#. Enable foreign key checks before the transaction. Use ``BEGIN IMMEDIATE``.
   Apply the migrations in order. Update ``user_version`` after each step
   in the same transaction. Preserve all entry IDs and event sequences.
#. Check the final schema, ``integrity_check`` and ``foreign_key_check``.
   Commit only if all checks pass. Retain the backup.
#. On failure, roll back the entire chain. Raise ``AuditUpgradeError``
   with the database path, failed step and backup path if available.
   Keep the original file and the backup. Do not enable script execution
   or console input until the audit trail is ready.

Verify migration from every supported version. Test a failure in the
middle of a chain, a failed backup, a locked file, an unknown legacy
file and a newer database. Open an upgraded database a second time.
Verify that no migration runs again and that the same tree and output
remain available.

References
----------

See the SQLite documentation for
`database identifiers and checks <https://www.sqlite.org/pragma.html>`_
and `transactions <https://www.sqlite.org/lang_transaction.html>`_.
See the Python documentation for the
`SQLite backup API <https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.backup>`_.
