"""Build independent views for the selected installation and application."""

import json
import re
from datetime import datetime
from functools import partial
from itertools import groupby
from operator import itemgetter
from pathlib import Path
from PySide6.QtCore import Qt, QUrl, QRegularExpression, QSaveFile, QIODevice
from PySide6.QtGui import QTextCharFormat, QTextCursor, QDesktopServices, QFontDatabase, QSyntaxHighlighter, QColor
from PySide6.QtWidgets import (
    QMenu, QDialogButtonBox, QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)
from dialogs import Form, explain
from icons import icon_button
from script_library import library_path, script_names
from script_engine import ScriptSyntaxError, validate
from recovery import session_spec
from terminal import ConsoleCache, TerminalView, audit_command, render_transcript


def console_label(row):
    """Return the server name, console type and unique ID."""
    return f"{row.get('name') or 'Console'} · {row.get('executable', '')} #{row.get('id')}"


def session_label(spec):
    """Return the friendly name or server name with the type and remote ID."""
    session = spec.get("session", {})
    return console_label(dict(name=session.get("name") or session.get("server_name"),
                              executable=session.get("console_type") or session.get("executable") or "Unknown",
                              id=spec["item"]))


class ConsoleActionDialog(Form):
    """Identify a single console before a local rename or remote termination."""

    def __init__(self, parent, spec, terminate=False):
        """Show the target and require a separate confirmation to stop a process."""

        # Termination interrupts commands in all panes and the browser.
        if terminate:
            super().__init__("Terminate console?", "This stops the console on PythonAnywhere for all views. "
                             "It can interrupt running commands and discard unsaved work. "
                             "Saved output and audit records remain available.", "Terminate console", parent)
            cancel = self.buttons.button(QDialogButtonBox.Cancel)
            self.submit.setAutoDefault(False)
            cancel.setDefault(True)
            cancel.setFocus()
            explain(cancel, "Leave the remote console running.")
            explain(self.submit, "Stop this server process. Running commands can lose unsaved work.")

        # A rename changes only the local display name.
        else:
            super().__init__("Rename console", "The name applies to all views in this Wizard. "
                             "Clear the field to use the server name.", "Save name", parent)
        for field, value in (("Installation", spec["site"]), ("Application", spec["app"] or "Account"),
                             ("Console", session_label(spec))):
            label = QLabel()
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)
            label.setText(value)
            self.field(field, label, "Check this target before you confirm the action.")

        # The termination dialog must not allow the user to change the target.
        if not terminate:
            self.name = self.field("Friendly name", QLineEdit(), "Enter a local name or clear it for the server name.")
            self.buttons.button(QDialogButtonBox.Cancel).setAutoDefault(False)
            self.submit.setDefault(True)
            self.name.setMaxLength(80)
            self.name.setText(spec["session"].get("name", ""))
            self.name.selectAll()
            self.name.setFocus()


class NewConsoleDialog(Form):
    """Collect start settings and confirm creation for one app."""

    def __init__(self, parent, site, app):
        """Show the target, default profile and controls for each console type."""
        super().__init__("New console", "Check the app and profile. PythonAnywhere needs a browser "
                         "connection to start the new console.", "Create console", parent)
        self.site = site
        self.field("Installation", QLabel(site), "The Wizard uses this account.")
        self.app = self.field("Application", QComboBox(), "Select the app that owns this console.")
        self.app.addItems(parent.sites[site].apps)
        self.app.setCurrentText(app)
        self.app.setEnabled(not app)
        self.profile = self.field("Profile", QLabel(), "Change the default profile in App settings.")
        self.profile.setTextFormat(Qt.PlainText)
        self.profile.setWordWrap(True)
        self.kind = self.field("Console type", QComboBox(), "Select the program to start on the server.")
        for label, executable in (("Bash", "bash"), ("Python 3", "python3"),
                                  ("Django shell", "python3"), ("PostgreSQL", "psql")):
            self.kind.addItem(label, executable)
        self.name = self.field("Friendly name", QLineEdit(), "Leave this field empty to use the server name.")
        self.name.setPlaceholderText("Optional")
        self.name.setMaxLength(80)
        self.database = []
        for label, hint in (("Database host", "Enter the PostgreSQL host from the Databases page."),
                            ("Port", "Enter the port from the Databases page."),
                            ("Database", "Enter the database name."), ("User", "Enter the database user.")):
            self.database.append(self.field(label, QLineEdit(), hint))
        self.kind.currentIndexChanged.connect(self.show_database)
        self.app.currentTextChanged.connect(self.load_profile)
        self.show_database()
        self.load_profile()

    def show_database(self):
        """Show database connection fields only for the PostgreSQL client."""
        for field in self.database:
            self.form.setRowVisible(field, self.kind.currentData() == "psql")
        self.adjustSize()

    def load_profile(self):
        """Display the remote settings that the user will confirm."""
        self.session = None
        try:
            spec = dict(site=self.site, app=self.app.currentText())
            site = self.parent().sites[self.site]
            self.session = session_spec(self.parent().folder, spec, {
                "working_directory": site.directories.get(spec["app"], ""),
                "virtualenv_path": site.environments.get(spec["app"], "")})
            self.profile.setText(" · ".join(filter(None, (self.session["profile"],
                self.session["working_directory"], self.session["environment"], self.session["django"]))))

        # Do not substitute default paths if the selected profile is invalid.
        except (OSError, ValueError, TypeError, AttributeError):
            self.session = None
            self.profile.setText("Cannot read profiles.json. Check the app settings.")

    def apply(self):
        """Validate the target and prepare remote arguments without sending a request."""
        app = self.app.currentText()

        # An installation can have no configured or discovered apps.
        if not app or not self.session:
            raise ValueError("Select an application with a valid profile.")
        name = self.name.text().strip()
        executable = self.kind.currentData()
        arguments = ""

        # The Django shell needs a project directory with manage.py.
        if self.kind.currentText() == "Django shell":

            # A missing directory can select the wrong application.
            if not self.session["working_directory"]:
                raise ValueError("Set the remote project directory in App settings first.")
            arguments = "manage.py shell -i python"

        # Use separate PostgreSQL options. Never store a password or a connection string.
        elif executable == "psql":
            host, port, database, user = [field.text().strip() for field in self.database]

            # Reject options, connection strings and shell syntax in connection fields.
            if not all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", value)
                       for value in (host, database, user)):
                raise ValueError("Enter the database host, database name and user without a password.")

            # A TCP port must be a positive 16-bit integer.
            if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
                raise ValueError("Enter a port from 1 to 65535.")
            arguments = f"-h {host} -p {port} -d {database} -U {user}"
        session = dict(self.session, name=name, app=app, executable=executable, arguments=arguments,
                       console_type=self.kind.currentText(), waiting=True)
        self.spec = dict(site=self.site, app=app, item="", session=session)


