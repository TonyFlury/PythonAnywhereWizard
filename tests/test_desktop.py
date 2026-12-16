"""Exercise the desktop with temporary folders and no network access."""

import os
import sqlite3
import sys
import tempfile
import unittest
import re
from textwrap import dedent
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pyAnyWizard"))

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QDialog

from dialogs import StorageDialog, prepare, startup, STYLE
from installations import InstallationDialog
from panels import TargetDialog
from script_engine import validate
from workspace import Workspace


class DesktopTest(unittest.TestCase):
    """Check setup and workspace persistence with a private Qt settings file."""

    @classmethod
    def setUpClass(cls):
        """Start one Qt application for the test suite."""
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        """Use a separate home for each test."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.paths = [root / "settings", root / "data"]
        self.settings = QSettings(str(root / "user.ini"), QSettings.IniFormat)
        network = patch("requests.sessions.Session.request", side_effect=AssertionError("Network"))
        self.addCleanup(network.stop)
        network.start()
        browser = patch("browser_console.BrowserConsoles.open", return_value=True)
        self.addCleanup(browser.stop)
        self.browser = browser.start()

    def test_cancel(self):
        """Cancel first start without creating storage or writing path settings."""
        with patch("dialogs.defaults", return_value=self.paths):
            QTimer.singleShot(0, self.cancel)
            self.assertIsNone(startup(self.settings))
        self.assertFalse(self.settings.contains("storage/config"))
        self.assertFalse(self.paths[0].exists())

    def cancel(self):
        """Dismiss the current modal window."""
        self.app.activeModalWidget().reject()

    def test_recovery(self):
        """Never replace a missing database on a later start."""
        dialog = StorageDialog(self.settings, self.paths)
        dialog.submit.click()
        self.assertEqual(dialog.result(), QDialog.Accepted)
        config, audit = startup(self.settings)
        self.assertEqual(config, self.paths[0])
        audit.path.rename(audit.path.with_suffix(".backup"))
        QTimer.singleShot(0, self.cancel)
        self.assertIsNone(startup(self.settings))
        self.assertFalse(audit.path.exists())

    def test_unknown_schema(self):
        """Keep a newer database unchanged."""
        _, audit = prepare(self.settings, self.paths, True)
        db = sqlite3.connect(audit.path)
        db.execute("PRAGMA user_version=99")
        db.close()
        before = audit.path.read_bytes()
        with self.assertRaises(ValueError):
            prepare(self.settings, self.paths, False)
        self.assertEqual(before, audit.path.read_bytes())

    def test_icon_titles(self):
        """Check toolbar titles and help after a change in console status."""
        from PySide6.QtCore import Qt
        from dialogs import explain
        from icons import icon_button

        window = Workspace(self.settings, *prepare(self.settings, self.paths, True), online=False)
        self.addCleanup(window.close)
        self.assertEqual(window.toolbar.toolButtonStyle(), Qt.ToolButtonIconOnly)
        scripts = window.toolbar.widgetForAction(window.toolbar.actions()[0])
        read = icon_button("Read latest output", "Read the console.")
        explain(read, "This console has stopped.")
        self.assertEqual(read.whatsThis(), "This console has stopped.")
        self.assertEqual(read.text(), "")

        # Check each type of button because Qt uses different controls for these actions.
        for control, title in ((scripts, "Scripts"), (window.layout_button, "Layout"),
                               (read, "Read latest output")):
            self.assertFalse(control.icon().isNull())
            self.assertEqual(control.toolTip(), title)
            self.assertEqual(control.accessibleName(), title)
            self.assertTrue(control.whatsThis())

    def test_workspace(self):
        """Restore two independent views and a collapsed installation."""
        workspace = prepare(self.settings, self.paths, True)
        window = Workspace(self.settings, *workspace, online=False)
        window.show()
        self.app.processEvents()
        self.assertLess(window.sidebar.width(), window.width() / 2)
        form = InstallationDialog(window)
        form.name.setText("Sample")
        form.user.setText("example")
        form.apps.setText("Portal, Reports")
        form.token.setText("placeholder")
        form.submit.click()
        self.assertEqual(form.result(), QDialog.Accepted)
        window.close()
        window = Workspace(self.settings, *workspace, online=False)
        window.show()
        window.tree.topLevelItem(0).setExpanded(False)
        for app in ("Portal", "Reports"):
            target = TargetDialog(window, "Audit trail", "Sample", app)
            target.apply()
            window.open_view(*target.target)
        self.app.processEvents()
        self.assertEqual(len(window.windows), 2)
        window.close()
        restored = Workspace(self.settings, *workspace, online=False)
        restored.show()
        self.app.processEvents()
        self.assertEqual([s["app"] for _, s in restored.windows.values()], ["Portal", "Reports"])
        self.assertFalse(restored.tree.topLevelItem(0).isExpanded())
        self.assertNotIn("placeholder", self.settings.value("workspace"))
        restored.close()

    def test_automatic_console_checks(self):
        """Hide setup checks in saved history and keep user commands with similar text."""
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=portal\n[GitHub]\n")
        spec = dict(site="example", app="portal", item="42", id="pane", session=dict(executable="bash"))
        legacy = audit.record_input(spec, "original PAW verification")
        audit.record_response(legacy, "verified", "setup output")
        pending = audit.record_input(spec, "printf 'PAW:%s\\n' " + "a" * 32)
        first = audit.record_input(spec, "echo PAW:example")
        audit.record_response(first, "exit 0", b"PAW:example")
        check = audit.record_input(spec, "PTY verification", verification=True)
        audit.record_response(check, "verified", "internal check")
        second = audit.record_input(spec, "echo PTY")
        audit.record_response(second, "exit 0", b"PTY")
        run = audit.begin_step("example", "portal", "script", "test.paw")
        setup = audit.begin_step("example", "portal", "setup", "Verify bash console #42", parent=run)
        audit.finish_step(setup, "success")
        audit.finish_step(run, "success")
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        view = window.open_view("Audit trail", "example", "portal").widget()
        for entry in (legacy, pending, check, setup):
            self.assertNotIn(entry, view.nodes)
        activity = view.nodes[first].parent()
        self.assertEqual(activity.childCount(), 2)
        view.tree.setCurrentItem(activity.parent())
        self.assertEqual(view.output.toPlainText(), "$ echo PAW:example\nPAW:example\n$ echo PTY\nPTY")
        self.assertEqual(audit.events(legacy)[0]["data"], "setup output")
        replay = window.open_view("Run output", "example", "portal", str(run)).widget()
        self.assertNotIn("Verify bash", replay.screen.toPlainText())

    def test_console_activity_history(self):
        """Check idle gaps, activity playback, saved expansion and separate termination attempts."""
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=portal\n[GitHub]\n")
        spec = dict(site="example", app="portal", item="42", id="pane",
                    session=dict(executable="bash", wizard="one", started="2026-01-01"))
        ids = []
        for command, start, end in (("first", "09:00:00", "09:45:00"), ("second", "10:00:05", "10:00:06"),
                                    ("third", "10:17:00", "10:17:01"), ("fourth", "10:18:00", "10:18:01")):
            entry = audit.record_input(spec, command)
            ids.append(entry)
            audit.record_response(entry, "exit 0", b"ok")
            with sqlite3.connect(audit.path) as db:
                db.execute("UPDATE entries SET started_at=?,ended_at=? WHERE id=?",
                           ("2026-01-01T" + start, "2026-01-01T" + end, entry))
        for outcome in ("termination failed", "termination uncertain", "terminated"):
            audit.session_event(spec, "termination requested")
            audit.session_event(spec, outcome)
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        view = window.open_view("Audit trail", "example", "portal").widget()
        group = view.nodes[ids[0]].parent()
        session = group.parent()
        self.assertEqual(session.childCount(), 5)
        self.assertEqual(group.childCount(), 2)
        self.assertEqual(session.child(1).childCount(), 2)
        view.tree.setCurrentItem(group)
        self.assertEqual(view.output.toPlainText(), "$ first\nok\n$ second\nok")
        group.setExpanded(True)
        view.refresh()
        group = view.nodes[ids[0]].parent()
        self.assertTrue(group.isExpanded())
        session = group.parent()
        view.tree.setCurrentItem(session)
        self.assertIn("$ fourth", view.output.toPlainText())
        self.assertEqual([session.child(i).text(1) for i in range(2, 5)], ["Failed", "Uncertain", "Terminated"])
        view.tree.setCurrentItem(session.child(4))
        events = audit.entries("example", "portal")
        self.assertIn(events[-2]["ended_at"], view.output.toPlainText())
        self.assertIn(events[-1]["ended_at"], view.output.toPlainText())
        self.assertEqual(len(events), 11)

    def test_creation_history(self):
        """Pair interleaved creation events by Wizard ID and retain an unconfirmed request."""
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=portal\n[GitHub]\n")
        session = dict(console_type="Bash", wizard="one", started="2026-01-01", name="Checks")
        spec = dict(site="example", app="portal", item="", session=session)
        other = dict(spec, session=dict(session, wizard="two"))
        audit.session_event(spec, "creation requested")
        audit.session_event(other, "creation requested")
        audit.session_event(spec, "creation created", "42")
        records = audit.entries("example", "portal")
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        view = window.open_view("Audit trail", "example", "portal").widget()
        branch = view.tree.topLevelItem(0)
        self.assertEqual(branch.childCount(), 2)
        created = view.nodes[records[0]["id"]]
        self.assertEqual(created.text(1), "Created")
        self.assertIn("#42", created.text(0))
        view.tree.setCurrentItem(created)
        self.assertIn(records[0]["ended_at"], view.output.toPlainText())
        self.assertIn(records[2]["ended_at"], view.output.toPlainText())
        view.tree.setCurrentItem(view.nodes[records[1]["id"]])
        self.assertIn("Creation unconfirmed", view.output.toPlainText())
        audit.session_event(other, "creation created", "43")
        command = audit.record_input(dict(other, item="43", id="pane"), "pwd")
        view.refresh()
        self.assertIn("#43", view.tree.currentItem().text(0))
        self.assertEqual(view.tree.currentItem().parent().text(0), "Console #43")
        self.assertEqual(len(audit.entries("example", "portal")), 6)

        # Metadata must use the same text and background colours after a console selection.
        metadata = view.tree.currentItem()
        original = view.output.document().firstBlock().begin().fragment().charFormat()
        view.tree.setCurrentItem(view.nodes[command])
        terminal = view.output.document().firstBlock().begin().fragment().charFormat()
        self.assertNotEqual(terminal.background(), original.background())
        view.tree.setCurrentItem(metadata)
        restored = view.output.document().firstBlock().begin().fragment().charFormat()
        self.assertEqual(restored.background(), original.background())
        self.assertEqual(restored.foreground(), original.foreground())

    def test_edited_console_history(self):
        """Show final Django and Python commands once. Keep the saved keystrokes unchanged."""
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=portal\n[GitHub]\n")
        spec = dict(site="example", app="portal", item="41", id="shell", session=dict(executable="django"))
        command = "Location.objects.all()"
        first = audit.record_input(spec, command)
        original = ">>> Location.objects.ax\b \bll()\r\n<QuerySet []>\r\n>>> "
        audit.record_response(first, "sent", original)
        second = audit.record_input(spec, "print(1)")
        audit.record_response(second, "sent", "print(12)\x1b[2D\x1b[P\r\n1\r\n>>> ")
        third = audit.record_input(spec, "print(2)")
        audit.record_response(third, "sent", "print(3)\r>>> print(2)\x1b[K\r\n2\r\n>>> ")
        python = dict(spec, item="42", id="python", session=dict(executable="python3"))
        previous = audit.record_input(python, "print(12\x7f)")
        audit.record_response(previous, "sent", "print(12\x7f)\r\n1\r\n>>> ")
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        view = window.open_view("Audit trail", "example", "portal").widget()
        view.tree.setCurrentItem(view.nodes[first].parent())
        expected = ">>> Location.objects.all()\n<QuerySet []>\n>>> print(1)\n1\n>>> print(2)\n2"
        self.assertEqual(view.output.toPlainText(), expected)
        view.tree.setCurrentItem(view.nodes[previous])
        self.assertEqual(view.nodes[previous].text(0), "print(1)")
        self.assertEqual(view.output.toPlainText(), ">>> print(1)\n1")
        self.assertEqual(audit.events(first)[0]["data"], original)

    def test_saved_console_transcript(self):
        """Display saved echoes once and keep the original audit events unchanged."""
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "sample.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=sample\ntoken=fake\napps=portal\n[GitHub]\n")
        spec = dict(site="sample", app="portal", item="42", id="pane", session=dict(executable="python"))
        first = audit.record_input(spec, "Location.objects.all()")
        original = "Location.objects.all()\r\n<QuerySet []>\r\n>>> "
        audit.record_response(first, "sent", original)
        second = audit.record_input(spec, "print(1)")
        audit.record_response(second, "sent · incomplete", "print(1)\n\x1b[32m1\x1b[0m")
        old = audit.record_input(dict(spec, id="older", item="43", session={}), "same")
        audit.record_response(old, "sent", "same\nsame\n")
        failed = audit.record_input(dict(spec, id="older", item="43", session={}), "false")
        audit.record_response(failed, "exit 1", b"")
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        view = window.open_view("Audit trail", "sample", "portal").widget()
        view.tree.setCurrentItem(view.nodes[first])
        expected = ">>> Location.objects.all()\n<QuerySet []>"
        self.assertEqual(view.output.toPlainText(), expected)
        self.assertTrue(view.details.isHidden())
        view.toggle.click()
        self.assertFalse(view.details.isHidden())
        self.assertIn("Console id: 42", view.details.toPlainText())
        view.tree.setCurrentItem(view.nodes[first].parent())
        self.assertTrue(view.details.isHidden())
        self.assertEqual(view.output.toPlainText(), expected + "\n>>> print(1)\n1\n[Incomplete response]")
        self.assertEqual(audit.events(first)[0]["data"], original)
        view.tree.setCurrentItem(view.nodes[old])
        self.assertEqual(view.output.toPlainText(), "> same\nsame")
        view.tree.setCurrentItem(view.nodes[failed])
        self.assertIn("[Command failed · exit 1]", view.output.toPlainText())

    def test_audit_hierarchy(self):
        """Check app groups, start times, child records and saved branch states."""
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=one,two\n[GitHub]\n")
        with sqlite3.connect(audit.path) as db:
            db.executemany(
                "INSERT INTO entries(id,parent_id,installation,app,kind,label,username,started_at,status) "
                "VALUES(?,?,'example','one',?,?,'operator',?,'success')",
                [(1, None, "script", "new.paw", "2026-02-03"),
                 (2, 1, "subscript", "child.paw", "2026-02-03"),
                 (3, 2, "command", "pwd", "2026-02-03"),
                 (4, None, "script", "old.paw", "2026-01-01")])

        # Insert the newest session first to detect a sort by insertion order.
        for number, program, day in (("42", "/bin/bash", "03"), ("43", "bash", "01"), ("44", "psql", "02")):
            session = dict(executable=program, started="2026-03-" + day, wizard=number)
            spec = dict(site="example", app="one", item=number, id=number, session=session)
            audit.record_input(spec, "command")
        audit.session_event(spec, "terminated")
        window = Workspace(self.settings, folder, audit, online=False)
        view = window.open_view("Audit trail", "example").widget()
        root = view.tree.invisibleRootItem()
        self.assertEqual([root.child(i).text(0) for i in range(root.childCount())], ["one", "two"])
        app = root.child(0)
        self.assertEqual([app.child(i).text(0) for i in range(app.childCount())],
                         ["Scripts", "Bash", "PostgreSQL"])
        scripts = app.child(0)
        self.assertEqual(scripts.child(0).text(0), "new.paw")
        self.assertEqual(scripts.child(1).text(0), "old.paw")
        self.assertEqual(scripts.child(0).child(0).child(0).text(0), "pwd")
        self.assertEqual(app.child(1).child(0).text(0), "Console #42")
        self.assertEqual(app.child(1).child(1).text(0), "Console #43")
        self.assertEqual(app.child(2).childCount(), 1)
        self.assertEqual(app.child(2).child(0).childCount(), 2)
        view.tree.setCurrentItem(root.child(1))
        self.assertIn("No executions", view.output.toPlainText())
        scripts.child(0).setExpanded(True)
        scripts.setExpanded(False)
        window.close()
        restored = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(restored.close)
        dock, _ = next(iter(restored.windows.values()))
        scripts = dock.widget().tree.topLevelItem(0).child(0)
        self.assertFalse(scripts.isExpanded())
        self.assertTrue(scripts.child(0).isExpanded())
        single = restored.open_view("Audit trail", "example", "one").widget()
        self.assertEqual(single.tree.topLevelItem(0).text(0), "Scripts")

    def test_combined_audit(self):
        """Keep identical app names separate and omit the single app level."""
        folder, audit = prepare(self.settings, self.paths, True)

        # Use the same remote ID on two accounts to check isolation.
        for name in ("alpha", "beta"):
            (folder / (name + ".cfg")).write_text(
                f"[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername={name}\ntoken=fake\napps=one\n[GitHub]\n")
            audit.record_input(dict(site=name, app="one", item="1", id=name), name)
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        dialog = TargetDialog(window, "Audit trail")
        dialog.site.setCurrentText("All installations")
        dialog.apply()
        tree = window.open_view(*dialog.target).widget().tree
        self.assertEqual(tree.topLevelItemCount(), 2)
        self.assertEqual(tree.topLevelItem(0).text(0), "alpha")
        self.assertEqual(tree.topLevelItem(0).child(0).text(0), "Unknown")
        self.assertEqual(tree.topLevelItem(1).child(0).child(0).child(0).text(0), "beta")

    def test_settings_popup(self):
        """Verify cancellation, recovery, permission reset and storage after restart."""
        from dialogs import SettingsDialog, apply_colours
        folder, audit = prepare(self.settings, self.paths, True)
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        self.addCleanup(self.app.setStyleSheet, STYLE)
        key = "permissions/consoleBrowser"
        self.settings.setValue(key, "no")
        dialog = SettingsDialog(window)
        dialog.reset.setChecked(True)
        dialog.colours.setCurrentText("Blue")
        dialog.reject()
        self.assertEqual(self.settings.value(key), "no")
        self.assertFalse(self.settings.contains("ui/colours"))
        dialog = SettingsDialog(window)
        dialog.reset.setChecked(True)
        dialog.colours.setCurrentText("Blue")
        config = folder.parent / "alternative"
        config.mkdir()
        dialog.fields[0].setText(str(config))
        dialog.fields[1].setText(str(config))
        dialog.submit.click()
        self.assertIn("audit.sqlite", dialog.error.text())
        self.assertFalse((config / "audit.sqlite").exists())
        self.assertEqual(self.settings.value(key), "no")
        self.assertEqual(self.settings.value("storage/config"), str(folder))
        from storage import AuditTrail
        new = AuditTrail(config / "audit.sqlite", True)
        dialog.submit.click()
        self.assertEqual(dialog.result(), QDialog.Accepted)
        self.assertFalse(self.settings.contains(key))
        self.assertEqual(window.audit.path, audit.path)
        self.assertEqual(window.folder, folder)
        self.assertIn("#22569a", self.app.styleSheet())
        self.app.setStyleSheet(STYLE)
        apply_colours(self.settings)
        self.assertIn("#22569a", self.app.styleSheet())
        self.assertEqual(startup(self.settings)[1].path, new.path)
        self.assertEqual(startup(self.settings)[0], config)
        self.assertFalse(SettingsDialog(window).reset.isEnabled())

    def test_desktop_menus(self):
        """Exercise the menu actions with local files and a browser substitute."""
        from panels import AddAppDialog
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "sample.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=one\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        menus = window.menuBar().actions()
        self.assertEqual([action.text() for action in menus], ["File", "Scripts", "Help"])
        files, scripts, help_menu = [action.menu() for action in menus]
        with patch("workspace.SettingsDialog.exec") as popup:
            files.actions()[-1].trigger()
            popup.assert_called_once()
        with patch("workspace.AboutDialog.exec") as about:
            help_menu.actions()[-1].trigger()
            about.assert_called_once()
        with patch("workspace.webbrowser.open_new_tab", return_value=True) as browser:
            help_menu.actions()[0].trigger()
            guide = Path(__file__).resolve().parents[1] / "source" / "WizardHelp.html"
            browser.assert_called_once_with(guide.as_uri())
            self.assertIn("Desktop user guide", guide.read_text(encoding="utf-8"))
        add = AddAppDialog(window)
        add.name.setText("one")
        add.submit.click()
        self.assertTrue(add.error.text())
        add.name.setText("two")
        add.submit.click()
        self.assertEqual(window.sites["example"].apps, ["one", "two"])
        script = folder / "example.paw"
        script.write_text("log('sample')", encoding="utf-8")
        with patch("panels.Editor.choose_file", side_effect=["", str(script)]):
            scripts.actions()[1].trigger()
            self.assertFalse(window.windows)
            scripts.actions()[1].trigger()
        dock, _ = next(iter(window.windows.values()))
        editor = dock.widget()
        self.assertEqual(editor.source.toPlainText(), "log('sample')")
        self.assertTrue(editor.source.document().isModified())
        self.assertFalse((window.library / script.name).exists())
        editor.source.document().setModified(False)
        window.close()
        restored = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(restored.close)
        self.assertEqual(restored.sites["example"].apps, ["one", "two"])

    def test_default_deployment(self):
        """Install the template once. Keep user edits and respect a move on restart."""
        from script_library import DJANGO_DEPLOY
        folder, audit = prepare(self.settings, self.paths, True)
        window = Workspace(self.settings, folder, audit, online=False)
        path = window.library / DJANGO_DEPLOY
        template = Path(__file__).resolve().parents[1] / "pyAnyWizard" / "default_scripts" / DJANGO_DEPLOY
        self.assertEqual(path.read_bytes(), template.read_bytes())
        self.assertTrue(window.open_view("Editor", item=DJANGO_DEPLOY).widget().check())
        window.close()
        path.write_text("# local copy", encoding="utf-8")
        restored = Workspace(self.settings, folder, audit, online=False)
        self.assertEqual(path.read_text(), "# local copy")
        restored.close()
        path.rename(path.with_name("custom.paw"))
        reopened = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(reopened.close)
        self.assertFalse(path.exists())

    def test_existing_deployment(self):
        """Preserve a deployment script that predates the supplied template."""
        folder, audit = prepare(self.settings, self.paths, True)
        script = folder / "scripts" / "Django" / "deploy.paw"
        script.parent.mkdir(parents=True)
        script.write_bytes(b"# existing")
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        self.assertEqual(script.read_bytes(), b"# existing")

    def test_deploy_order(self):
        """Check the bundled template with a test console. Stop before reload on each failure."""
        from script_engine import Engine, Program, WizardError
        from unittest.mock import Mock
        _, audit = prepare(self.settings, self.paths, True)
        root = Path(__file__).resolve().parents[1] / "pyAnyWizard/default_scripts"
        template = Program(root, "Django/deploy.paw")

        # Test each command separately to detect a reload after a failed step.
        for index in range(3):
            actions = Mock(spec=["bind", "execute", "reload"])
            actions.bind.return_value = "23"
            actions.execute.side_effect = [(b"", 0)] * index + [(b"failed", 1)]
            engine = Engine(template, audit, actions, "example", "portal", "main", ask=Mock(return_value=True))
            with self.assertRaises(WizardError):
                engine.run("Check deployment failure")
            self.assertEqual(actions.execute.call_count, index + 1)
            actions.bind.assert_called_once()
            actions.reload.assert_not_called()

    def test_script_help_pages(self):
        """Check the offline lesson order and validate the examples without execution."""
        folder = Path(__file__).resolve().parents[1] / "source"
        topics = ("PythonScripts", "ScriptResults", "ScriptGlobals", "ScriptControl",
                  "ScriptCalls", "ScriptInputs", "ScriptCommands", "ScriptReference")
        for index, topic in enumerate(topics):
            html = (folder / (topic + ".html")).read_text(encoding="utf-8")
            self.assertIn('href="WizardHelp.html"', html)

            # Each lesson must link to the next page until the reader reaches the reference.
            if index + 1 < len(topics):
                self.assertIn(f'href="{topics[index + 1]}.html">Next', html)
            source = (folder / (topic + ".rst")).read_text(encoding="utf-8")
            for block in source.split(".. code-block:: python\n\n")[1:]:
                example = re.split(r"\n(?=\S)", block, maxsplit=1)[0]
                validate(topic, dedent(example))

    def test_editor_language_help(self):
        """Open the local language topic from an offline editor and keep the draft."""
        window = Workspace(self.settings, *prepare(self.settings, self.paths, True), online=False)
        self.addCleanup(window.close)
        editor = window.open_view("Editor").widget()
        editor.source.insertPlainText("# draft")
        self.addCleanup(editor.source.document().setModified, False)
        guide = Path(__file__).resolve().parents[1] / "source" / "WizardHelp.html"
        self.assertIn('href="PythonScripts.html"', guide.read_text(encoding="utf-8"))
        guide = guide.with_name("PythonScripts.html")
        self.assertIn("Open a console and send commands", guide.read_text(encoding="utf-8"))
        self.assertEqual(editor.help_button.toolTip(), "Script language help")
        self.assertFalse(editor.help_button.icon().isNull())
        with patch("workspace.webbrowser.open_new_tab", return_value=True) as browser:
            editor.help_button.click()
            browser.assert_called_once_with(guide.as_uri())
        self.assertTrue(editor.source.document().isModified())
        self.assertEqual(editor.source.toPlainText(), "# draft")

    def test_create_script_menu(self):
        """Open two blank editors and save one without changing the other draft."""
        folder, audit = prepare(self.settings, self.paths, True)
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        create = window.menuBar().actions()[1].menu().actions()[0]
        create.trigger()
        first = next(iter(window.windows.values()))[0].widget()
        self.addCleanup(first.source.document().setModified, False)
        first.source.insertPlainText("# draft")
        create.trigger()
        self.assertEqual(len(window.windows), 2)
        second = list(window.windows.values())[1][0].widget()
        self.assertEqual(second.name.text(), "")
        self.assertEqual(second.source.toPlainText(), "")
        self.assertEqual(list(window.library.rglob("*.paw")), [window.library / "Django/deploy.paw"])
        second.name.setText("new.paw")
        second.source.insertPlainText("# new")
        second.save()
        self.assertEqual((window.library / "new.paw").read_bytes(), b"# new")
        self.assertEqual(first.source.toPlainText(), "# draft")
        self.assertTrue(first.source.document().isModified())

    def test_script_folders(self):
        """Check nested folders, duplicate names, a move and restoration of the selected file."""
        from panels import ExportDialog
        from script_library import LibraryDialog, script_names
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=one\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        window.show()
        self.app.processEvents()
        window.select_navigation("Scripts")
        tree = window.script_list
        (window.library / "check.paw").write_text("# root")
        dialog = LibraryDialog(tree)
        dialog.path.setText("Deploy/Checks")
        dialog.submit.click()
        self.assertEqual(dialog.result(), QDialog.Accepted)
        self.assertEqual(tree.prefix(), "Deploy/Checks/")
        window.create_script()
        editor = next(iter(window.windows.values()))[0].widget()
        self.assertEqual(editor.name.text(), "Deploy/Checks/")
        editor.name.insert("check.paw")
        editor.source.setPlainText("# nested")
        editor.save()
        original = "Deploy/Checks/check.paw"
        self.assertEqual(tree.currentItem().text(0), "check.paw")
        self.assertEqual(script_names(window.library), ["check.paw", original, "Django/deploy.paw"])
        review = TargetDialog(window, "Scripts", "example", "one")
        review.item.setCurrentText(original)
        review.apply()
        preview = window.open_view(*review.target).widget()
        self.assertEqual(preview.output.toPlainText(), "# nested")
        editor.source.appendPlainText("# draft")
        self.addCleanup(editor.source.document().setModified, False)
        move = LibraryDialog(tree, source="Deploy")
        move.path.setText("Release")
        move.submit.click()
        renamed = "Release/Checks/check.paw"
        self.assertEqual(editor.name.text(), renamed)
        self.assertIn("# draft", editor.source.toPlainText())
        self.assertEqual(preview.spec["item"], renamed)
        self.assertTrue(preview.parentWidget().windowTitle().endswith(renamed))
        export = ExportDialog(window)
        export.source.setCurrentText("Library · " + renamed)
        destination = folder / "copy.paw"
        with patch("panels.QFileDialog.getSaveFileName", return_value=(str(destination), "")):
            export.submit.click()
        self.assertEqual(destination.read_text(), "# nested")
        from PySide6.QtWidgets import QMessageBox
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            editor.save()
        tree.folders["Release/Checks"].setExpanded(True)
        tree.folders["Release"].setExpanded(False)
        window.close()
        restored = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(restored.close)
        restored.show()
        self.app.processEvents()
        self.assertFalse(restored.script_list.folders["Release"].isExpanded())
        self.assertTrue(restored.script_list.folders["Release/Checks"].isExpanded())
        reopened = next(iter(restored.windows.values()))[0].widget()
        self.assertEqual(reopened.name.text(), renamed)
        self.assertIn("# draft", reopened.source.toPlainText())
        self.assertEqual((restored.library / "check.paw").read_text(), "# root")

    def test_script_paths(self):
        """Reject paths outside the library and prevent a move from replacing a script."""
        from script_library import LibraryDialog, library_path, script_names
        folder, audit = prepare(self.settings, self.paths, True)
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        editor = window.open_view("Editor").widget()
        editor.source.setPlainText("# nested")
        editor.name.setText("A/B/run.paw")
        editor.save()
        root = window.library
        existing = root / "run.paw"
        existing.write_text("# original")
        move = LibraryDialog(window.script_list, source="A/B/run.paw")
        move.path.setText("run.paw")
        move.submit.click()
        self.assertIn("already exists", move.error.text())
        self.assertEqual(existing.read_text(), "# original")

        # Reject absolute names, traversal and paths that could change on Windows.
        for path in ("../run.paw", "A/../run.paw", "/run.paw", "C:/run.paw", "A//run.paw"):
            with self.assertRaises(ValueError):
                library_path(root, path)
        try:
            (root / "linked").symlink_to(folder, target_is_directory=True)

        # Some operating systems require extra permission to create a link.
        except OSError:
            return
        editor.name.setText("linked/out.paw")
        editor.save()
        self.assertFalse((folder / "out.paw").exists())
        self.assertEqual(script_names(root), ["A/B/run.paw", "Django/deploy.paw", "run.paw"])

    def test_script_export_menu(self):
        """Check library and editor exports, including cancellation and line endings."""
        from panels import ExportDialog
        folder, audit = prepare(self.settings, self.paths, True)
        window = Workspace(self.settings, folder, audit, online=False)
        (window.library / "Django").rename(folder / "template")
        self.addCleanup(window.close)
        scripts = window.menuBar().actions()[1].menu()
        self.assertEqual([item.text() for item in scripts.actions()], ["Create script", "Import…", "Export…", "New folder…"])
        self.assertFalse(ExportDialog(window).submit.isEnabled())
        script = window.library / "example.paw"
        original = b"# example\r\nlog('test')\r\n"
        script.write_bytes(original)
        destination = folder / "copy.paw"
        choice = (str(destination), "Scripts (*.paw)")

        def submit_export():
            """Confirm the selected source in the open export dialog."""
            self.app.activeModalWidget().submit.click()

        with patch("panels.QFileDialog.getSaveFileName", return_value=choice):
            QTimer.singleShot(0, submit_export)
            scripts.actions()[2].trigger()
            self.assertEqual(destination.read_bytes(), original)
            editor = window.open_view("Editor").widget()
            editor.import_file(script)
            self.assertEqual(editor.script_bytes(), original)
            editor.source.appendPlainText("# edited")
            dialog = ExportDialog(window)
            self.assertEqual(dialog.source.count(), 2)
            dialog.submit.click()
            self.assertIn(b"# edited", destination.read_bytes())
            self.assertTrue(editor.source.document().isModified())
            self.assertEqual(script.read_bytes(), original)
        with patch("panels.QFileDialog.getSaveFileName", return_value=("", "")):
            dialog = ExportDialog(window)
            dialog.source.setCurrentIndex(1)
            dialog.submit.click()
            self.assertIn(b"# edited", destination.read_bytes())
        editor.source.document().setModified(False)

    def test_file_limits(self):
        """Check the server root fallback, listing limit and safe preview size."""
        from explorer import FileTask
        from unittest.mock import Mock
        account = Mock()
        account.read_resource.return_value = {"source_directory": "/srv/app"}
        account.directory_tree.return_value = [f"folder/file{i}" for i in range(1000)]
        result = FileTask(account, "portal", "", "", "list", "").read()
        self.assertEqual(result["entries"], {"folder": True})
        self.assertTrue(result["limited"])
        preview = FileTask(account, "portal", "/srv/app", "/srv/app/file", "preview", "")
        account.file_chunks.return_value = (block for block in [b"x" * 65536, b"y"])
        result = preview.read()
        self.assertTrue(result["limited"])
        self.assertEqual(len(result["text"]), 65536)
        account.file_chunks.return_value = (block for block in [b"a\x00b"])
        self.assertIn("Binary", preview.read()["error"])

    def test_file_explorer(self):
        """Browse two roots, preview text and download bytes without modifying the server."""
        from PySide6.QtCore import QThreadPool
        from unittest.mock import MagicMock
        import requests
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=portal\n[GitHub]\n")
        (folder / "profiles.json").write_text('{"example":{"portal":{"main":{"Remote directory":"/srv/site"}}}}')
        window = Workspace(self.settings, folder, audit, online=False)
        window.online = True
        site = window.sites["example"]

        def drain():
            """Wait for the explorer worker and deliver its queued result."""
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2000))
            self.app.processEvents()

        listing = MagicMock(status_code=200)
        listing.json.return_value = ["/srv/site/folder/a #1.txt", "/srv/site/folder/",
                                     "/srv/site/manage.py", "/etc/passwd", "../other"]
        with patch("requests.get", return_value=listing) as get:
            pane = window.open_view("File explorer", "example", "portal").widget()
            drain()
            self.assertEqual(get.call_args.kwargs["params"], {"path": "/srv/site"})
            self.assertTrue(get.call_args.args[0].endswith("/files/tree/"))
        self.assertEqual(pane.files.topLevelItemCount(), 2)
        self.assertFalse(pane.up.isEnabled())
        with patch.object(site.account, "directory_tree", side_effect=[["a #1.txt", "b.txt"], []]) as read:
            pane.activate(pane.files.topLevelItem(0), 0)
            drain()
            self.assertEqual(pane.folder, "/srv/site/folder")
            pane.search.setText("#1")
            self.assertTrue(pane.files.topLevelItem(1).isHidden())
            account = window.open_view("File explorer", "example").widget()
            drain()
            self.assertEqual(account.folder, "/home/example")
            pane.path.setText("/srv/site/../other")
            pane.reload()
            drain()
            self.assertEqual(read.call_count, 2)
            self.assertEqual(pane.folder, "/srv/site/folder")
        pane.files.setCurrentItem(pane.files.topLevelItem(0))
        self.assertTrue(pane.open_file.isEnabled())
        response = MagicMock(status_code=200)
        response.__enter__.return_value = response
        response.iter_content.return_value = [b"sample\n"]
        destination = folder / "copy.txt"
        with patch("requests.get", return_value=response) as get:
            pane.open_file.click()
            drain()
            self.assertTrue(get.call_args.args[0].endswith("/files/path/srv/site/folder/a%20%231.txt"))
            self.assertEqual(pane.preview.toPlainText(), "sample\n")
            with patch("explorer.QFileDialog.getSaveFileName", return_value=("", "")):
                pane.download.click()
                get.assert_called_once()
            with patch("explorer.QFileDialog.getSaveFileName", return_value=(str(destination), "")):
                pane.download.click()
                drain()
                self.assertEqual(destination.read_bytes(), b"sample\n")
                response.iter_content.side_effect = requests.Timeout()
                pane.download.click()
                drain()
                self.assertIn("Cannot read", pane.status.text())
                self.assertEqual(destination.read_bytes(), b"sample\n")
        window.close()
        restored = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(restored.close)
        saved = next(iter(restored.windows.values()))[0].widget()
        self.assertEqual(saved.path.text(), "/srv/site/folder")
        self.assertEqual(saved.search.text(), "#1")
        self.assertFalse(saved.refresh.isEnabled())
        self.assertFalse(saved.preview.toPlainText())

    def test_navigation_views(self):
        """Switch between the tree and scripts. Restore the selected view after a restart."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "sample.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=one\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        (window.library / "Django").rename(folder / "template")
        window.show()
        self.app.processEvents()
        self.assertEqual(list(window.navigation_actions), ["Installations", "Scripts"])
        self.assertEqual(window.navigation_bar.orientation(), Qt.Vertical)
        self.assertLess(window.navigation_bar.geometry().right(), window.navigation_stack.x())
        window.tree.topLevelItem(0).setExpanded(False)
        library = window.navigation_actions["Scripts"]
        button = window.navigation_bar.widgetForAction(library)
        self.assertEqual(button.toolTip(), "Scripts")
        button.click()
        self.assertTrue(window.script_list.isVisible())
        self.assertFalse(window.tree.isVisible())
        self.assertFalse(window.windows)
        self.assertFalse(window.script_list.topLevelItem(0).flags() & Qt.ItemIsEnabled)
        (window.library / "sample.paw").write_text("# sample")
        button.click()
        self.app.processEvents()
        self.assertTrue(button.isVisible())
        self.assertFalse(window.navigation_stack.isVisible())
        button.click()
        window.script_list.setCurrentItem(window.script_list.topLevelItem(0))
        QTest.keyClick(window.script_list, Qt.Key_Return)
        self.app.processEvents()
        dock, _ = next(iter(window.windows.values()))
        self.assertEqual(dock.widget().source.toPlainText(), "# sample")
        window.navigation_actions["Installations"].trigger()
        self.assertFalse(window.tree.topLevelItem(0).isExpanded())
        self.assertTrue(dock.isVisible())
        button.click()
        window.close()
        restored = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(restored.close)
        restored.show()
        self.app.processEvents()
        self.assertTrue(restored.navigation_actions["Scripts"].isChecked())
        self.assertTrue(restored.script_list.isVisible())
        self.assertEqual(restored.script_list.topLevelItem(0).text(0), "sample.paw")
        self.assertEqual(len(restored.windows), 1)

    def test_navigation_corners(self):
        """Keep the installation panel against the toolbar after restoring older dock layouts."""
        from PySide6.QtCore import Qt
        workspace = prepare(self.settings, self.paths, True)
        window = Workspace(self.settings, *workspace, online=False)
        window.show()
        top = window.open_view("Editor")
        bottom = window.open_view("Editor")
        window.addDockWidget(Qt.TopDockWidgetArea, top)
        window.addDockWidget(Qt.BottomDockWidgetArea, bottom)
        legacy = window.open_view("Editor")
        window.addDockWidget(Qt.LeftDockWidgetArea, legacy)
        window.setCorner(Qt.TopLeftCorner, Qt.TopDockWidgetArea)
        window.setCorner(Qt.BottomLeftCorner, Qt.BottomDockWidgetArea)
        self.app.processEvents()
        window.close()
        restored = Workspace(self.settings, *workspace, online=False)
        self.addCleanup(restored.close)
        restored.show()
        for expanded in (True, False, True):
            restored.set_navigation(expanded)
            self.app.processEvents()
            self.assertEqual(restored.sidebar.y(), restored.toolbar.geometry().bottom() + 1)
            self.assertEqual(restored.sidebar.geometry().bottom(), restored.statusBar().y() - 1)
            for dock, spec in restored.windows.values():
                self.assertGreater(dock.x(), restored.sidebar.geometry().right())

    def test_navigation_and_layouts(self):
        """Collapse the full-height tree and arrange the same live widgets in four layouts."""
        from PySide6.QtCore import Qt
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=portal\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        window.resize(1250, 830)
        window.show()
        window.update_layout_menu()
        self.assertFalse(window.layout_actions["Cascade"].isEnabled())
        editor = window.open_view("Editor")
        review = window.open_view("Audit trail", "example", "portal")
        first = window.open_view("Console", "example", "portal", "7")
        second = window.open_view("Console", "example", "portal", "8")
        window.deliver(first.objectName(), {"text": "saved output"})
        window.tabifyDockWidget(first, second)
        self.app.processEvents()
        panes = [editor, review, first, second]
        window.update_layout_menu()
        window.layout_actions["Tiled"].trigger()
        self.app.processEvents()
        self.assertAlmostEqual(first.x(), editor.x(), delta=2)
        self.assertAlmostEqual(review.x(), second.x(), delta=2)
        self.assertGreater(first.y(), editor.y())
        self.assertGreater(second.x(), first.x())
        height = window.sidebar.height()
        width = window.sidebar.width()
        window.nav_toggle.click()
        self.app.processEvents()
        self.assertLess(window.sidebar.width(), width)
        self.assertEqual(window.sidebar.height(), height)
        self.assertFalse(window.tree.isVisible())
        self.assertTrue(window.nav_toggle.isVisible())
        self.assertEqual(window.dockWidgetArea(window.sidebar), Qt.LeftDockWidgetArea)
        window.layout_actions["Cascade"].trigger()
        self.app.processEvents()
        for lower, upper in zip(panes, panes[1:]):
            self.assertTrue(lower.isFloating())
            self.assertLess(upper.x(), lower.x())
            self.assertGreater(upper.y(), lower.y())
        window.layout_actions["Consoles below"].trigger()
        self.app.processEvents()
        self.assertTrue(all(not pane.isFloating() for pane in panes))
        self.assertEqual(first.y(), second.y())
        self.assertGreater(first.y(), review.y())
        window.layout_actions["Audit on right"].trigger()
        self.app.processEvents()
        self.assertGreater(review.x(), first.x())
        self.assertGreater(review.height(), first.height())
        self.assertEqual(first.widget().output.toPlainText(), "saved output")
        window.close()
        restored = Workspace(self.settings, folder, audit, online=False)
        restored.show()
        self.app.processEvents()
        self.assertFalse(restored.tree.isVisible())
        self.assertEqual(restored.sidebar.width(), 32)
        self.assertEqual(len(restored.windows), 4)
        restored.show_navigation.trigger()
        self.app.processEvents()
        self.assertTrue(restored.tree.isVisible())
        self.assertAlmostEqual(restored.sidebar.width(), width, delta=5)
        restored.close()

    def test_editor_diagnostics(self):
        """Check the correction, focus and cursor position for each type of error."""
        window = Workspace(self.settings, *prepare(self.settings, self.paths, True), online=False)
        self.addCleanup(window.close)
        editor = window.open_view("Editor").widget()
        window.show()
        window.activateWindow()
        self.app.processEvents()
        source = editor.source
        source.setPlainText('python = Console("python")' + "\n" * 70 + 'python.run  = python("...")')
        editor.name.setFocus()
        self.assertFalse(editor.check())
        self.app.processEvents()
        self.assertIn('result = python.run("...")', editor.note.text())
        self.assertIn("SyntaxError: cannot assign to method 'python.run'", editor.note.text())
        self.assertTrue(source.hasFocus())
        self.assertEqual(source.textCursor().blockNumber(), 70)
        self.assertTrue(source.viewport().rect().intersects(source.cursorRect()))

        prefix = 'log("é🚀"); '
        for code, line, column, offset in (
            ("x = 1\nx = )", 2, 5, 4),
            ("if True:\n    break", 2, 5, 4),
            (prefix + "missing()", 1, len(prefix) + 1, len(prefix) + 1),
        ):
            with self.subTest(code=code):
                source.setPlainText(code)
                self.assertFalse(editor.check())
                self.assertIn(f"Line {line}, column {column}", editor.note.text())
                self.assertEqual(source.textCursor().blockNumber(), line - 1)
                self.assertEqual(source.textCursor().positionInBlock(), offset)
        for code, message in (
            ("if True:\nlog('test')", "IndentationError: expected an indented block"),
            ("x = )", "SyntaxError: unmatched ')'"),
            ("log(x=1, x=2)", "SyntaxError: keyword argument repeated: x"),
            ("missing()", "NameError: function 'missing' is not defined"),
            ("python.rnu('test')", "AttributeError: 'python' has no callable attribute 'rnu'"),
        ):
            with self.subTest(code=code):
                source.setPlainText(code)
                self.assertFalse(editor.check())
                self.assertIn(message, editor.note.text())
        source.setPlainText('python = Console("python")\nresult = python.run("print(1)")')
        self.assertTrue(editor.check())

    def test_script(self):
        """Check syntax errors and save a valid script without executing it."""
        window = Workspace(self.settings, *prepare(self.settings, self.paths, True), online=False)
        editor = window.open_view("Editor").widget()
        editor.name.setText("check.paw")
        editor.source.setPlainText("if")
        editor.save()
        self.assertFalse((window.library / "check.paw").exists())
        editor.source.setPlainText("raise RuntimeError()")
        editor.save()
        self.assertEqual((window.library / "check.paw").read_text(), "raise RuntimeError()")
        window.close()

    def test_inventory(self):
        """Load API data in a worker and route output to the original session."""
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\n[GitHub]\n")
        from PySide6.QtCore import QThreadPool
        payloads = [[{"domain_name": "sample.example"}],
                    [{"name": "shell", "id": 7, "executable": "bash"}],
                    {"daily_cpu_limit_seconds": 10}, [], {"output": "working\rHello\x1b[K"}]
        with patch("installations.PyAnyWhere.read_resource", side_effect=payloads) as api:
            window = Workspace(self.settings, folder, audit)
            self.assertTrue(QThreadPool.globalInstance().waitForDone(1500))
            self.app.processEvents()
            self.assertEqual(window.sites["example"].apps, ["sample.example"])
            target = TargetDialog(window, "Console")
            target.apply()
            panel = window.open_view(*target.target).widget()
            self.assertTrue(QThreadPool.globalInstance().waitForDone(1500))
            self.app.processEvents()
            self.assertEqual(panel.output.toPlainText(), "Hello")
            self.assertEqual(api.call_args.args[0], "consoles/7/get_latest_output")
            self.assertEqual(api.call_count, 5)
            window.close()

        restored = Workspace(self.settings, folder, audit, online=False)
        saved = next(iter(restored.windows.values()))[0].widget()
        self.assertEqual(saved.output.toPlainText(), "Hello")
        self.assertIn("Saved output", saved.state.text())
        self.assertFalse(saved.read.isEnabled())
        restored.close()

    def test_console_cache(self):
        """Retain a styled screen across overlapping reads, failures and dock closure."""
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        dock = window.open_view("Console", "example", "portal", "7")
        window.deliver(dock.objectName(), {"text": "\x1b[31mfirst line\r\nnext"})
        window.deliver(dock.objectName(), {"text": "next line"})
        dock.close()
        other = window.open_view("Console", "example", "portal", "8").widget()
        self.assertEqual(other.output.toPlainText(), "")
        restored = window.open_view("Console", "example", "portal", "7")
        pane = restored.widget()
        self.assertEqual(pane.output.toPlainText(), "first line\nnext line")
        self.assertEqual(pane.output.screen.buffer[1][0].fg, "red")
        window.deliver(restored.objectName(), {})
        self.assertIn("Refresh failed", pane.state.text())
        self.assertEqual(pane.output.toPlainText(), "first line\nnext line")
        window.deliver(restored.objectName(), {"text": "next line!"})
        self.assertEqual(pane.output.toPlainText(), "first line\nnext line!")
        window.close()

    def test_profiles(self):
        """Preserve the selected app profile through a workspace restart."""
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        panel = window.open_view("App settings", "example", "portal").widget()
        panel.name.setCurrentText("upgrade")
        panel.fields["Virtual environment"].setText("/home/example/env")
        panel.save()
        window.close()
        restored = Workspace(self.settings, folder, audit, online=False)
        view = next(iter(restored.windows.values()))[0].widget()
        self.assertEqual(view.name.currentText(), "upgrade")
        self.assertEqual(view.fields["Virtual environment"].text(), "/home/example/env")
        restored.close()

    def test_toolbar(self):
        """Check that toolbar commands use their selected targets."""
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "sample.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=one,two\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        window.show()
        window.toolbar.actions()[3].trigger()
        dock, spec = next(iter(window.windows.values()))
        self.assertEqual(spec["kind"], "Editor")
        self.assertEqual(spec["site"], "")
        dock.close()
        QTimer.singleShot(0, self.choose_second_app)
        window.toolbar.actions()[1].trigger()
        dock, spec = next(iter(window.windows.values()))
        self.assertEqual(spec["app"], "two")
        window.close()

    def choose_second_app(self):
        """Submit a specific app from the audit dialog."""
        dialog = self.app.activeModalWidget()
        dialog.app.setCurrentText("two")
        dialog.submit.click()

    def test_console_controls(self):
        """Render cursor movement, erase, carriage return and DEC line drawing."""
        from terminal import TerminalView
        view = TerminalView()
        view.display_snapshot("old\x1b[2J\x1b[Hfirst\r\nwaiting\rOK\x1b[K\x1b[1;2HX")
        self.assertEqual(view.toPlainText(), "fXrst\nOK")
        view.display_snapshot("\x1b[2J\x1b[H\x1b(0lqqk\x1b(B")
        self.assertEqual(view.toPlainText(), "┌──┐")

    def test_console_attributes(self):
        """Keep colour and underline through a split escape sequence until reset."""
        from terminal import TerminalView, PALETTE, FOREGROUND
        view = TerminalView()
        view.display_snapshot("prefix\x1b[4;3")
        tail = "fix\x1b[4;31mred\x1b[0m!"
        self.assertTrue(view.display_snapshot(tail))
        view.display_snapshot(tail)
        self.assertEqual(view.toPlainText(), "prefixred!")
        cursor = view.textCursor()
        cursor.setPosition(7)
        self.assertTrue(cursor.charFormat().fontUnderline())
        self.assertEqual(cursor.charFormat().foreground().color().name(), PALETTE["red"])
        cursor.setPosition(10)
        self.assertEqual(cursor.charFormat().foreground().color().name(), FOREGROUND)
        self.assertFalse(cursor.charFormat().fontUnderline())
        self.assertFalse(view.display_snapshot("new snapshot"))
        self.assertEqual(view.toPlainText(), "new snapshot")

    def test_missing_console(self):
        """Keep history after a missing session and allow input after a verified read."""
        import requests
        from installations import Snapshot
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        pane = window.open_view("Console", "example", "portal", "7").widget()
        pane.site.consoles = [{"id": 7}, {"id": 8}]
        window.online = True
        key = pane.spec["id"]
        window.deliver(key, {"text": "saved"})
        job = Snapshot(pane.site, 7, key)
        job.response.ready.connect(window.deliver)
        response = requests.Response()
        response.status_code = 404
        missing = requests.HTTPError(response=response)
        replies = [requests.Timeout(), missing, [{"id": 7}], {"id": 7},
                   missing, [{"id": 8}], missing, {"output": "saved!"}]
        with patch.object(pane.site.account, "read_resource", side_effect=replies), patch.object(
                pane.site.account, "send_line") as send:
            job.run()
            self.assertIn("Cannot connect", pane.state.text())
            self.assertFalse(pane.missing)
            job.run()
            self.assertIn("browser", pane.state.text())
            self.assertFalse(pane.missing)
            job.run()
            self.assertIn("History — Read only", pane.state.text())
            self.assertFalse(pane.browser.isHidden())
            self.assertEqual(pane.site.consoles, [{"id": 8}])
            self.assertEqual(pane.output.toPlainText(), "saved")
            self.assertFalse(pane.command.isEnabled())
            window.submit_command(pane)
            send.assert_not_called()
            job.run()
            self.assertTrue(pane.command.isEnabled())
            self.assertTrue(pane.browser.isHidden())
            self.assertEqual(pane.output.toPlainText(), "saved!")
            send.assert_not_called()

    def management_workspace(self):
        """Open two views of the same simulated server console with saved output."""
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=portal\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        site = window.sites["example"]
        site.consoles = [dict(id=7, name="Shell", executable="bash"), dict(id=9, name="Other", executable="bash")]
        panes = [window.open_view("Console", "example", "portal", "7").widget() for _ in range(2)]
        window.online = True
        for pane in panes:
            window.deliver(pane.spec["id"], {"text": "Saved output\r\n$ "})
        return window, panes

    def test_rename_console(self):
        """Rename all views, restore the name and clear it without changing the audit trail."""
        from panels import ConsoleActionDialog
        window, panes = self.management_workspace()
        panes[0].command.setText("unfinished")
        names = iter(["Deployment", ""])

        def save_name(dialog):
            """Supply the next local name for the selected console."""
            dialog.name.setText(next(names))
            return QDialog.Accepted

        with patch.object(ConsoleActionDialog, "exec", save_name):
            panes[0].rename.trigger()
        for dock, spec in window.windows.values():
            self.assertIn("Deployment · bash #7", dock.windowTitle())
            self.assertTrue(dock.widget().live)
        self.assertEqual(panes[0].command.text(), "unfinished")
        picker = TargetDialog(window, "Console")
        self.assertEqual(picker.item.itemText(0), "Deployment · bash #7")
        self.assertEqual(window.sites["example"].consoles[0]["name"], "Shell")
        self.assertFalse(window.audit.entries("example", "portal"))
        window.close()
        restored = Workspace(self.settings, window.folder, window.audit, online=False)
        self.addCleanup(restored.close)
        dock, spec = next(iter(restored.windows.values()))
        self.assertIn("Deployment · bash #7", dock.windowTitle())
        with patch.object(ConsoleActionDialog, "exec", save_name):
            dock.widget().rename.trigger()
        self.assertIn("Shell · bash #7", dock.windowTitle())
        self.assertFalse(window.audit.entries("example", "portal"))

    def test_terminate_console(self):
        """Cancel, dismiss and confirm a termination. Retain two read-only views across restart."""
        from PySide6.QtCore import QThreadPool
        from PySide6.QtWidgets import QDialogButtonBox, QLabel
        import requests
        window, panes = self.management_workspace()
        site = panes[0].site
        reply = requests.Response()
        reply.status_code = 204
        labels = []

        def cancel():
            """Record the displayed target and select the default button."""
            dialog = QApplication.activeModalWidget()
            labels.extend(label.text() for label in dialog.findChildren(QLabel))
            button = dialog.buttons.button(QDialogButtonBox.Cancel)
            labels.append(button.isDefault())
            button.click()

        def confirm():
            """Select the explicit termination button."""
            QApplication.activeModalWidget().submit.click()

        with patch("requests.delete", return_value=reply) as delete, patch.object(
                site.account, "read_resource", return_value=site.consoles) as inventory:
            for callback in (cancel, self.cancel):
                QTimer.singleShot(0, callback)
                panes[0].terminate.trigger()
                delete.assert_not_called()
                self.assertTrue(panes[0].live)
            self.assertIn("example", labels)
            self.assertIn("portal", labels)
            self.assertIn("Shell · bash #7", labels)
            self.assertTrue(labels[-1])
            QTimer.singleShot(0, confirm)
            panes[0].terminate.trigger()
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2000))
            self.app.processEvents()
            delete.assert_called_once()
            self.assertEqual(delete.call_args.args[0], "https://www.pythonanywhere.com/api/v0/user/example/consoles/7/")
            self.assertFalse(delete.call_args.kwargs["allow_redirects"])
            inventory.assert_called_once_with("consoles")
        self.assertEqual([record["id"] for record in site.consoles], [9])
        for pane in panes:
            window.deliver(pane.spec["id"], {"text": "late reply"})
            self.assertFalse(pane.live)
            self.assertFalse(pane.terminate.isEnabled())
            self.assertFalse(pane.read.isEnabled())
            self.assertIn("Saved output", pane.output.toPlainText())
            self.assertIn("History", pane.state.text())
        self.assertEqual(window.audit.entries("example", "portal")[-1]["status"], "terminated")
        window.close()
        restored = Workspace(self.settings, window.folder, window.audit, online=False)
        self.addCleanup(restored.close)
        for dock, spec in restored.windows.values():
            self.assertTrue(spec["session"]["terminated"])
            self.assertFalse(dock.widget().command.isEnabled())
            self.assertIn("Saved output", dock.widget().output.toPlainText())

    def test_termination_timeout(self):
        """Check both endpoints after an uncertain DELETE and leave the console available."""
        from panels import ConsoleActionDialog
        from PySide6.QtCore import QThreadPool
        import requests
        window, panes = self.management_workspace()
        site = panes[0].site
        with patch.object(ConsoleActionDialog, "exec", return_value=QDialog.Accepted), patch(
                "requests.delete", side_effect=requests.Timeout) as delete, patch.object(
                site.account, "read_resource", side_effect=[site.consoles, site.consoles[0]]) as check:
            panes[0].terminate.trigger()
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2000))
            self.app.processEvents()
            delete.assert_called_once()
            self.assertEqual([call.args[0] for call in check.call_args_list], ["consoles", "consoles/7"])
        for pane in panes:
            self.assertIn("still exists", pane.notice)
            self.assertTrue(pane.read.isEnabled())
            self.assertFalse(pane.spec["session"].get("terminated"))
        self.assertEqual(window.audit.entries("example", "portal")[-1]["status"], "termination failed")

    def test_browser_permission(self):
        """Check dismissal, both choices, persistence and reset with the real Qt dialog."""
        from dialogs import BrowserConsent
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        pane = window.open_view("Console", "example", "portal", "7").widget()
        pane.spec["session"]["waiting"] = True
        window.online = True
        window.wait_browser(pane)
        key = "permissions/consoleBrowser"

        def answer(choice, remember):
            """Select a real button or dismiss the question from the Qt event loop."""
            dialog = QApplication.activeModalWidget()
            dialog.remember.setChecked(remember)
            actions = {"yes": dialog.submit.click, "no": dialog.no.click, "close": dialog.close}
            actions[choice]()

        from functools import partial
        for choice, remember in (("close", True), ("no", False), ("no", True)):
            QTimer.singleShot(0, partial(answer, choice, remember))
            window.open_browser(pane)
            self.browser.assert_not_called()
            self.assertFalse(window.startup_timers)
            self.assertEqual(self.settings.contains(key), choice == "no" and remember)
        self.assertEqual(self.settings.value(key), "no")
        with patch.object(BrowserConsent, "exec") as prompt:
            window.open_browser(pane)
            prompt.assert_not_called()
            self.browser.assert_not_called()
        window.reset_permission.trigger()
        self.assertFalse(self.settings.contains(key))
        QTimer.singleShot(0, partial(answer, "yes", False))
        window.open_browser(pane)
        self.browser.assert_called_once()
        self.assertFalse(self.settings.contains(key))
        QTimer.singleShot(0, partial(answer, "yes", True))
        window.open_browser(pane)
        self.assertEqual(self.settings.value(key), "yes")
        self.assertEqual(self.browser.call_count, 2)
        with patch.object(BrowserConsent, "exec") as prompt:
            window.open_browser(pane)
            prompt.assert_not_called()
            self.assertEqual(self.browser.call_count, 3)
        window.reset_permission.trigger()
        self.assertFalse(self.settings.contains(key))

    def test_new_console(self):
        """Create one named console from an empty toolbar and wait for browser startup."""
        from PySide6.QtCore import QThreadPool
        from panels import NewConsoleDialog
        import requests
        self.settings.setValue("permissions/consoleBrowser", "yes")
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\n"
            "apps=portal,shop\n[GitHub]\n")
        (folder / "profiles.json").write_text(
            '{"example":{"portal":{"_default":"prod","prod":{"Remote directory":"/srv/portal",'
            '"Local directory":"/private","Virtual environment":"/venv"}}}}')
        window = Workspace(self.settings, folder, audit, online=False)
        window.online = True
        account = window.sites["example"].account
        with patch.object(NewConsoleDialog, "exec", return_value=QDialog.Rejected), patch.object(
                account, "create_console") as create:
            window.new_console("example", "portal")
            create.assert_not_called()
            self.assertFalse(audit.entries("example", "portal"))
            self.browser.assert_not_called()

        def confirm(dialog):
            """Select the toolbar action and confirm the displayed app profile."""

            # Only the second dialog collects the friendly name.
            if isinstance(dialog, NewConsoleDialog):
                self.assertIn("prod", dialog.profile.text())
                dialog.name.setText("Deployment")
            dialog.apply()
            return QDialog.Accepted

        response = requests.Response()
        response.status_code = 201
        response._content = b'{"id":91,"name":"Bash"}'
        with patch.object(TargetDialog, "exec", confirm), patch.object(NewConsoleDialog, "exec", confirm), patch(
                "requests.post", return_value=response) as post, patch.object(
                account, "read_resource", return_value=[]) as read, patch.object(account, "send_line") as send:
            window.choose("Console")
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2000))
            self.app.processEvents()
            post.assert_called_once()
            self.assertEqual(post.call_args.kwargs["data"],
                             dict(executable="bash", arguments="", working_directory="/srv/portal"))
            read.assert_called_once_with("consoles")
            send.assert_not_called()
        dock, spec = next(iter(window.windows.values()))
        self.browser.assert_called_once()
        self.assertEqual(self.browser.call_args.args[1], "91")
        self.assertIn("Deployment", dock.windowTitle())
        self.assertEqual(spec["item"], "91")
        self.assertFalse(spec["session"]["history"])
        self.assertFalse(dock.widget().live)
        self.assertIn("Waiting for browser connection", dock.widget().state.text())
        with patch.object(window, "snapshot") as verify:
            window.browser_ready(str(dock.widget().cache.path))
            verify.assert_called_once_with(dock.widget())
        self.assertFalse(list(window.console_rows("example", "shop")))
        self.assertEqual(audit.entries("example", "portal")[-1]["console_id"], "91")
        window.close()
        restored = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(restored.close)
        self.assertIn("Deployment", next(iter(restored.windows.values()))[0].windowTitle())
        self.browser.assert_called_once()

    def test_new_console_types(self):
        """Validate Django and PostgreSQL settings before an allocation."""
        from panels import NewConsoleDialog
        from recovery import create_options
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=portal\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        dialog = NewConsoleDialog(window, "example", "")
        dialog.kind.setCurrentText("Django shell")
        with self.assertRaises(ValueError):
            dialog.apply()
        dialog.session.update(environment="/env", working_directory="/app")
        dialog.apply()
        self.assertEqual(create_options(dialog.spec["session"]),
                         dict(executable="/env/bin/python3", arguments="manage.py shell -i python",
                              working_directory="/app"))
        dialog.kind.setCurrentText("PostgreSQL")
        with self.assertRaises(ValueError):
            dialog.apply()
        for field, value in zip(dialog.database, ["db.example.com", "5432", "portal", "alice"]):
            field.setText(value)
        dialog.apply()
        self.assertEqual(dialog.spec["session"]["arguments"], "-h db.example.com -p 5432 -d portal -U alice")

        from recovery import RecoveryTask
        account = window.sites["example"].account
        dialog.spec.update(item="91", id="test")
        worker = RecoveryTask(dialog.spec, account, audit, "verify", "test")
        replies = [{"id": 91}, {"output": "Password for user alice: "}]
        with patch.object(account, "read_resource", side_effect=replies), patch.object(account, "send_line") as send:
            self.assertEqual(worker.verify(), {"waiting": True})
            send.assert_not_called()

    def test_open_app_directory(self):
        """Change the existing Bash directory once. Restore the pane without sending input."""
        from PySide6.QtCore import QThreadPool
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=portal\n[GitHub]\n")
        (folder / "profiles.json").write_text(
            '{"example":{"portal":{"main":{"Remote directory":"/srv/my app","Local directory":"/private"}}}}')
        window = Workspace(self.settings, folder, audit, online=False)
        window.online = True
        site = window.sites["example"]
        site.consoles = [dict(id=7, executable="bash")]
        site.directories["portal"] = "/server/default"
        replies = [{"id": 7}, {"output": "example $ "}]

        def change_directory(identifier, command):
            """Verify the directory command and return a matching server response."""
            self.assertEqual(identifier, "7")
            self.assertIn("builtin cd -- '/srv/my app'", command)
            self.assertNotIn("/private", command)
            self.assertNotIn("source ", command)
            replies.append({"output": "PAW:" + command.split()[-1] + "\r\nexample $ "})

        with patch.object(site.account, "read_resource", side_effect=replies), patch.object(
                site.account, "send_line", side_effect=change_directory) as send, patch("recovery.time.sleep"):
            pane = window.open_view("Console", "example", "portal", "7").widget()
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2000))
            self.app.processEvents()
            self.assertTrue(pane.live)
            send.assert_called_once()
        self.assertEqual(audit.entries("example", "portal")[-1]["status"], "verified")
        window.close()
        restored = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(restored.close)
        restored.online = True
        pane = next(iter(restored.windows.values()))[0].widget()
        pane.read.setEnabled(True)
        records = [site.consoles, site.consoles[0], {"output": "example $ "}]
        with patch.object(pane.site.account, "read_resource", side_effect=records), patch.object(
                pane.site.account, "send_line") as send:
            restored.snapshot(pane, restoring=True)
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2000))
            self.app.processEvents()
            send.assert_not_called()

    @unittest.skipUnless(sys.platform.startswith("linux"), "The remote process uses Bash.")
    def test_existing_bash_activation(self):
        """Open an idle shell with an environment and no directory. Verify the active Python."""
        import json
        import subprocess
        import venv
        from PySide6.QtCore import QThreadPool
        folder, audit = prepare(self.settings, self.paths, True)
        target = folder / "app environment"
        venv.EnvBuilder(with_pip=False).create(target)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=portal\n[GitHub]\n")
        profile = {"Virtual environment": str(target)}
        (folder / "profiles.json").write_text(json.dumps({"example": {"portal": {"main": profile}}}))
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        window.online = True
        site = window.sites["example"]
        site.consoles = [dict(id=7, executable="/bin/bash")]
        site.environments["portal"] = "/server/default"
        replies = [{"id": 7}, {"output": "example $ "}]
        commands = []

        def run_setup(identifier, command):
            """Execute the setup and inspect the interpreter in the same local Bash process."""
            commands.append(command)
            line = command + "\npython -c 'import sys; print(sys.prefix)'"
            result = subprocess.run(["bash", "-c", line], text=True, capture_output=True,
                                    env={"PATH": "/usr/bin:/bin"}, check=True)
            replies.append({"output": result.stdout + "$ "})

        with patch.object(site.account, "read_resource", side_effect=replies), patch.object(
                site.account, "send_line", side_effect=run_setup) as send, patch("recovery.time.sleep"):
            pane = window.open_view("Console", "example", "portal", "7").widget()
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2000))
            self.app.processEvents()
            send.assert_called_once()
        self.assertTrue(pane.live)
        self.assertIn(str(target), pane.output.previous)
        self.assertEqual(audit.entries("example", "portal")[-1]["status"], "verified")
        for active in (str(target), str(folder)):
            result = subprocess.run(["bash", "-c", commands[0]], text=True, capture_output=True,
                                    env={"VIRTUAL_ENV": active, "PATH": "/usr/bin:/bin"})

            # Only a matching environment can complete the existing shell check.
            if active == str(target):
                self.assertEqual(result.returncode, 0)
            else:
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(":conflict", result.stdout)
                self.assertNotIn("PAW:", result.stdout)

    def test_busy_app_console(self):
        """Keep directory commands out of an existing program that requests input."""
        from PySide6.QtCore import QThreadPool
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=portal\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        site = window.sites["example"]
        window.received("example", {"consoles": [{"id": 7, "executable": "bash"}],
                                    "webapps": [{"domain_name": "portal", "source_directory": "/srv/app"}]})
        window.online = True
        with patch.object(site.account, "read_resource", side_effect=[{"id": 7}, {"output": "Password: "}]), patch.object(
                site.account, "send_line") as send:
            pane = window.open_view("Console", "example", "portal", "7").widget()
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2000))
            self.app.processEvents()
            self.assertFalse(pane.live)
            self.assertIn("idle prompt", pane.notice)
            send.assert_not_called()

    def test_bash_setup_display(self):
        """Show the two profile commands once across duplicate echoes, refresh and replay."""
        from recovery import probe, RecoveryTask
        from terminal import TerminalView
        from unittest.mock import Mock
        token = "a7" * 16
        session = dict(executable="/bin/bash", working_directory="/home/example/app/",
                       environment="/home/example/.virtualenvs/test/", django="",
                       setup_check=dict(entry=7, marker="PAW:" + token))
        command = probe(session, "PAW:" + token)
        prompt = "\x1b[32m(test) $ \x1b[0m"
        raw = command + "\r\n03:10 ~/app (main)$ " + command + "\r\nPAW:" + token + "\r\n" + prompt
        expected = "cd /home/example/app/\r\nsource /home/example/.virtualenvs/test/bin/activate\r\n" + prompt
        audit = Mock()
        task = RecoveryTask({"session": session}, None, audit, "verify", "test")
        result = task.check_output(raw)
        self.assertEqual(result["stream"], expected)
        audit.record_response.assert_called_once_with(7, "verified", raw)
        view = TerminalView()
        self.addCleanup(view.close)
        view.display_snapshot(raw)
        self.assertEqual(view.replay, expected)
        view.display_snapshot(raw)
        view.display_snapshot(raw[-500:] + "pwd\r\n/home/example/app/\r\n$ ")
        self.assertEqual(view.replay, expected + "pwd\r\n/home/example/app/\r\n$ ")
        self.assertNotIn(token, view.toPlainText())
        self.assertNotIn("printf", view.toPlainText())
        self.assertEqual(view.toPlainText().count("source "), 1)
        view.reset_stream()
        view.display_snapshot("user output\r\n" + raw + "echo PAW:example")
        self.assertEqual(view.replay, "user output\r\n" + expected + "echo PAW:example")
        view.reset_stream()
        wrapped = "\r\n\r\n".join(command[i:i + 97] for i in range(0, len(command), 97))
        view.display_snapshot(wrapped + "\r\n$ " + wrapped + "\r\nPAW:" + token + "\r\n" + prompt)
        self.assertEqual(view.replay, expected)

    def test_setup_error_display(self):
        """Keep the failure reason and prompt separate from a truncated setup echo."""
        from recovery import RecoveryTask
        from unittest.mock import Mock
        audit = Mock()
        check = dict(entry=12, marker="PAW:abc123")
        task = RecoveryTask({"session": {"setup_check": check}}, None, audit, "verify", "test")
        raw = "printf 'PAW:%s' abc123\r\nPAW-FAIL:abc123:directory\r\n$ "
        result = task.check_output(raw)
        self.assertTrue(result["failed"])
        self.assertIn("remote directory", result["notice"])
        self.assertEqual(result["stream"], "$ ")
        audit.record_response.assert_called_once_with(12, "setup failed", raw)

    def test_delayed_setup(self):
        """Unlock a new pane on a late verification response without sending setup twice."""
        from PySide6.QtCore import QThreadPool
        from PySide6.QtTest import QTest
        self.settings.setValue("permissions/consoleBrowser", "yes")
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        site = window.sites["example"]
        site.consoles = [dict(id=7, executable="bash")]
        pane = window.open_view("Console", "example", "portal", "7").widget()
        pane.spec["session"]["waiting"] = True
        window.online = True
        window.wait_browser(pane)
        replies = [{"id": 7}, {"output": ""}, {"id": 7}, {"output": "$ "}]
        key = str(pane.cache.path)

        def tick():
            """Advance the real Qt timer and deliver the worker result without a click."""
            window.startup_timers[key].start(1)
            QTest.qWait(30)
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2000))
            self.app.processEvents()

        def delay(identifier, line):
            """Return the command echo before a delayed response with a colour code."""
            replies.extend([{"output": "$ " + line}] * 3)
            token = line.split()[-1]
            snapshot = "$ " + line + "\r\nPAW:\x1b[0m" + token + "\r\n\x1b[32m$ \x1b[0m"
            replies.extend([{"id": 7}, {"output": snapshot}])

        with patch.object(site.account, "read_resource", side_effect=replies), patch.object(
                site.account, "send_line", side_effect=delay) as send, patch("recovery.time.sleep"):
            window.open_browser(pane)
            tick()
            send.assert_not_called()
            self.assertIn("Checking automatically", pane.notice)
            tick()
            self.assertFalse(pane.command.isEnabled())
            self.assertNotIn("printf", pane.output.toPlainText())
            tick()
            send.assert_called_once()
        self.assertEqual(pane.output.toPlainText().rstrip(), "$")
        self.assertEqual(pane.output.screen.buffer[0][0].fg, "green")
        self.assertNotIn("PAW:", pane.output.replay)
        self.assertNotIn("printf", pane.output.replay)
        self.assertIn("printf", pane.output.previous)
        entry = audit.entries("example", "portal")[-1]
        self.assertIn("printf", audit.events(entry["id"])[0]["data"])
        from terminal import TerminalView
        restored = TerminalView()
        self.addCleanup(restored.close)
        self.assertTrue(pane.cache.restore(restored))
        restored.display_snapshot(pane.output.previous + "pwd\r\n/app\r\n$ ")
        self.assertEqual(restored.toPlainText().rstrip(), "$ pwd\n/app\n$")
        self.assertNotIn(key, window.startup_timers)
        self.assertTrue(pane.command.isEnabled())
        self.assertFalse(pane.command.isReadOnly())
        self.assertIn("Interactive", pane.state.text())
        self.assertEqual(audit.entries("example", "portal")[-1]["status"], "verified")

    def test_console_recovery(self):
        """Replace a confirmed idle session once and isolate history from verified input."""
        import json
        import re
        import requests
        from PySide6.QtCore import QThreadPool
        from PySide6.QtWidgets import QPushButton
        self.settings.setValue("permissions/consoleBrowser", "yes")
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\n[GitHub]\n")
        profile = {"Remote directory": "/home/example/app", "Virtual environment": "/home/example/env",
                   "Django settings": "portal.settings", "Local directory": "/private"}
        (folder / "profiles.json").write_text(json.dumps({"example": {"portal": {"main": profile}}}))
        window = Workspace(self.settings, folder, audit, online=False)
        site = window.sites["example"]
        site.consoles = [dict(id=7, executable="bash", name="Deploy", arguments="-l")]
        first, second = [window.open_view("Console", "example", "portal", "7").widget() for _ in range(2)]
        window.online = True
        for pane in (first, second):
            window.deliver(pane.spec["id"], {"text": "previous session"})
        original = first.spec["session"]["wizard"]
        first.command.setText("do not send")
        failure = requests.Response()
        failure.status_code = 404
        failure._content = b'{"reason":"idle_timeout"}'
        closed = requests.HTTPError(response=failure)
        account = site.account

        def drain():
            """Deliver both the status check and any follow-up worker result."""
            for _ in range(3):
                self.assertTrue(QThreadPool.globalInstance().waitForDone(2500))
                self.app.processEvents()

        with patch.object(account, "read_resource", side_effect=[[], closed]), patch.object(
                account, "create_console", return_value={"id": 42}) as create, patch.object(
                account, "send_line") as send:
            window.checked[str(first.cache.path)] = 0
            window.check_idle()
            drain()
            create.assert_called_once_with({"executable": "bash", "arguments": "-l",
                                            "working_directory": "/home/example/app"})
            send.assert_not_called()
        self.browser.assert_called_once()
        self.assertEqual(self.browser.call_args.args[1], "42")
        for pane in (first, second):
            self.assertEqual(pane.spec["item"], "42")
            self.assertEqual(pane.spec["session"]["wizard"], original)
            self.assertFalse(pane.live)
            self.assertEqual(pane.command.text(), "")
            self.assertEqual(pane.output.previous, "")
            self.assertIn("Waiting for browser connection", pane.state.text())
        window.deliver(first.spec["id"], {"remote": "7", "text": "stale"})
        self.assertFalse(first.live)
        toggle = first.archive.findChild(QPushButton)
        toggle.click()
        self.assertTrue(toggle.isChecked())
        self.assertFalse(second.archive.findChild(QPushButton).isChecked())
        self.assertIn("previous session", first.archive.findChild(type(first.output)).toPlainText())
        window.close()
        restored = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(restored.close)
        first, second = [dock.widget() for dock, spec in restored.windows.values()]
        self.assertTrue(first.archive.findChild(QPushButton).isChecked())
        self.assertFalse(second.archive.findChild(QPushButton).isChecked())
        restored.online = True
        restored.wait_browser(first)
        account = first.site.account
        echoes = [{"id": 42}, {"output": "$ "}]

        def setup(identifier, line):
            """Simulate a shell that completes all checks and prints the verification token."""
            self.assertEqual(identifier, "42")
            self.assertIn("/home/example/env/bin/activate", line)
            self.assertIn("portal.settings", line)
            self.assertNotIn("do not send", line)
            token = re.search(r"[a-f0-9]{32}$", line).group()
            echoes.append({"output": "PAW:" + token + "\r\n$ "})

        with patch.object(account, "read_resource", side_effect=echoes), patch.object(
                account, "send_line", side_effect=setup) as send:
            restored.snapshot(first)
            drain()
            send.assert_called_once()
        self.assertTrue(first.live)
        self.assertTrue(second.live)
        self.assertIn("runtime state lost", second.state.text())
        records = audit.entries("example", "portal")
        self.assertEqual([row["status"] for row in records[:3]],
                         ["closed", "replacement requested", "replacement created"])
        self.assertEqual(records[0]["console_id"], "7")
        self.assertEqual(records[2]["console_id"], "42")
        self.assertEqual(records[-1]["status"], "verified")

    def test_idle_policy(self):
        """Require confirmation for an unexplained closure even with the old idle option."""
        from PySide6.QtWidgets import QMessageBox
        from PySide6.QtCore import QThreadPool
        import requests
        self.settings.setValue("permissions/consoleBrowser", "yes")
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        site = window.sites["example"]
        site.consoles = [dict(id=7, executable="bash", name="Deploy")]
        pane = window.open_view("Console", "example", "portal", "7").widget()
        window.online = True
        window.deliver(pane.spec["id"], {"text": "prompt"})
        pane.spec["session"]["idle_policy"] = True
        self.browser.return_value = False
        window.checked[str(pane.cache.path)] = -900
        failure = requests.Response()
        failure.status_code = 404
        failure._content = b"{}"
        closed = requests.HTTPError(response=failure)
        with patch.object(site.account, "read_resource", side_effect=[[], closed, [], closed]), patch.object(
                site.account, "create_console", return_value={"id": 88}) as create:
            window.snapshot(pane, restoring=True)
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2000))
            self.app.processEvents()
            create.assert_not_called()
            window.snapshot(pane)
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2000))
            self.app.processEvents()
            create.assert_not_called()
            self.assertTrue(pane.missing)
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel) as ask:
                pane.replace.click()
                ask.assert_called_once()
                create.assert_not_called()
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                pane.replace.click()
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2000))
            self.app.processEvents()
            create.assert_called_once()
        self.assertEqual(pane.spec["item"], "88")
        self.assertTrue(pane.browser.isEnabled())
        self.browser.return_value = True
        pane.browser.click()
        self.assertEqual(self.browser.call_args.args[1], "88")
        with patch.object(site.account, "read_resource", side_effect=[{"id": 88}, {"output": ""}]), patch.object(
                site.account, "send_line") as send:
            window.snapshot(pane)
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2000))
            self.app.processEvents()
            send.assert_not_called()
            self.assertFalse(pane.live)
            self.assertIn("Waiting for browser connection", pane.state.text())

    @unittest.skipUnless(sys.platform.startswith("linux"), "The remote setup uses Bash.")
    def test_replacement_probe(self):
        """Check the actual marker and reject a failed directory check in local Bash."""
        import subprocess
        from recovery import probe
        folder = self.paths[0] / "directory with spaces"
        folder.mkdir(parents=True)
        session = dict(executable="bash", working_directory=str(folder), environment=sys.prefix,
                       django="portal.settings")
        marker = "PAW:0123456789abcdef"
        line = probe(session, marker)
        self.assertNotIn(marker, line)
        passed = subprocess.run(["bash", "-c", line], cwd=folder.parent, text=True, capture_output=True)
        self.assertEqual(passed.stdout.strip(), marker)
        session["working_directory"] = str(folder / "missing")
        line = probe(session, marker)
        failed = subprocess.run(["bash", "-c", line], cwd=folder.parent, text=True, capture_output=True)
        self.assertNotEqual(failed.returncode, 0)
        self.assertNotIn(marker, failed.stdout)
        self.assertIn("PAW-FAIL:0123456789abcdef:directory", failed.stdout)

    def test_creation_timeout(self):
        """Keep an uncertain creation locked and do not repeat the request on another read."""
        import requests
        from PySide6.QtCore import QThreadPool
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        self.addCleanup(window.close)
        site = window.sites["example"]
        site.consoles = [dict(id=7, executable="bash")]
        pane = window.open_view("Console", "example", "portal", "7").widget()
        window.online = True
        key = pane.spec["id"]
        window.deliver(key, {"text": "old output"})
        missing = dict(missing=True, expired=True, allow_recovery=True)
        with patch("requests.post", side_effect=requests.Timeout) as create:
            window.deliver(key, missing)
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2000))
            self.app.processEvents()
            self.assertIn("Cannot confirm creation", pane.notice)
            window.deliver(key, missing)
            self.assertFalse(pane.live)
            self.assertEqual(pane.output.toPlainText(), "old output")
            create.assert_called_once()
            self.assertTrue(create.call_args.args[0].endswith("/user/example/consoles/"))
            self.assertFalse(create.call_args.kwargs["allow_redirects"])

    def test_interactive_console(self):
        """Check the audit commit, selected console ID and output after pressing Enter."""
        from PySide6.QtCore import QThreadPool, Qt
        from PySide6.QtTest import QTest
        import requests
        folder, audit = prepare(self.settings, self.paths, True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\n[GitHub]\n")
        window = Workspace(self.settings, folder, audit, online=False)
        pane = window.open_view("Console", "example", "portal", "7").widget()
        self.assertFalse(pane.command.isEnabled())
        window.online = True
        window.deliver(pane.spec["id"], {"text": "$ "})
        self.assertTrue(pane.command.isEnabled())
        self.assertIn("Interactive", pane.state.text())

        from browser_stream import BrowserStream
        from types import SimpleNamespace
        pane.web = SimpleNamespace(stream=BrowserStream())
        pane.web.stream.receive("test", "$ ")

        def post(url, **args):
            """Check the saved command and exact endpoint before accepting input."""
            rows = audit.entries("example", "portal")
            self.assertEqual(rows[-1]["label"], "pwd")
            self.assertEqual(rows[-1]["status"], "unknown")
            self.assertEqual(url, "https://www.pythonanywhere.com/api/v0/user/example/consoles/7/send_input/")
            self.assertEqual(args["data"], {"input": "pwd\n"})
            pane.web.stream.receive("test", "pwd\r\n/home/example\r\n$ ")
            response = requests.Response()
            response.status_code = 200
            return response

        with patch("requests.post", side_effect=post) as send, patch(
                "installations.PyAnyWhere.read_resource",
                return_value={"output": "$ pwd\r\n/home/example\r\n$ "}):
            QTest.keyClicks(pane.output, "pwd")
            QTest.keyClick(pane.output, Qt.Key_Return)
            self.assertTrue(pane.command.isReadOnly())
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2500))
            self.app.processEvents()
            send.assert_called_once()
        self.assertIn("/home/example", pane.output.toPlainText())
        record = audit.entries("example", "portal")[-1]
        self.assertEqual(record["status"], "sent")
        self.assertIn("/home/example", audit.events(record["id"])[0]["data"])
        with patch("requests.post", side_effect=requests.Timeout) as send:
            pane.command.setText("ls")
            QTest.keyClick(pane.output, Qt.Key_Return)
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2500))
            self.app.processEvents()
            send.assert_called_once()
            self.assertIn("Delivery unknown", pane.state.text())
        window.deliver(pane.spec["id"], {"text": "$ "})
        with patch.object(audit, "record_input", side_effect=sqlite3.OperationalError), patch("requests.post") as send:
            QTest.keyClicks(pane.output, "pwd")
            QTest.keyClick(pane.output, Qt.Key_Enter)
            self.assertTrue(QThreadPool.globalInstance().waitForDone(2500))
            self.app.processEvents()
            send.assert_not_called()
            self.assertIn("Nothing sent", pane.state.text())
        pane.web = None
        window.close()

    def test_inline_editing(self):
        """Edit at the server cursor without changing the confirmed terminal data."""
        from terminal import TerminalView
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        view = TerminalView()
        view.display_snapshot("prompt> xxx\x1b[3D")
        view.command.setEnabled(True)
        view.show()
        self.app.processEvents()
        QTest.keyClicks(view, "pd")
        QTest.keyClick(view, Qt.Key_Left)
        QTest.keyClicks(view, "w")
        self.assertEqual(view.toPlainText(), "prompt> pwd")
        self.assertEqual(view.command.text(), "pwd")
        self.assertEqual(view.caret[0].position(), 10)
        self.assertEqual(view.screen.cursor.x, 8)
        self.assertEqual(view.replay, "prompt> xxx\x1b[3D")
        QTest.keyClick(view, Qt.Key_Backspace)
        self.assertEqual(view.command.text(), "pd")
        view.close()

    def test_terminal_resize(self):
        """Check line breaks, earlier output and pending input after a size change."""
        from PySide6.QtTest import QTest
        from terminal import TerminalView
        view = TerminalView()
        self.addCleanup(view.close)
        view.resize(300, 160)
        view.show()
        QTest.qWait(120)
        columns, rows = view.columns, view.rows
        self.assertLess(columns, 80)
        self.assertLess(rows, 24)
        line = "x" * (columns + 4)
        snapshot = "first\r\n" + "line\r\n" * rows + line
        view.display_snapshot(snapshot)
        self.assertIn("x" * columns + "\nxxxx", view.toPlainText())
        view.command.setEnabled(True)
        view.command.setText("pwd")
        view.resize(740, 380)
        QTest.qWait(120)
        self.assertGreater(view.columns, columns)
        self.assertGreater(view.rows, rows)
        self.assertTrue(view.toPlainText().startswith("first"))
        self.assertIn(line + "pwd", view.toPlainText())
        self.assertEqual(view.previous, snapshot)
        self.assertEqual(view.replay, snapshot)
        self.assertEqual(view.command.text(), "pwd")

    def test_terminal_scrolling(self):
        """Review earlier lines across refreshes and return to the prompt on input."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from terminal import TerminalView
        view = TerminalView()
        self.addCleanup(view.close)
        view.resize(300, 160)
        view.show()
        view.command.setEnabled(True)
        text = "".join(f"Output {i}\r\n" for i in range(80)) + "$ "
        view.display_snapshot(text)
        self.app.processEvents()
        bar = view.verticalScrollBar()
        self.assertTrue(bar.isVisible())
        self.assertGreater(bar.maximum(), 0)
        self.assertEqual(bar.value(), bar.maximum())
        QTest.keyClick(view, Qt.Key_PageUp)
        earlier = bar.value()
        self.assertLess(earlier, bar.maximum())
        view.display_snapshot(text + "more\r\n$ ")
        self.app.processEvents()
        self.assertEqual(bar.value(), earlier)
        QTest.keyClick(view, Qt.Key_PageDown)
        self.assertGreater(bar.value(), earlier)
        bar.setValue(0)
        QTest.keyClicks(view, "pwd")
        self.assertEqual(bar.value(), bar.maximum())
        self.assertTrue(view.toPlainText().endswith("$ pwd"))
