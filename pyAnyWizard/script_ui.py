"""Collect desktop approvals and run Wizard scripts outside the Qt display thread."""

import json
import sqlite3
from threading import Event
from types import SimpleNamespace

from PySide6.QtCore import QTimer, QObject, QRunnable, QThreadPool, Qt, Signal, Slot
from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QLabel, QLineEdit, QPlainTextEdit

from dialogs import Form, explain
from recovery import session_spec
from script_engine import Cancelled, Engine, Program, StopRun, WizardError
from script_service import ScriptService
from terminal import ConsoleCache


class RunPrompt(Form):
    """Collect one reason, parameter or choice for a fixed target."""

    def __init__(self, host, target, kind, details):
        """Describe the request. Use password entry for a secret."""
        title = {"reason": "Reason for this run", "choice": "Script selection"}.get(kind, "Script input")
        super().__init__(title, target, "Continue", host)
        self.kind = kind
        self.details = details
        prompt = QLabel()
        prompt.setTextFormat(Qt.PlainText)
        prompt.setWordWrap(True)
        prompt.setText(details["prompt"])
        self.form.addRow(prompt)

        # A console or release selection must come from the supplied list.
        if kind == "choice":
            self.value = self.field("Selection", QComboBox(), "Select one item for this run.")
            self.value.addItems(details["choices"])
        else:
            label = {"reason": "Reason"}.get(kind, "Value")
            self.value = self.field(label, QLineEdit(), "Enter a value or cancel the run.")
            self.value.setText(str(details.get("default") or ""))

            # Do not expose a secret parameter on the screen.
            if details.get("secret"):
                self.value.setEchoMode(QLineEdit.Password)
        self.value.setFocus()

    def apply(self):
        """Return the selected value. Reject a blank reason or missing input."""

        # Keep the display label separate from the remote identifier.
        if self.kind == "choice":
            self.answer = self.details["choices"][self.value.currentText()]
        else:
            self.answer = self.value.text()

        # A blank answer cannot authorise a run.
        if not self.answer.strip():
            raise ValueError("Enter a value or select Cancel.")


class RunConfirmation(Form):
    """Require an explicit decision on the exact script snapshot and target."""

    def __init__(self, host, target, details):
        """Display all known inputs as literal text. Make Cancel the default."""
        super().__init__("Run script?", "Check the target and reason. Commands can change files, "
                         "databases and the live web app. Run only scripts that you trust.", "Run script", host)
        summary = QPlainTextEdit()
        summary.setReadOnly(True)
        summary.setMinimumHeight(190)
        summary.setPlainText(f"{target}\nProfile: {details['profile']}\nReason: {details['reason']}\n"
                             f"Parameters: {details['parameters']}\nSHA-256: {details['digest']}")
        self.form.addRow(explain(summary, "Check the target, values and source hash before you run the script."))
        cancel = self.buttons.button(QDialogButtonBox.Cancel)
        self.submit.setDefault(False)
        self.submit.setAutoDefault(False)
        cancel.setDefault(True)
        cancel.setFocus()
        explain(self.submit, "Start this run. Commands can replace files and change the selected app.")


class RunSignals(QObject):
    """Deliver worker requests, progress and completion on the Qt display thread."""

    prompt = Signal(object)
    output = Signal(str)
    done = Signal(str)


class RunTask(QRunnable):
    """Run one script independently of the lifetime of its review window."""

    def __init__(self, program, audit, service, reason, target):
        """Take the reviewed source, verified storage, service and selected target."""
        super().__init__()
        self.signals = RunSignals()
        self.reason = reason
        self.engine = Engine(program, audit, service, *target, ask=self.ask, display=self.signals.output.emit)

    def ask(self, kind, details):
        """Wait for a GUI decision without blocking the desktop event loop."""
        question = SimpleNamespace(kind=kind, details=details, answer=None, ready=Event(), error=None)
        self.signals.prompt.emit(question)
        question.ready.wait()

        # Failed checks must not continue with an empty answer.
        if question.error:
            raise StopRun(question.error)
        return question.answer

    def run(self):
        """Report completion even when a prompt, network request or database operation fails."""
        try:
            identifier = self.engine.run(self.reason)
            status = f"Completed · Audit #{identifier}"

        # Display expected diagnostics without leaking credentials or prompt values.
        except (Cancelled, WizardError, StopRun) as error:
            status = self.engine.mask(str(error))

        # A database failure must stop every subsequent remote operation.
        except sqlite3.Error:
            status = "Audit write failed. Check the database before another run."

        # Avoid exposing response bodies and access tokens in unexpected errors.
        except Exception as error:
            status = f"Run stopped ({type(error).__name__}). Check the audit trail and remote state."
        self.signals.done.emit(status)