class TargetDialog(Form):
    """Choose a target without changing the selection of any open pane."""

    def __init__(self, parent, kind, site="", app=""):
        """Use the tree context when supplied. Otherwise offer all installations."""
        super().__init__(kind, "Choose the target for this window.", "Open window", parent)
        self.kind = kind
        self.site = self.field("Installation", QComboBox(), "Select the account for this window.")
        for name in parent.sites:
            self.site.addItem(name, name)

        # An audit review can include all installations without a remote action.
        if kind == "Audit trail" and not site and len(parent.sites) > 1:
            self.site.addItem("All installations", "")
        self.site.setCurrentText(site)
        self.site.setEnabled(not site)
        self.app = self.field("Application", QComboBox(), "Select an app in this installation.")
        self.item = QComboBox()

        # Script and console views require a resource in addition to the target.
        if kind in ("Scripts", "Console"):
            self.field(kind, self.item, "Select a script, an existing console or New console.")
        self.site.currentIndexChanged.connect(self.populate)
        self.populate()
        self.app.setCurrentText(app)
        self.app.setEnabled(not app)

        # The toolbar can switch apps without changing the installation.
        if kind == "Console":
            self.app.currentTextChanged.connect(self.populate_consoles)
            self.populate_consoles()

    def populate(self):
        """Refresh the lists for the selected account."""
        self.app.clear()

        # Account-wide history must remain accessible without a live connection.
        if self.kind == "Audit trail":
            self.app.addItem("All applications", "")

            # App names can repeat across installations. Keep the combined scope explicit.
            if not self.site.currentData():
                return
        site = self.parent().sites[self.site.currentData()]
        for name in site.apps:
            self.app.addItem(name, name)
        self.item.clear()

        # Use only scripts in the personal library.
        if self.kind == "Scripts":
            for name in script_names(self.parent().library):
                self.item.addItem(name, name)

        # List server consoles by ID so names can repeat.
        if self.kind == "Console":
            self.populate_consoles()

    def populate_consoles(self):
        """Offer existing app consoles and a separate action for creation."""
        self.item.clear()
        for row in self.parent().console_rows(self.site.currentText(), self.app.currentText()):
            self.item.addItem(console_label(row), str(row["id"]))

        # Offline workspaces cannot allocate remote processes.
        if self.parent().online:
            self.item.addItem("New console…", "new")

    def apply(self):
        """Reject missing targets and explain how to populate an empty list."""

        # A command must never use a guessed target.
        if self.app.currentIndex() < 0:
            raise ValueError("No application available. Refresh the installation.")

        # Give a new user a route to the editor.
        if self.kind == "Scripts" and not self.item.count():
            raise ValueError("Use Editor to create or import a .paw file first.")

        # A disconnected server can have an empty inventory.
        if self.kind == "Console" and not self.item.count():
            raise ValueError("No console available. Refresh the installation or open one in the browser.")
        self.target = (self.kind, self.site.currentData(), self.app.currentData(),
                       self.item.currentData() or "")


class Highlight(QSyntaxHighlighter):
    """Highlight common Wizard keywords, strings and comments."""

    def highlightBlock(self, text):
        """Colour matching spans of one source line."""
        for pattern, colour in [(r"[~@]==|![~@]=", "#006859"),
                                (r"\b(if|else|for|in|try|except|raise|Console|input|log|call|reload|upload|download|abort|run|require|extract|capture|installation|app|profile|today|utc|select_release|WizardError)\b", "#006859"),
                                (r""""[^"]*"|'[^']*'""", "#94471a"),
                                (r"#.*", "#586f87")]:
            matches = QRegularExpression(pattern).globalMatch(text)

            # Stop after the last span in the current line.
            while matches.hasNext():
                match = matches.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), QColor(colour))


def button(layout, label, help_text, slot):
    """Add an action to a panel and return its button."""
    control = icon_button(label, help_text)
    control.clicked.connect(slot)
    layout.addWidget(control)
    return control


def text_area(help_text):
    """Return a read-only text area with a fixed width font."""
    area = explain(QPlainTextEdit(), help_text)
    area.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
    area.setReadOnly(True)
    return area


def write_script(path, data):
    """Write script bytes to a local path. Raise OSError if the update fails."""
    file = QSaveFile(str(path))

    # A failed write must not replace the original file.
    if not file.open(QIODevice.WriteOnly) or file.write(data) != len(data) or not file.commit():
        raise OSError(file.errorString())


def export_copy(parent, name, data):
    """Ask for a destination. Return the saved path or None on cancellation."""
    suggested = Path(name).name or "script.paw"

    # Give an unnamed or edited script the standard extension in the file dialog.
    if not suggested.endswith(".paw"):
        suggested += ".paw"
    choice = QFileDialog.getSaveFileName(parent, "Export script", suggested, "Scripts (*.paw)")[0]

    # The native dialog confirms replacement. Cancel must leave all files unchanged.
    if not choice:
        return None
    path = Path(choice)
    write_script(path, data)
    return path


class ExportDialog(Form):
    """Select a saved script or an open editor and export a local copy."""

    def __init__(self, parent):
        """List each editor separately and include the saved library versions."""
        super().__init__("Export script", "Select a script to copy. An editor copy includes unsaved changes.",
                         "Choose destination…", parent)
        self.source = self.field("Script", QComboBox(), "Select an editor or a saved library file.")
        self.sources = []
        for dock, _ in parent.windows.values():
            editor = dock.widget()

            # Only script editors contain editable script text.
            if isinstance(editor, Editor):
                self.sources.append(editor)
                name = editor.name.text().strip() or "Untitled"
                self.source.addItem(f"Editor {len(self.sources)} · {name}")
        for name in script_names(parent.library):
            self.sources.append(Path(name))
            self.source.addItem(f"Library · {name}")

        # Explain how to enable export in a new workspace.
        if not self.sources:
            message = "Open a script editor or import a script first."
            self.error.setText(message)
            self.error.show()
            self.submit.setEnabled(False)
            explain(self.submit, message)

    def apply(self):
        """Export the selected version. Keep the selector open on failure."""
        source = self.sources[self.source.currentIndex()]

        # Preserve the original bytes of a saved file, including line endings.
        if isinstance(source, Path):
            name = source.name
            data = library_path(self.parent().library, source.as_posix()).read_bytes()
            data.decode("utf-8")

        # An editor can contain a newer version than the library.
        else:
            name = source.name.text()
            data = source.script_bytes()
        path = export_copy(self, name, data)

        # Show a confirmation only after a successful write.
        if path:
            self.parent().statusBar().showMessage(f"Exported {path.name}", 6000)


