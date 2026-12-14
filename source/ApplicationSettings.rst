Application settings and storage
================================

This proposal separates the Wizard's storage settings from installation
and app settings. The user selects two directories.
The configuration directory contains installation and app definitions.
The database directory contains the SQLite audit database and its
associated files.

The first release supports one user on one computer. Keep both directories
private and local. Do not use a network share or a synchronised folder
for the live database.

First start
-----------

Show the storage dialog before the Wizard opens a database or restores
the workspace.

#. Show separate rows for **Configuration files** and **SQLite databases**.
#. Show the full default path for each directory. Provide a **Browse**
   button for each row so the user can choose another private local path.
#. Check access with the current user's permissions. Check that the Wizard
   can read and save configuration files. Check that it can open the
   database and create its journal and backup files.
#. If a check fails, identify the directory and explain the error.
   Let the user choose another directory. Do not request elevated privileges.
#. Save the choices in a small, private settings record at a fixed location.
   Use Qt user settings for this record. Keep it outside both selected
   directories so that the Wizard can find them at the next start.
#. Open the selected database through the :doc:`AuditTrail` interface.
   Restore the workspace only after the database checks succeed.

If the user cancels, stop setup without saving incomplete settings.
If a saved directory becomes unavailable, offer to locate it again.
Do not silently replace a missing database with an empty one.

Suggested directories
---------------------

Use the operating system to resolve the paths. The examples below show
the defaults for Ubuntu and Windows.

.. list-table::
   :header-rows: 1

   * - Platform
     - Configuration files
     - SQLite databases
   * - Ubuntu
     - ``~/.config/PyAnyWizard/``
     - ``~/.local/share/PyAnyWizard/``
   * - Windows
     - ``%LOCALAPPDATA%\\PyAnyWizard\\Config``
     - ``%LOCALAPPDATA%\\PyAnyWizard\\Data``

On Ubuntu, use ``XDG_CONFIG_HOME`` and ``XDG_DATA_HOME`` when set to valid
absolute paths. On Windows, use the local application data folder.

Keep API tokens, GitHub credentials and workspace layouts private.
Record the operator separately from the PythonAnywhere account.

Transfer a database to another computer
---------------------------------------

SQLite uses the same file format on Ubuntu and Windows. Use the SQLite
backup API to create a consistent copy. Transfer the completed backup.
Do not copy only the main file while the database is open. The write-ahead
log can contain committed changes.

On the destination computer, select the directory that contains the copy.
Check the database identity, schema version and integrity before use.
Review local paths in the app profiles. A path on Ubuntu can be invalid
on Windows. Keep the original path in historical audit records.

See the `XDG directory specification <https://specifications.freedesktop.org/basedir/latest/>`_,
`Windows known folders <https://learn.microsoft.com/en-us/windows/win32/shell/knownfolderid>`_,
`SQLite file portability <https://www.sqlite.org/onefile.html>`_ and
`SQLite backup API <https://www.sqlite.org/backup.html>`_.