class RunController(QObject):
    """Keep one active run and its reserved console IDs in the workspace."""

    changed = Signal()

    def __init__(self, host):
        """Keep the desktop owner alive while a run awaits input."""
        super().__init__(host)
        self.host = host
        self.task = None
        self.reserved = set()
        self.updates = QTimer(self, singleShot=True, interval=300)
        self.updates.timeout.connect(self.changed.emit)

    def start(self, pane):
        """Validate the reviewed version and collect a reason for this manual run."""

        # A second run must not interleave operations on a reserved console.
        if self.task:
            pane.state.setText("Wait for the current script to finish.")
            return
        host = self.host
        self.spec = pane.spec.copy()
        self.site = pane.site
        app = self.spec["app"]
        name = self.spec["item"]
        self.target = f"{self.site.name} / {app} / {name}"
        try:
            program = Program(host.library, name)
            profile = session_spec(host.folder, self.spec, {
                "working_directory": self.site.directories.get(app, ""),
                "virtualenv_path": self.site.environments.get(app, "")})

        # Do not run an incomplete script tree or a damaged profile.
        except (ValueError, OSError, AttributeError, RecursionError) as error:
            pane.state.setText(str(error))
            return
        raw = program.files[name].raw

        # If another editor changed the source, display the new version before authorisation.
        if raw != pane.reviewed:
            pane.reviewed = raw
            pane.output.setPlainText(raw.decode("utf-8-sig"))
            pane.state.setText("The script changed. Review the new text and select Run script again.")
            return
        dialog = RunPrompt(host, self.target, "reason", {"prompt": "Why do you want to run this script?"})

        # Cancel leaves the audit trail and server unchanged.
        if dialog.exec() != QDialog.Accepted:
            return
        service = ScriptService(self.site, app, profile, host.online)
        target = self.site.name, app, profile["profile"]
        self.task = RunTask(program, host.audit, service, dialog.answer, target)
        self.task.signals.prompt.connect(self.prompt)
        self.task.signals.output.connect(self.output)
        self.task.signals.done.connect(self.done)
        pane.monitor.clear()
        pane.monitor.show()
        pane.state.setText("Checking inputs…")
        pane.run_button.setEnabled(False)
        QThreadPool.globalInstance().start(self.task)

    @Slot(object)
    def prompt(self, question):
        """Resolve one worker request on the display thread and always release the worker."""
        try:
            kind = question.kind
            details = question.details

            # The worker cannot start remote work before the operator confirms.
            if kind == "confirm":
                dialog = RunConfirmation(self.host, self.target, details)
                question.answer = dialog.exec() == QDialog.Accepted

            # Reserve an idle session before the worker sends a setup check.
            elif kind == "reserve":
                self.reserve(details["identifier"])
                question.answer = self.host.browsers.open(self.site, details["identifier"])

            # Use the same browser consent as interactive creation.
            elif kind == "browser":
                question.answer = self.start_browser(details)

            # Prompt for data or a selection without exposing the worker to Qt controls.
            else:
                dialog = RunPrompt(self.host, self.target, kind, details)

                # A dismissed prompt leaves the answer unset and cancels the run.
                if dialog.exec() == QDialog.Accepted:
                    question.answer = dialog.answer
        except (ValueError, OSError) as error:
            question.error = str(error)
        finally:
            question.ready.set()

    def reserve(self, identifier):
        """Reject consoles in use by another app, command or recovery worker."""
        host = self.host
        cache = ConsoleCache(host.audit.path.parent, self.site, identifier)
        key = str(cache.path)

        # Do not allow interactive work and script setup to overlap.
        if (key in host.recovering or key in host.terminating or key in host.startup_deadlines
                or cache.path in host.pending_commands.values()):
            raise ValueError("Console busy. Select another console.")
        saved = json.loads(host.settings.value("sessions/" + cache.path.stem, "{}"))

        # A session assigned to another app cannot receive this script.
        if saved.get("terminated") or saved.get("app", self.spec["app"]) != self.spec["app"]:
            raise ValueError("Console unavailable for this app. Select another console.")
        for pane in host.console_views(key):

            # A live pane must have the same target and no pending local input.
            if pane.spec["app"] != self.spec["app"] or pane.command.text() or not pane.live:
                raise ValueError("Console in use. Select another console.")
        self.reserved.add(key)
        for pane in host.console_views(key):
            pane.update_data()

    def start_browser(self, details):
        """Save a new session and ask permission before opening its browser page."""
        identifier = details["identifier"]
        session = dict(details["options"], app=self.spec["app"], console_type=details["kind"])
        cache = ConsoleCache(self.host.audit.path.parent, self.site, identifier)
        self.host.settings.setValue("sessions/" + cache.path.stem, json.dumps(session))
        self.site.consoles.append(dict(details["row"], executable=session["executable"],
                                       arguments=session["arguments"]))
        pane = SimpleNamespace(site=self.site, spec=dict(self.spec, item=identifier))

        # Refusal leaves the new server console available for a later connection.
        if not self.host.browser_allowed(pane):
            return None
        self.host.browsers.open(self.site, identifier)
        self.output(f"Waiting for browser connection · #{identifier}")
        return True

    @Slot(str)
    def output(self, message):
        """Show progress only in the originating view if it remains open."""

        # Combine a burst of progress messages into one display update.
        if not self.updates.isActive():
            self.updates.start()
        pair = self.host.windows.get(self.spec["id"])

        # Closing the review dock must not interrupt the worker.
        if pair:
            pane = pair[0].widget()
            pane.state.setText("Running script…")
            pane.monitor.appendPlainText(message)

    @Slot(str)
    def done(self, status):
        """Release the consoles and restore the action after the worker stops."""
        reserved = tuple(self.reserved)
        self.reserved.clear()
        for key in reserved:
            for console in self.host.console_views(key):
                console.update_data()
        self.task = None
        self.updates.stop()
        self.changed.emit()
        pair = self.host.windows.get(self.spec["id"])

        # Always report the outcome even if the original pane has closed.
        if pair:
            pane = pair[0].widget()
            pane.state.setText(status)
            pane.monitor.appendPlainText(status)
            pane.run_button.setEnabled(True)
        self.host.statusBar().showMessage(f"{self.target} · {status}", 12000)