class Editor(QWidget):
    """Edit local scripts without executing their contents."""

    def __init__(self, host, spec):
        """Open an existing library file or a blank editor."""
        super().__init__()
        self.host = host
        self.spec = spec
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.original = None
        self.name = explain(QLineEdit(spec["item"]), "Enter a relative path such as Deploy/check.paw. Save creates missing folders.")
        self.name.setPlaceholderText("Script name.paw")
        row.addWidget(self.name)
        button(row, "Import…", "Read a UTF-8 script into this editor.", self.load)
        button(row, "Export…", "Save a copy outside the library.", self.export)
        self.source = text_area("Edit a Python-style script. Use Check syntax before saving.")
        self.source.setReadOnly(False)
        self.highlighter = Highlight(self.source.document())
        layout.addWidget(self.source)
        self.note = QLabel("Python-style .paw script")
        self.note.setTextFormat(Qt.PlainText)
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        row = QHBoxLayout()
        layout.addLayout(row)
        button(row, "Check syntax", "Check the script and move the cursor to the first reported error. This check does not run the script.", self.check)
        button(row, "Save script", "Save the file in the local library.", self.save)
        self.help_button = button(row, "Script language help",
                                  "Open the local scripting language guide in your browser.",
                                  partial(host.full_help, topic="PythonScripts"))

        # Restore only a library file. Never read arbitrary paths from workspace state.
        if spec["item"]:
            self.read(library_path(host.library, spec["item"]), spec["item"])

    def read(self, path, name):
        """Read a script and set its library path. Return False for read errors."""
        try:
            data = path.read_bytes()
            self.source.setPlainText(data.decode("utf-8"))
            self.original = (self.source.toPlainText(), data)
            self.name.setText(name)
            self.source.document().setModified(False)
            return True

        # Leave the current text intact when the import fails.
        except (OSError, UnicodeError) as error:
            self.note.setText(str(error))
            return False

    def discard(self):
        """Return True when it is safe to replace the current editor text."""

        # Let the user cancel before losing edits.
        if self.source.document().isModified():
            return QMessageBox.question(self, "Unsaved script", "Discard unsaved changes?",
                                        QMessageBox.Yes | QMessageBox.Cancel,
                                        QMessageBox.Cancel) == QMessageBox.Yes
        return True

    def load(self):
        """Select a script and open it after checking for unsaved changes."""
        name = self.choose_file(self)

        # Cancelling the file dialog must preserve the buffer.
        if name and self.discard():
            parent, slash, _ = self.name.text().rpartition("/")
            self.import_file(name, parent + slash)

    @staticmethod
    def choose_file(parent):
        """Return the selected script path or an empty string on cancellation."""
        return QFileDialog.getOpenFileName(parent, "Import script", "", "Scripts (*.paw)")[0]

    def import_file(self, name, prefix=""):
        """Read a script and mark the imported copy as unsaved."""

        # Keep the current editor state when the file cannot be read.
        if self.read(Path(name), prefix + Path(name).name):
            self.source.document().setModified(True)

    def check(self, checked=False, *, draft=False):
        """Check the script or a Python draft. Focus the source at the first reported error."""
        try:
            validate(self.name.text() or "Script", self.source.toPlainText(), draft=draft)

        # Both Python and Wizard errors carry the position of the invalid statement.
        except ScriptSyntaxError as error:
            document = self.source.document()
            block = document.findBlockByNumber(min(error.line, document.blockCount()) - 1)
            prefix = block.text()[:error.column - 1]

            # Qt counts UTF-16 code units. A character outside the basic plane uses two units.
            offset = len(prefix.encode("utf-16-le")) // 2
            cursor = QTextCursor(block)
            cursor.setPosition(block.position() + offset)
            self.note.setText(f"Line {block.blockNumber() + 1}, column {len(prefix) + 1} · {error.message}")
            self.source.setTextCursor(cursor)
            self.source.setFocus()
            self.source.centerCursor()
            return False
        self.note.setText("Script syntax passed. No commands were sent.")
        return True

    def script_bytes(self):
        """Return the original bytes for unchanged text or encode the edits as UTF-8."""
        text = self.source.toPlainText()

        # Qt normalises line endings when it displays an imported script.
        if self.original and self.original[0] == text:
            return self.original[1]
        return text.encode("utf-8")

    def write(self, path):
        """Save the script and return True on success. Show file errors in the editor."""
        try:
            write_script(path, self.script_bytes())

        # Keep the editor open so the user can correct the path.
        except OSError as error:
            self.note.setText(str(error))
            return False
        self.note.setText(f"Saved {path.name}")
        return True

    def export(self):
        """Save a copy without changing the editor file or its modification state."""
        try:
            path = export_copy(self, self.name.text(), self.script_bytes())

            # Keep the current message when the user cancels.
            if path:
                self.note.setText(f"Exported {path.name}")

        # Preserve the buffer when the destination is unavailable.
        except OSError as error:
            self.note.setText(str(error))

    def save(self):
        """Save a valid script to the library after overwrite confirmation."""
        name = self.name.text().strip()

        try:
            path = library_path(self.host.library, name)

        # Keep the draft available when the path is invalid.
        except (ValueError, OSError) as error:
            self.note.setText(str(error))
            return

        # Keep syntax errors out of the script library.
        if not self.check(draft=True):
            return

        # Confirm any replacement, including a save under an existing name.
        if path.exists() and QMessageBox.question(
                self, "Save script", f"Replace {name}?", QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel) != QMessageBox.Yes:
            return

        try:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)

        # A file in the parent path can block folder creation.
        except OSError as error:
            self.note.setText(str(error))
            return

        # Restore this file on the next launch only after a successful save.
        if self.write(path):
            self.spec["item"] = name
            self.source.document().setModified(False)
            self.name.setText(name)
            self.parentWidget().setWindowTitle("Editor  /  " + name)
            self.host.refresh_navigation(name)


def audit_records(rows):
    """Return user activity and omit automatic console checks from the tree and playback."""
    visible = []
    for row in rows:

        # New checks have their own type. Script console checks use the setup type.
        if row["kind"] in ("verification", "setup"):
            continue

        # Earlier interactive checks were stored as commands with a verification result.
        if row["kind"] == "command":

            # These statuses come from the automatic console check only.
            if row["status"] in ("verified", "setup failed"):
                continue

            # An interrupted check can lack a result. Require the generated marker and its token.
            if row["status"] == "unknown" and re.search(
                    r"(?:printf 'PAW:%s\\n' [a-f0-9]{32}$|^print\('PAW:' \+ '[a-f0-9]{32}' if )",
                    row["label"]):
                continue
        visible.append(row)
    return visible


class RunOutput(QWidget):
    """Replay the selected audit subtree without sending commands to the server."""

    def __init__(self, host, spec):
        """Read the saved target and monitor the current run until it ends."""
        super().__init__()
        self.host = host
        self.spec = spec
        self.last = None
        layout = QVBoxLayout(self)
        self.state = QLabel()
        layout.addWidget(self.state)
        self.screen = explain(TerminalView(), "Read recorded commands and responses. This screen cannot send input.")
        layout.addWidget(self.screen)
        host.runner.changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        """Render committed output in execution order and identify incomplete steps."""
        spec = self.spec
        rows = audit_records(self.host.audit.transcript(int(spec["item"]), spec["site"], spec["app"]))

        # A missing run must not fall back to another target.
        if not rows:
            self.state.setText("Audit entry unavailable.")
            return
        current = (len(rows), rows[-1]["id"], rows[-1]["status"], rows[0]["status"])

        # Avoid interrupting the user when another run changes.
        if current == self.last:
            return
        self.last = current
        self.state.setText(f"Read only · Audit #{rows[0]['id']} · {rows[0]['status']}")
        lines = []
        previous = None
        for row in rows:

            # Multiple output messages share one command heading.
            if previous != row["id"]:
                label = row["label"]

                # A saved command can include terminal edits from an earlier session.
                if row["kind"] == "command":
                    label = audit_command(label)

                # Include the original console ID across replacement sessions.
                if row["console_id"]:
                    label = f"#{row['console_id']}  {label}"
                lines.append("\r\n" + label + "\r\n")
                previous = row["id"]
            data = row["data"] or ""

            # Terminal recordings can include non-UTF-8 bytes.
            if isinstance(data, bytes):
                data = data.decode(errors="replace")
            lines.append(data)

            # Never present an interrupted capture as a complete response.
            if row["status"] == "unknown":
                lines.append("\r\n[Incomplete response]\r\n")
        self.screen.reset_stream()
        self.screen.append_stream("".join(lines), "")


