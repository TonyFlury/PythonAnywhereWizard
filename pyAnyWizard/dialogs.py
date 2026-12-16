"""Provide setup, recovery and target selection dialogs for the Wizard."""

import sqlite3
from pathlib import Path
from functools import partial
from PySide6.QtCore import Qt, QSettings
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
    QWhatsThis,
)
from icons import icon_button
from storage import AuditTrail, DATABASE, check_directory, defaults

STYLE = """
QWidget {font-family: "Segoe UI", "DejaVu Sans"; font-size:13px; color:#192f41}
QMainWindow, QDialog {background:#f2f5f8}
QToolBar {background:white; border:none; border-bottom:1px solid #dbe2e8; spacing:6px; padding:9px}
QToolButton, QPushButton {background:white;border:1px solid #cbd6de;border-radius:5px;padding:7px 11px}
QToolButton:hover,QPushButton:hover {background:#e3f4f2;border-color:#20837e}
QPushButton:default, QPushButton#primary {background:#096b66;color:white;border-color:#096b66}
QPushButton:disabled {color:#677788;background:#e1e7ec}
QLineEdit,QComboBox,QPlainTextEdit,QTreeWidget,QTextBrowser {background:white; border:1px solid #cbd6de; border-radius:4px; padding:6px; selection-background-color:#d0ebe7;selection-color:#104942}
QLineEdit:focus,QComboBox:focus,QPlainTextEdit:focus {border-color:#11847c}
QPlainTextEdit#terminal {background:#142d3f;color:#a5f3d9;padding:12px;font-family:monospace}
QPlainTextEdit {font-family:monospace}
QLabel#heading {font-size:21px;font-weight:600}
QLabel#caption {color:#086d68;font-size:11px; font-weight:600;letter-spacing:1px}
QLabel#error {color:#a43423}
QLabel#hint {color:#53697a}
QWidget#navigationStrip {background:#e0e9ef}
QToolBar#navigationBar {padding:1px;spacing:4px}
QToolBar#navigationBar QToolButton {padding:2px;border:1px solid transparent}
QToolBar#navigationBar QToolButton:checked {background:#d8efed;border-color:#096b66}
QToolBar#navigationBar QToolButton:hover {background:#e3f4f2;border-color:#20837e}
QListWidget {background:white;border:1px solid #cbd6de;border-radius:4px;padding:4px}
QListWidget::item {padding:6px 2px}
QListWidget::item:selected {background:#d8efed;color:#145d58}
QDockWidget::title {background:#e0e9ef; padding:8px; font-weight:600}
QTreeWidget::item {padding:6px 2px}
QTreeWidget::item:selected {background:#d8efed;color:#145d58}
QHeaderView::section {background:#eef3f6;border:none;padding:6px}
QStatusBar {background:#17394b;color:white;padding:3px}
QStatusBar QLabel {color:white}
QMenu {background:white;border:1px solid #cad4db;padding:4px}
QMenu::item {padding:6px 20px}
QMenu::item:selected {background:#d8efed}
QToolTip {background:white;color:#17394b}
"""


def explain(control, text):
    """Set pointer and keyboard help for a control and return the control."""

    # Keep the action title when the help changes with the connection status.
    if not isinstance(control, QPushButton) or not control.accessibleName():
        control.setToolTip(text)
    control.setWhatsThis(text)
    return control


def help_at_focus():
    """Show help for the control with keyboard focus."""
    control = QApplication.focusWidget()

    # Internal editor and tree controls inherit help from their owner.
    while control and not control.whatsThis():
        control = control.parentWidget()

    # A window can receive F1 before it has an active control.
    if control:
        QWhatsThis.showText(control.mapToGlobal(control.rect().center()), control.whatsThis(), control)


class Form(QDialog):
    """Collect values and keep the dialog open when validation fails."""

    def __init__(self, title, description, action, parent=None):
        """Build a labelled form with a primary action and a cancel button."""
        super().__init__(parent)
        self.setWindowTitle(title)
        explain(self, description)
        self.setMinimumWidth(520)
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(24, 22, 24, 22)
        self.outer.setSpacing(13)
        for text, style in (("PYTHONANYWHERE  /  WIZARD", "caption"),
                            (title, "heading"), (description, "hint")):
            label = QLabel(text)
            label.setObjectName(style)
            label.setWordWrap(True)
            self.outer.addWidget(label)
        self.form = QFormLayout()
        self.form.setSpacing(12)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.outer.addLayout(self.form)
        self.error = QLabel()
        self.error.setTextFormat(Qt.PlainText)
        self.error.setObjectName("error")
        self.error.setWordWrap(True)
        self.error.hide()
        self.outer.addWidget(self.error)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.submit = self.buttons.addButton(action, QDialogButtonBox.AcceptRole)
        self.submit.setDefault(True)
        explain(self.submit, action)
        explain(self.buttons.button(QDialogButtonBox.Cancel), "Close without applying changes.")
        self.buttons.accepted.connect(self.validate)
        self.buttons.rejected.connect(self.reject)
        self.outer.addWidget(self.buttons)
        QShortcut(QKeySequence.HelpContents, self, activated=help_at_focus)

    def validate(self):
        """Save valid values or show an error without discarding input."""
        try:
            self.apply()

        # Give the user a chance to correct paths and values.
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.accept()

    def apply(self):
        """Let a subclass validate fields before the dialog closes."""

    def field(self, label, widget, help_text):
        """Add a labelled control and return it with its help text."""
        self.form.addRow(label, explain(widget, help_text))
        return widget