class AuditView(QWidget):
    """Display a tree of stored executions with details for each node."""

    def __init__(self, host, spec):
        """Read the selected history and restore its expanded entries."""
        super().__init__()
        self.audit = host.audit
        self.spec = spec
        layout = QVBoxLayout(self)
        self.tree = explain(QTreeWidget(), "Select an entry to see its details and output.")
        self.tree.setHeaderLabels(["Execution", "Status", "Started"])
        self.tree.setColumnWidth(0, 260)
        layout.addWidget(self.tree, 3)
        self.output = text_area("Read the recorded details. Playback cannot send commands.")
        layout.addWidget(self.output, 2)
        self.toggle = explain(QCheckBox("Execution details"), "Show or hide the operator, times and console ID.")
        self.details = text_area("Read the saved execution details for the selected command or session.")
        self.toggle.toggled.connect(self.details.setVisible)
        self.toggle.hide()
        self.details.hide()
        layout.addWidget(self.toggle)
        layout.addWidget(self.details, 1)
        self.host = host
        self.tree.itemSelectionChanged.connect(self.show_entry)
        self.tree.itemActivated.connect(self.playback)
        self.tree.setToolTip("Select an activity to read its commands. Expand it to inspect one command. Double-click a script to replay its output.")
        self.tree.setWhatsThis(self.tree.toolTip())
        self.load()
        host.runner.changed.connect(self.refresh)

    def playback(self, item):
        """Open a read-only transcript for a script or subscript."""
        row = item.data(0, Qt.UserRole)

        # Group headings contain no execution record.
        if row and row["kind"] in ("script", "subscript"):
            self.host.open_view("Run output", row["installation"], row["app"], str(row["id"]))

    def refresh(self):
        """Preserve tree choices when a script updates the audit trail."""
        selected = self.tree.currentItem()
        key = None
        for identity, item in self.nodes.items():

            # Match the record by stable ID instead of the display label.
            if item is selected:
                key = identity
                break
        self.remember()
        self.tree.clear()
        self.load()

        # Restore details only for an entry that still belongs to this view.
        if key in self.nodes:
            self.tree.setCurrentItem(self.nodes[key])

    def load(self):
        """Build the tree from committed entries for this target."""
        host, spec = self.host, self.spec
        self.nodes = {}
        self.expanded = set(spec.get("expanded", []))
        rows = audit_records(self.audit.entries(spec["site"], spec["app"]))
        targets = {}

        # Include configured apps before their first execution.
        for name, site in host.sites.items():

            # Ignore installations outside the selected scope.
            if spec["site"] and name != spec["site"]:
                continue
            apps = site.apps

            # An app selection limits the tree to that app.
            if spec["app"]:
                apps = [spec["app"]]
            targets[name] = {app: [] for app in apps}

        # Keep historical targets even after removal from the installation list.
        for row in rows:
            targets.setdefault(row["installation"], {}).setdefault(row["app"], []).append(row)
        for name, apps in sorted(targets.items()):
            root = self.tree.invisibleRootItem()

            # The window title identifies a single installation.
            if len(targets) > 1:
                root = self.group(root, [name], name)
            for app, records in sorted(apps.items()):
                parent = root

                # Show one branch per app when the target includes more than one app.
                if len(apps) > 1:
                    parent = self.group(root, [name, app], app or "Account")
                self.add_records(host, parent, [name, app], records)
        self.output.setPlaceholderText("Select an audit entry to inspect its output.")

        # Keep the empty branches visible when there are no executions.
        if not rows:
            self.output.setPlaceholderText("No executions recorded for this target.")

    def group(self, parent, path, label):
        """Add a group with a stable key and restore its expansion state."""
        key = json.dumps(path)
        node = QTreeWidgetItem(parent, [label])
        self.nodes[key] = node
        node.setExpanded("expanded" not in self.spec or key in self.expanded)
        return node

    @staticmethod
    def program(name):
        """Return a common display name for equivalent console programs."""
        name = Path(str(name)).name
        aliases = {"bash": "Bash", "psql": "PostgreSQL", "postgres": "PostgreSQL",
                   "postgresql": "PostgreSQL", "django": "Django shell", "django shell": "Django shell"}

        # Python versions use the same type in the tree.
        if name.lower().startswith("python"):
            return "Python"
        return aliases.get(name.lower(), name or "Unknown")

    @staticmethod
    def saved_program(host, site, identifier):
        """Look up an older session by account and remote ID without a server request."""
        target = host.sites.get(site)

        # An installation can be absent from the current configuration.
        if not target:
            return ""
        cache = ConsoleCache(host.audit.path.parent, target, identifier)
        try:
            session = json.loads(host.settings.value("sessions/" + cache.path.stem, "{}"))
            return session.get("console_type") or session.get("executable") or ""

        # A damaged setting must not block access to the audit records.
        except (ValueError, TypeError, AttributeError):
            return ""

    @staticmethod
    def console_actions(records):
        """Pair console requests with their outcomes. Keep all unmatched records for review."""
        outcomes = {"creation created": "Created", "terminated": "Terminated",
                    "termination failed": "Failed", "termination uncertain": "Uncertain"}
        rows = []
        pending = {}
        for record in records:
            status = record["status"]
            requested = status in ("creation requested", "termination requested")

            # Other operations keep their own status and position in the audit tree.
            if record["kind"] != "console" or not (requested or status in outcomes):
                rows.append(record)
                continue
            row = dict(record)
            identifier = row["console_id"]
            key = (row["installation"], row["app"], row["username"], row["parameters"], row["started_at"])

            # A creation request has no remote ID until the server replies.
            if status.startswith("creation"):
                name = row["label"].partition(" · " + status)[0]
                row["console_type"] = row["console_type"] or name.partition(" · ")[0]
                row["label"] = "Create console · " + name
                row["operation"] = "Creation"

                # Show the new remote ID on a confirmed creation.
                if identifier:
                    row["label"] += f" · #{identifier}"

            # The same Wizard console can have several remote IDs after recovery.
            else:
                key += (identifier,)
                row["operation"] = "Termination"
                row["label"] = f"Terminate console #{identifier}"
            row["requested"] = None
            row["confirmed"] = None

            # The event time is the end time of the original record. The start can precede submission.
            if requested:
                row["requested"] = row["ended_at"] or row["started_at"]
                row["started_at"] = row["requested"]
                row["ended_at"] = None
                row["status"] = "Unconfirmed"

                # A termination retry must keep its own result even if an earlier request has no reply.
                if row["parameters"] or identifier:
                    pending[key] = row
                rows.append(row)
                continue
            row["confirmed"] = row["ended_at"]
            row["status"] = outcomes[status]
            request = pending.pop(key, None)

            # Keep the request ID and position so the selection survives a refresh.
            if request:
                request.update(status=row["status"], label=row["label"], console_id=identifier,
                               confirmed=row["confirmed"], ended_at=row["ended_at"])

            # An outcome can survive without its request in older records.
            else:
                rows.append(row)
        return rows

    def add_records(self, host, parent, path, records):
        """Group one app's records. Keep child entries in execution order."""
        records = self.console_actions(records)
        nodes = {}
        types = {}
        sessions = {}

        # Create all nodes first so a parent can follow its children in the database.
        for row in records:
            label = row["label"]

            # Show the submitted command without the saved editing keys.
            if row["kind"] == "command":
                label = audit_command(label)
            node = QTreeWidgetItem([label, row["status"], row["started_at"]])
            node.setData(0, Qt.UserRole, dict(row))
            nodes[row["id"]] = self.nodes[row["id"]] = node
            identifier = row["console_id"]

            # Commands and scripts do not identify the type of an interactive session.
            if row["kind"] not in ("session", "console", "recovery"):
                continue
            name = row["console_type"]

            # A creation request has no remote ID. Keep each request separate.
            if not identifier:
                types[row["id"]] = self.program(name or "")

            # Prefer recorded data over local settings from an older session.
            elif name or identifier not in types:
                types[identifier] = self.program(name or self.saved_program(host, path[0], identifier))

            # Attach changes of state to the session that received the commands.
            if identifier and row["kind"] == "session":
                sessions[identifier] = node
        groups = {}
        for row in records:
            node = nodes[row["id"]]
            ancestor = nodes.get(row["parent_id"])
            identifier = row["console_id"]

            # A script command keeps its script parent even when it has a console ID.
            if ancestor is None and row["kind"] in ("console", "recovery"):
                ancestor = sessions.get(identifier)

            # Only top-level executions need a category and a date sort.
            if ancestor is not None:
                ancestor.addChild(node)
                continue
            category = "Scripts"

            # A session without a known program must stay separate from scripts.
            if row["kind"] in ("session", "console", "recovery"):
                category = types[identifier or row["id"]]
            groups.setdefault(category, []).append((row["start_day"] or 0, row["id"]))
        for category in sorted(groups, key=self.category_order):
            branch = self.group(parent, path + [category], category)

            # Show the latest start first. Use the record ID to resolve equal times.
            for _, key in sorted(groups[category], reverse=True):
                branch.addChild(nodes[key])

        for session in sessions.values():
            self.group_commands(session)

        # Restore child states after Qt attaches the branches to the tree.
        for key, node in nodes.items():
            node.setExpanded(key in self.expanded)

    @staticmethod
    def consecutive(previous, current):
        """Allow about 15 minutes of idle time between commands. Round to the nearest minute."""
        try:
            start = datetime.fromisoformat(current["started_at"])
            end = datetime.fromisoformat(previous["ended_at"])
            seconds = (start - end).total_seconds()
            return seconds >= 0 and round(seconds / 60) <= 15

        # If the times are missing or incompatible, keep the commands separate.
        except (TypeError, ValueError):
            return False

    def group_commands(self, session):
        """Group adjacent commands in one session. Keep single commands directly accessible."""
        children = session.takeChildren()
        index = 0

        # Each pass consumes one activity or one separate event.
        while index < len(children):
            first = children[index].data(0, Qt.UserRole)
            end = index + 1
            last = first

            # A session event or an idle interval ends the current activity.
            while last["kind"] == "command" and end < len(children):
                next_row = children[end].data(0, Qt.UserRole)

                # Never move an event into a command transcript.
                if next_row["kind"] != "command" or not self.consecutive(last, next_row):
                    break
                last = next_row
                end += 1

            # A group adds a useful level only when it contains several commands.
            if end > index + 1:
                key = f"activity:{first['id']}"
                label = f"Activity · {end - index} commands"
                group = QTreeWidgetItem(session, [label, "", first["started_at"]])
                group.addChildren(children[index:end])
                data = dict(session.data(0, Qt.UserRole), kind="activity", label=label,
                            started_at=first["started_at"], ended_at=last["ended_at"],
                            first=first["id"], last=last["id"], parameters=None, status="Activity")
                group.setData(0, Qt.UserRole, data)
                self.nodes[key] = group
                group.setExpanded(key in self.expanded)

            # Keep isolated commands and session events in their original order.
            else:
                session.addChild(children[index])
            index = end

    @staticmethod
    def category_order(name):
        """Put Scripts first and sort console types by name."""
        return name != "Scripts", name.casefold()

    @staticmethod
    def command_text(record, chunks, program):
        """Return one prompt, the command, its response and any failure warning."""
        command = audit_command(record["label"])
        status = record["status"]
        prompt = {"Bash": "$ ", "Python": ">>> ", "Django shell": ">>> ",
                  "PostgreSQL": "=> "}.get(program, "> ")
        data = bytearray()
        for chunk in chunks:
            value = chunk["data"]

            # Older interactive records contain text. Recorded byte segments can split a character.
            if isinstance(value, str):
                value = value.encode()
            data.extend(value or b"")
        output = data.decode(errors="replace").replace("\r\n", "\n")

        # Native console snapshots can include one command echo and a final prompt.
        # Script results and Bash recordings can contain genuine output equal to the command.
        if status.startswith("sent") or (status == "unknown" and isinstance(chunks[0]["data"], str)):
            parts = output.split("\n", command.count("\n") + 1)
            echo = "\n".join(parts[:command.count("\n") + 1])
            plain = audit_command(echo)

            # Remove only an exact leading echo. Preserve repeated lines in the response.
            if command and plain in (command, prompt + command, ">>> " + command, "$ " + command, "=> " + command):
                output = output[len(echo) + 1:]
            last = output.rsplit("\n", 1)[-1]

            # The next command gets its own prompt in the transcript.
            if re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", last) in (">>> ", "$ ", "=> "):
                output = output[:-len(last)]

        # Interpret edits in a partial echo even when its first characters are missing.
        # Leave colour sequences in ordinary output for the transcript renderer.
        if re.search(r"[\x08\x7f\r]", output):
            parts = output.split("\n")
            for index, line in enumerate(parts):

                # A line with editing keys must show its final text only.
                if re.search(r"[\x08\x7f\r]", line):
                    parts[index] = audit_command(line)
            output = "\n".join(parts)
        lines = [prompt + command]

        # Keep the original indentation and blank lines inside the response.
        if output:
            lines.append(output.removesuffix("\n"))

        # Delivery does not confirm that all output arrived.
        if status == "unknown" or "incomplete" in status or output.startswith(("Sent. Cannot read", "Sent. No new")):
            lines.append("[Incomplete response]")

        # A failed command can have an empty response.
        elif status == "failed":
            lines.append("[Command failed]")

        # Show the nonzero Bash exit code even if the command returned no text.
        elif status.startswith("exit ") and status != "exit 0":
            lines.append(f"[Command failed · {status}]")

        # A running script can have a partial response.
        elif status == "running":
            lines.append("[Running]")
        return "\n".join(lines)

    def show_commands(self, node, row):
        """Show one command or all commands of the selected session in audit order."""
        session = node

        # Interactive commands inherit the recorded console type from the parent session.
        if row["kind"] in ("command", "activity"):
            session = node.parent()

            # A grouped command has an extra parent between the command and the session.
            if (session.data(0, Qt.UserRole) or {}).get("kind") == "activity":
                session = session.parent()
        program = ""
        parent = session.data(0, Qt.UserRole)

        # The category includes the saved console type for older sessions.
        if parent and parent["kind"] == "session":
            program = session.parent().text(0)

        # Script commands can identify their interpreter in the saved diagnostic.
        elif (row["diagnostic"] or "").strip():
            program = self.program(row["diagnostic"].partition(" · ")[0].strip().rpartition(" ")[2])
        rows = self.audit.transcript(row["id"], row["installation"], row["app"],
                                     first=row.get("first"), last=row.get("last"))
        commands = []
        for _, group in groupby(audit_records(rows), key=itemgetter("id")):
            chunks = list(group)
            record = chunks[0]

            # Session events and setup details do not form part of the command transcript.
            if record["kind"] == "command":
                commands.append(self.command_text(record, chunks, program))
        self.output.setObjectName("terminal")
        self.output.style().polish(self.output)
        render_transcript(self.output, "\n\x1b[0m".join(commands) or "No commands recorded.")
        self.toggle.show()

    def show_entry(self):
        """Show recorded entry fields and messages as plain text."""
        node = self.tree.currentItem()
        self.output.clear()

        # Qt keeps the last character format after clear(). Restore the default colours for metadata.
        self.output.setCurrentCharFormat(QTextCharFormat())
        self.output.setObjectName("")
        self.output.style().polish(self.output)
        self.details.clear()
        self.toggle.setChecked(False)
        self.toggle.hide()

        # Clear the previous details if the selection disappears.
        if node is None:
            return
        row = node.data(0, Qt.UserRole)

        # Group headings have no database entry.
        if row is None:
            message = f"{node.text(0)} · Entries: {node.childCount()}"

            # Explain why an empty app has no branches to open.
            if not node.childCount():
                message = "No executions recorded for this target."
            self.output.setPlainText(message)
            return

        # Keep both event times available on one console action.
        if "requested" in row:
            outcome = "Confirmed"

            # A failed or uncertain request has a result time but no confirmation.
            if row["status"] in ("Failed", "Uncertain"):
                outcome = row["status"]
            lines = [row["label"], f"User: {row['username']}",
                     f"Requested: {row['requested'] or 'Unavailable'}",
                     f"{outcome}: {row['confirmed'] or 'Unavailable'}"]

            # A missing confirmation does not establish that the request failed.
            if row["status"] == "Unconfirmed":
                lines.append(f"{row['operation']} unconfirmed. Check the server before you try again.")
            self.output.setPlainText("\n".join(lines))
            return
        lines = [row["label"], f"{row['username']}  ·  {row['started_at']}  ·  {row['status']}", ""]

        # Derive duration from the recorded times without changing older database formats.
        if row["ended_at"]:
            try:
                elapsed = datetime.fromisoformat(row["ended_at"]) - datetime.fromisoformat(row["started_at"])
                lines.append(f"Duration: {elapsed}")

            # Some older entries contain a time without a date.
            except (ValueError, TypeError):
                pass
        for key in ("reason", "parameters", "script_sha256", "console_id", "diagnostic"):

            # Omit fields that do not apply to this operation.
            if row[key] is not None:
                lines.append(f"{key.replace('_', ' ').capitalize()}: {row[key]}")

        # Keep the transcript separate from metadata for both current and historical records.
        if row["kind"] in ("session", "activity", "command"):
            self.details.setPlainText("\n".join(lines[1:]))
            self.show_commands(node, row)
            return
        for event in self.audit.events(row["id"]):
            data = event["data"]

            # SQLite stores terminal output as bytes and messages as text.
            if isinstance(data, bytes):
                data = data.decode(errors="replace")
            lines.append(f"{event['time']}  {data}")
        self.output.setPlainText("\n".join(lines))

    def remember(self):
        """Save each expanded record ID in the dock settings."""
        expanded = []
        for key, node in self.nodes.items():

            # Remember independent branch states, even below collapsed parents.
            if node.isExpanded():
                expanded.append(key)
        self.spec["expanded"] = expanded