class BrowserConsent(Form):
    """Ask for permission to open one remote console in the embedded browser."""

    def __init__(self, parent, pane):
        """Identify the new session and explain the result of each choice."""
        super().__init__("Open the embedded console?",
                         "PythonAnywhere created the console. A browser connection is required "
                         "to start it. May the Wizard open its embedded browser now?", "Yes", parent)
        self.answer = None
        target = QLabel()
        target.setTextFormat(Qt.PlainText)
        target.setWordWrap(True)
        target.setText(f"{pane.site.name} / {pane.spec['app']} / #{pane.spec['item']}")
        self.field("Console", target, "Check the installation, app and console ID before you allow access.")
        self.field("Website", QLabel(pane.site.account.host), "The browser opens this PythonAnywhere site.")
        self.remember = explain(QCheckBox("Don’t show this again"),
                                "Use this answer for new and replacement consoles on all installations.")
        self.outer.insertWidget(4, self.remember)
        hint = QLabel("No leaves the console waiting. To change a saved answer, select "
                      "Settings → Reset browser permission.")
        hint.setWordWrap(True)
        hint.setObjectName("hint")
        self.outer.insertWidget(5, explain(hint, "Reset the saved answer to see this question again."))
        self.no = self.buttons.button(QDialogButtonBox.Cancel)
        self.no.setText("No")
        self.no.setDefault(True)
        self.no.setFocus()
        explain(self.no, "Keep the browser closed. The console remains available for a later connection.")
        explain(self.submit, "Open this console in the embedded browser to start the remote process.")
        self.buttons.rejected.disconnect(self.reject)
        self.buttons.rejected.connect(self.decline)

    def apply(self):
        """Record an explicit Yes before the form closes."""
        self.answer = "yes"

    def decline(self):
        """Distinguish an explicit No from closing the window or pressing Escape."""
        self.answer = "no"
        self.reject()


def prepare(settings, paths, create):
    """Check both paths, open the audit file and save the verified locations."""
    config, data = paths
    for path in paths:

        # A missing saved path needs an explicit recovery decision.
        if not create and not path.is_dir():
            raise ValueError(f"Cannot find {path}. Select the original folder.")
        check_directory(path, create)
    file = data / DATABASE

    # Never create an empty history during recovery.
    if not create and not file.is_file():
        raise ValueError(f"Cannot find {file}. Select the folder with your audit database.")
    audit = AuditTrail(file, create)
    settings.setValue("storage/config", str(config))
    settings.setValue("storage/data", str(data))
    settings.sync()

    # Do not report success when the locations cannot persist.
    if settings.status() != QSettings.NoError:
        raise OSError("Cannot save your personal settings.")
    return config, audit


class StorageDialog(Form):
    """Select private directories at first start or locate missing files."""

    def __init__(self, settings, paths, error="", parent=None):
        """Show the last paths and explain any error from the startup checks."""
        self.initial = not error
        title = "Set up your workspace"

        # Give recovery a distinct title so users expect an existing database.
        if error:
            title = "Locate your workspace"
        description = ("Choose private folders on this computer. The Wizard stores "
                       "installation settings and audit history separately.")
        action = "Save and start"

        # Settings must keep the current audit database open until the next start.
        if parent is not None:
            title = "Settings"
            description = ("Colours and browser permission change when you save. New paths apply at the "
                           "next start. Select existing private folders. The SQLite folder must contain "
                           "audit.sqlite. The Wizard does not move files.")
            action = "Save"
        super().__init__(title, description, action, parent)
        self.settings = settings
        self.fields = []
        for label, path in zip(("Configuration files", "SQLite databases"), paths):
            self.outer.insertWidget(self.outer.count() - 2, QLabel(label))
            row = QHBoxLayout()
            edit = explain(QLineEdit(str(path)), f"Local folder for {label.lower()}.")
            edit.setMinimumWidth(330)
            edit.setCursorPosition(0)
            self.fields.append(edit)
            row.addWidget(edit)
            browse = icon_button("Browse…", "Select a local folder.")
            browse.clicked.connect(partial(self.browse, edit))
            row.addWidget(browse)
            self.outer.insertLayout(self.outer.count() - 2, row)
        self.error.setText(error)
        self.error.setVisible(bool(error))

    def browse(self, edit):
        """Put the selected folder in the associated field."""
        path = QFileDialog.getExistingDirectory(self, "Select folder", edit.text())

        # Keep the previous path when the user dismisses the chooser.
        if path:
            edit.setText(path)

    def apply(self):
        """Open the workspace only after the storage checks succeed."""
        paths = [Path(edit.text().strip()).expanduser() for edit in self.fields]
        self.workspace = prepare(self.settings, paths, self.initial)