class AccountView(QWidget):
    """Present account data, interactive consoles and script previews."""

    def __init__(self, host, spec):
        """Create a view bound to one site, application and resource."""
        super().__init__()
        self.spec = spec
        self.site = host.sites[spec["site"]]
        layout = QVBoxLayout(self)
        self.state = QLabel()
        self.state.setWordWrap(True)
        self.state.setTextFormat(Qt.PlainText)
        layout.addWidget(self.state)
        kind = spec["kind"]

        # Only remote console output contains terminal control sequences.
        if kind == "Console":
            self.archive = QScrollArea()
            self.archive.setWidgetResizable(True)
            self.archive.setMaximumHeight(270)
            self.archive.hide()
            layout.addWidget(self.archive)
            self.output = explain(TerminalView(), "Read the terminal screen without sending input.")
        else:
            self.output = text_area("Review the selected resource. This view cannot change the server.")
        layout.addWidget(self.output)

        # Allow script inspection without arbitrary execution of local code.
        if kind == "Scripts":
            self.state.setTextFormat(Qt.PlainText)
            self.state.setText("Review the script before you run it.")
            name = spec["item"]
            self.reviewed = None
            try:
                self.reviewed = library_path(host.library, name).read_bytes()
                self.output.setPlainText(self.reviewed.decode("utf-8-sig"))

            # Keep a missing script visible as a failed restoration.
            except (OSError, ValueError) as error:
                self.output.setPlainText(str(error))
            self.monitor = text_area("Read the run output. Closing the window does not stop the script.")
            self.monitor.hide()
            layout.addWidget(self.monitor)
            row = QHBoxLayout()
            layout.addLayout(row)
            button(row, "Edit", "Open a separate editor.", partial(self.edit_script, host))
            self.run_button = button(row, "Run script", "Enter a reason and confirm the reviewed script. "
                                     "Wait for any active run to finish.", partial(host.runner.start, self))
            return

        # Retain the original console ID when the account list changes.
        if kind == "Console":
            self.cache = ConsoleCache(host.audit.path.parent, self.site, spec["item"])
            self.live = False
            row = QHBoxLayout()
            layout.addLayout(row)
            self.command = self.output.command
            explain(self.output, "Review saved output. Select Read latest output to connect when online.")
            self.output.setAccessibleName("Console command and output")
            self.web = None
            self.host = host
            self.manage = icon_button("Manage", "Rename this console locally or stop it on the server.")
            row.addWidget(self.manage)
            menu = QMenu(self.manage)
            menu.setToolTipsVisible(True)
            self.manage.setMenu(menu)
            self.manage.setFixedWidth(54)
            self.manage.setStyleSheet("padding-right: 20px")
            self.rename = host.action(menu, "Rename console…", "Set a local display name for all views.",
                                      partial(host.rename_console, self))
            self.terminate = host.action(menu, "Terminate console…",
                                        "Stop this console on the server. Running commands can lose unsaved work.",
                                        partial(host.terminate_console, self))
            row.addStretch()
            self.missing = False
            self.browser = button(row, "Open PythonAnywhere", "Open the console in the embedded browser "
                                  "to start it. For a missing console, open the account console list.",
                                  partial(host.open_browser, self))
            self.browser.hide()
            self.replace = button(row, "Replace console…", "Request a new process with the saved profile.",
                                  partial(host.request_replacement, self))
            self.replace.hide()
            self.restore_history()
            self.command.returnPressed.connect(partial(host.submit_command, self))
            self.read = button(row, "Read latest output", "Refresh the screen without sending input.",
                               partial(host.read_console, self))
            self.notice = ""
            try:

                # Show saved output while the server request is pending.
                if self.cache.restore(self.output):
                    self.notice = "Saved output"

            # An unreadable cache must not prevent an online refresh.
            except (ValueError, OSError):
                self.notice = "Cannot restore saved output"

            # Do not offer a network operation in an offline workspace.
            if not host.online:
                self.read.setEnabled(False)
                explain(self.read, "Restart without --offline to read new output.")
                self.notice = "Offline · " + (self.notice or "No saved output")
            self.output.setPlaceholderText("No output available.")
        self.update_data()

    def edit_script(self, host):
        """Open the current library path, including a change after a move."""
        host.open_view("Editor", item=self.spec["item"])

    def restore_history(self):
        """Build separate read-only sections for all earlier IDs in this window."""
        history = self.spec.get("session", {}).get("history", [])
        self.archive.setVisible(bool(history))
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 2, 2, 2)
        for session in history:
            self.add_history(layout, session)
        self.archive.setWidget(content)

    def add_history(self, layout, session):
        """Add a searchable terminal and retain the expansion state for this pane."""
        identifier = session["id"]
        heading = f"History — Read only · #{identifier} · {session['started']} to {session['ended']}"
        toggle = explain(QPushButton(heading), "Show or hide saved output for this session.")
        toggle.setCheckable(True)
        layout.addWidget(toggle)
        body = QWidget()
        group = QVBoxLayout(body)
        row = QHBoxLayout()
        group.addLayout(row)
        search = explain(QLineEdit(), "Enter text to find in this session.")
        search.setPlaceholderText("Find in history")
        row.addWidget(search)
        screen = explain(TerminalView(), "Select and copy saved output. Input is disabled.")
        screen.setStyleSheet("QPlainTextEdit#terminal {background:#3d4854}")
        screen.setMinimumHeight(130)
        group.addWidget(screen)
        try:
            ConsoleCache(self.cache.path.parent.parent, self.site, identifier).restore(screen)

        # A missing recording must not block access to the current console.
        except (ValueError, OSError):
            screen.setPlaceholderText("Cannot read the saved session.")

        def find_next():
            """Find the next match and continue from the start after the last match."""

            # Start again when the rest of the document has no match.
            if not screen.find(search.text()):
                screen.moveCursor(QTextCursor.Start)
                screen.find(search.text())

        button(row, "Find next", "Select the next match in the saved output.", find_next)
        search.returnPressed.connect(find_next)
        layout.addWidget(body)
        states = self.spec.setdefault("expanded_sessions", {})

        def show_history(visible):
            """Save the user's selection and change only this section."""
            states[identifier] = visible
            body.setVisible(visible)

        toggle.toggled.connect(show_history)
        toggle.setChecked(states.get(identifier, False))
        body.setVisible(toggle.isChecked())

    def open_consoles(self):
        """Open the console or account page. Return True if the desktop accepts the URL."""
        account = self.site.account
        url = QUrl(f"https://{account.host}/user/{account.username}/consoles/")

        # Only a missing console needs the account list in a separate browser.
        if not self.missing:
            return bool(self.host.browsers.open(self.site, self.spec["item"], self))

        # Supply the address if the desktop has no browser.
        if not QDesktopServices.openUrl(url):
            self.notice = f"Open {url.toString()} in your browser. Then select Read latest output."
            self.update_data()
            return False
        return True

    def update_data(self):
        """Refresh account information without changing the selected target."""
        kind = self.spec["kind"]

        # A server inventory update must not replace progress in a script window.
        if kind == "Scripts":
            return
        self.state.setText(self.site.status)

        # Keep the console snapshot until another read succeeds.
        if kind == "Console":
            mode = "Read only"

            # Saved output cannot establish that a remote session is ready.
            if self.live:
                mode = "Interactive"

            # Keep saved text separate from the output of any new console.
            elif self.missing:
                mode = "History — Read only"
            ready = self.live and self.read.isEnabled()

            # The API can return an old prompt while the browser still needs a login.
            if self.web and not self.web.stream.ready.is_set():
                ready = False
                mode = "Waiting for browser output"

            # A script can occupy a visible browser without accepting manual input.
            if str(self.cache.path) in self.host.runner.reserved:
                ready = False
                mode = "Script running"
            self.command.setEnabled(self.live)
            self.command.setReadOnly(not ready)

            # The live browser displays its own cursor. Show saved output only without a browser.
            if not self.web:
                self.output.paint_screen()
            self.state.setText(f"{mode} · #{self.spec['item']}")
            for console in self.site.consoles:

                # Display the server type and name only for this session.
                if str(console["id"]) == self.spec["item"]:
                    self.state.setText(f"{mode} · {console_label(console)}")

            session = self.spec.get("session", {})
            label = self.state.text()

            # A saved label must also identify an offline or terminated console.
            if session:
                label = f"{mode} · {session_label(self.spec)}"

            # Keep the profile visible when the remote ID changes.
            if session:
                label += " · Profile " + session["profile"]

            # A new process cannot restore variables, transactions or running jobs.
            if session.get("history"):
                label += " · Started " + session["started"]

                # Show the reset warning only after the setup check succeeds.
                if self.live:
                    label = "Live · " + label + " · Profile verified. Previous runtime state lost."
            self.state.setText(label + " · " + self.notice)
            return

        # CPU figures belong to the account, not an individual app.
        if kind == "Statistics":
            cpu = self.site.cpu
            lines = ["Account usage", "", f"CPU used (s)    {cpu.get('daily_cpu_total_usage_seconds', 'Unavailable')}",
                     f"CPU limit (s)   {cpu.get('daily_cpu_limit_seconds', 'Unavailable')}",
                     f"Next reset      {cpu.get('next_reset_time', 'Unavailable')}", "Disk usage      Unavailable"]

        # Display the scheduled tasks without altering them.
        elif kind == "Scheduled tasks":
            lines = ["Scheduled tasks", ""]
            for task in self.site.tasks:
                lines.append(f"#{task.get('id')} · {task.get('description')} · {task.get('interval')} "
                             f"{task.get('hour')}:{task.get('minute')} · enabled={task.get('enabled')}")
                lines.append(str(task.get("command", "")))

        # Installation details must never include the API token.
        else:
            lines = [self.site.name, self.site.account.host, self.site.account.username,
                     "GitHub  " + self.site.repository, "", "Web apps", *self.site.apps]
        self.output.setPlainText("\n".join(lines))