# Use a contrast of dark text on light surfaces for each colour scheme.
SCHEMES = {
    "Teal": ("#096b66", "#f2f5f8", "#e0e9ef", "#d8efed", "#17394b"),
    "Blue": ("#22569a", "#eff5ff", "#d9e6fa", "#cfe4ff", "#18365c"),
    "Plum": ("#794276", "#faf3fb", "#ecdaee", "#f2daf6", "#452849"),
    "Forest": ("#346633", "#f3f8f1", "#deeada", "#d5efcd", "#233e2c"),
    "Slate": ("#435369", "#f4f5f7", "#dfe2e6", "#dce4ee", "#2d3745"),
}


def apply_colours(settings):
    """Apply the saved colours to all windows. Use teal for an unknown scheme."""
    colours = SCHEMES.get(settings.value("ui/colours"), SCHEMES["Teal"])
    accent, _, _, selection, _ = colours
    sheet = STYLE
    for original, replacement in zip(SCHEMES["Teal"], colours):
        sheet = sheet.replace(original, replacement)
    for value in ("#086d68", "#20837e", "#11847c", "#145d58", "#104942"):
        sheet = sheet.replace(value, accent)
    sheet = sheet.replace("#d0ebe7", selection).replace("#e3f4f2", selection)
    QApplication.instance().setStyleSheet(sheet)


class SettingsDialog(StorageDialog):
    """Change personal settings without redirecting work in an open window."""

    def __init__(self, parent):
        """Show saved paths, the browser decision and the current colour scheme."""
        settings = parent.settings
        paths = [settings.value("storage/config", str(parent.folder)),
                 settings.value("storage/data", str(parent.audit.path.parent))]
        super().__init__(settings, paths, parent=parent)
        self.colours = self.field("UI colours", QComboBox(), "Choose the colours for all Wizard windows.")
        self.colours.addItems(SCHEMES)
        self.colours.setCurrentText(settings.value("ui/colours", "Teal"))
        answer = settings.value("permissions/consoleBrowser")
        state = {"yes": "Always open", "no": "Keep closed"}.get(answer, "Ask each time")
        self.field("Console browser", QLabel(state), "Current choice for new and replacement consoles.")
        self.reset = self.field("", QCheckBox("Reset browser permission"),
                                "Select this box and save to ask again for all installations.")
        self.reset.setEnabled(answer in ("yes", "no"))

        # Explain why there is no saved decision to clear.
        if not self.reset.isEnabled():
            explain(self.reset, "The Wizard already asks each time. There is no saved answer.")

    def apply(self):
        """Verify both paths before saving. Keep active connections until restart."""
        paths = [Path(edit.text().strip()).expanduser() for edit in self.fields]
        prepare(self.settings, paths, False)
        self.settings.setValue("ui/colours", self.colours.currentText())

        # Only a confirmed reset can clear the saved browser choice.
        if self.reset.isChecked():
            self.parent().reset_permission.trigger()
        self.settings.sync()

        # Keep the form open if the user settings cannot be saved.
        if self.settings.status() != QSettings.NoError:
            raise OSError("Cannot save your personal settings.")
        apply_colours(self.settings)
        self.parent().statusBar().showMessage("Settings saved. New paths apply at the next start.", 6000)


class AboutDialog(Form):
    """Show the desktop version and the active connection mode."""

    def __init__(self, parent):
        """Display application information without contacting the server."""
        super().__init__("About PythonAnywhere Wizard", "Review audit records, edit scripts and manage "
                         "PythonAnywhere consoles.", "Close", parent)
        self.buttons.button(QDialogButtonBox.Cancel).hide()
        self.field("Version", QLabel("0.1"), "Wizard release number.")
        mode = {True: "Online", False: "Offline"}[parent.online]
        self.field("Mode", QLabel(mode), "Offline mode prevents remote requests.")


def startup(settings):
    """Return the verified workspace or None if the user cancels setup."""
    paths = defaults()
    error = ""

    # Returning users need a dialog only when saved storage is unavailable.
    if settings.contains("storage/data") or settings.contains("storage/config"):
        paths = [Path(settings.value("storage/" + key, "")) for key in ("config", "data")]
        try:
            return prepare(settings, paths, False)

        # Keep the original paths visible so the user can correct them.
        except (OSError, ValueError, sqlite3.Error) as exc:
            error = str(exc)
    dialog = StorageDialog(settings, paths, error)

    # Cancellation must not create a window or contact a server.
    if dialog.exec() == QDialog.Accepted:
        return dialog.workspace
    return None