def read_profiles(folder):
    """Return the local app profiles. Reject invalid files before an update."""
    path = folder / "profiles.json"

    # The first app can exist before the user saves a profile.
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))

    # Do not replace data that the Wizard cannot read as site and app mappings.
    if not isinstance(data, dict) or not all(isinstance(site, dict) for site in data.values()):
        raise ValueError("Check the structure of profiles.json.")
    return data


def write_profiles(folder, data):
    """Save app profiles together. Raise OSError if the file cannot be replaced."""
    output = QSaveFile(str(folder / "profiles.json"))
    raw = json.dumps(data, indent=2).encode()

    # Preserve the previous file if the update fails.
    if not output.open(QIODevice.WriteOnly) or output.write(raw) != len(raw) or not output.commit():
        raise OSError(output.errorString())


class AddAppDialog(Form):
    """Register an app locally for one installation."""

    def __init__(self, parent):
        """Offer the configured installations and an app name or domain."""
        super().__init__("Add app", "Add an app to the local installation tree. "
                         "This does not create a web app on PythonAnywhere.", "Add app", parent)
        self.site = self.field("Installation", QComboBox(), "Choose the account for this app.")
        self.site.addItems(parent.sites)
        current = parent.tree.currentItem()

        # Use the installation of the selected app or installation as the initial choice.
        if current:
            self.site.setCurrentText((current.parent() or current).text(0))
        self.name = self.field("Web app", QLineEdit(), "Enter the app name or domain for this installation.")

    def apply(self):
        """Write a new app without changing existing profiles or credentials."""
        host = self.parent()
        site = host.sites[self.site.currentText()]
        name = self.name.text().strip()

        # Reject empty names and duplicate entries before updating the tree.
        if not name or not name.isprintable() or name in site.apps:
            raise ValueError("Enter a new app name or domain for this installation.")
        data = read_profiles(host.folder)
        data.setdefault(site.name, {}).setdefault(name, {})
        write_profiles(host.folder, data)
        site.apps.append(name)
        host.populate()
        host.tree.topLevelItem(self.site.currentIndex()).setExpanded(True)


class ProfileView(QWidget):
    """Edit local profile settings for one app without changing a live console."""

    def __init__(self, host, spec):
        """Load independent app profiles from the user's configuration folder."""
        super().__init__()
        self.path = host.folder / "profiles.json"
        self.site = spec["site"]
        self.app = spec["app"]
        data = self.read()
        profiles = data.get(self.site, {}).get(self.app, {})
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.name = explain(QComboBox(), "Choose a profile or type a new profile name.")
        self.name.setEditable(True)
        names = list(profiles)

        # The default selector is metadata, not a profile.
        if "_default" in names:
            names.remove("_default")
        self.name.addItems(names)
        self.name.setCurrentText(profiles.get("_default", "main"))
        form.addRow("Profile", self.name)
        self.fields = {}
        for title in ("Local directory", "Remote directory", "Virtual environment", "Django settings"):
            control = explain(QLineEdit(), f"Set {title.lower()} for this app profile.")
            self.fields[title] = control
            form.addRow(title, control)
        self.message = QLabel("These settings apply to this app only.")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        button(layout, "Save as default", "Save this profile and select it as the default.", self.save)
        layout.addStretch()
        self.name.activated.connect(self.populate)
        self.populate()

    def read(self):
        """Return all profiles. Preserve an unreadable file for recovery."""

        return read_profiles(self.path.parent)

    def populate(self):
        """Show the stored values for the selected profile."""
        values = self.read().get(self.site, {}).get(self.app, {}).get(self.name.currentText(), {})
        for name, control in self.fields.items():
            control.setText(values.get(name, ""))

    def save(self):
        """Save the selected profile without replacing other app settings."""
        name = self.name.currentText().strip()

        # Reserve the default selector for the profile name.
        if not name or name == "_default":
            self.message.setText("Enter a valid profile name.")
            return
        try:
            data = self.read()
            profiles = data.setdefault(self.site, {}).setdefault(self.app, {})
            profiles[name] = {key: field.text() for key, field in self.fields.items()}
            profiles["_default"] = name
            write_profiles(self.path.parent, data)

            # Add new profiles once so the user can switch between them.
            if self.name.findText(name) < 0:
                self.name.addItem(name)
            self.message.setText("Saved the default profile.")

        # Do not replace invalid data with a new configuration.
        except (OSError, ValueError) as error:
            self.message.setText(str(error))


class LogView(QWidget):
    """Inspect local copies of server logs for errors and warnings."""

    def __init__(self, host, spec):
        """Provide local file selection and a list of matching lines."""
        super().__init__()
        layout = QVBoxLayout(self)
        button(layout, "Open log files…", "Select local copies of access, server or error logs.", self.load)
        self.summary = QLabel("Select a local log file to inspect it.")
        layout.addWidget(self.summary)
        self.findings = explain(QTreeWidget(), "Select a finding to see the full log line.")
        self.findings.setHeaderLabels(["File", "Line", "Message"])
        layout.addWidget(self.findings)
        self.output = text_area("Read the original log entry.")
        layout.addWidget(self.output)
        self.findings.itemSelectionChanged.connect(self.details)

    def load(self):
        """Scan selected text files and report any unreadable files."""
        files = QFileDialog.getOpenFileNames(self, "Open log files")[0]

        # Preserve the previous results when the file chooser closes.
        if not files:
            return
        self.findings.clear()
        self.output.clear()
        failed = []
        pattern = re.compile(r"(error\b|exception\b|warning\b|traceback|fatal\b|\s[45]\d\d\s)", re.I)
        for path in files:
            try:
                with Path(path).open(encoding="utf-8", errors="replace") as stream:
                    for number, line in enumerate(stream, 1):

                        # Leave ordinary access records out of the issue list.
                        if pattern.search(line):
                            QTreeWidgetItem(self.findings, [Path(path).name, str(number), line.rstrip()])

            # Continue with other files after a read failure.
            except OSError:
                failed.append(Path(path).name)
        self.summary.setText(f"{self.findings.topLevelItemCount()} matching lines · "
                             f"{len(failed)} file errors")

    def details(self):
        """Show the full text of the selected line."""
        items = self.findings.selectedItems()

        # The selection is empty when a new search starts.
        if items:
            self.output.setPlainText(items[0].text(2))
