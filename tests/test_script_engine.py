"""Check the interpreter and its desktop integration with private offline data."""

import hashlib
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pyAnyWizard"))

from PySide6.QtCore import QLocale, QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox

from dialogs import prepare
from script_engine import Engine, Program, Aborted, Cancelled, Result, StopRun, WizardError, validate
from script_service import ScriptService
from script_time import clocks, ordinal
from storage import AuditTrail
from workspace import Workspace


class EngineTests(unittest.TestCase):
    """Exercise source validation, command ordering and audit integrity."""

    def setUp(self):
        """Create one temporary library, test service and deterministic run clock."""
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.root = Path(home.name)
        self.audit = AuditTrail(self.root / "test.db", True)
        self.service = Mock(spec=["bind", "execute", "reload", "upload", "download", "release"])
        self.service.bind.return_value = "23"
        self.service.execute.return_value = (b" first\r\nlast \n", 0)
        self.ask = Mock(return_value=True)
        self.instant = datetime(2026, 12, 15, 0, 10, 9, 1200, tzinfo=timezone(timedelta(hours=1)))

    def engine(self, text):
        """Write the test source and return a checked engine with a fixed UK locale."""
        (self.root / "main.paw").write_text(text, encoding="utf-8")
        return Engine(Program(self.root, "main.paw"), self.audit, self.service, "sample", "portal",
                      "main", instant=self.instant, locale=QLocale("en_GB"), ask=self.ask)

    def records(self):
        """Return this test's committed entries in insertion order."""
        return self.audit.entries("sample", "portal")

    def test_dates(self):
        """Check all clock components, ordinal exceptions and the preceding UTC day."""
        values = clocks(self.instant, QLocale("en_GB"))
        local, utc = values["today"], values["utc"]
        self.assertEqual(local.date, ("2026-12-15", "Tuesday, 15th December 2026", "Tue, 15th Dec 2026"))
        self.assertEqual(local.time, ("00:10:09.001200+01:00", "00:10:09.001200", "00:10:09"))
        self.assertEqual(local.datetime.iso, self.instant.isoformat())
        self.assertEqual(local.datetime.abbrev, "Tue, 15th Dec 2026 00:10:09")
        self.assertEqual(utc.datetime.locale, "Monday, 14th December 2026 23:10:09.001200")
        self.assertEqual(utc.datetime.iso, "2026-12-14T23:10:09.001200+00:00")
        self.assertEqual([ordinal(n) for n in (1, 2, 3, 11, 12, 13, 21, 22, 23, 31)],
                         ["1st", "2nd", "3rd", "11th", "12th", "13th", "21st", "22nd", "23rd", "31st"])
        french = clocks(self.instant, QLocale("fr_FR"))["today"]
        self.assertIn("décembre", french.date.locale)
        self.assertIn("déc.", french.date.abbrev)
        self.assertEqual(french.time.locale, "00:10:09,001200")
        self.engine('log(f"{today.date.locale} {utc.time.abbrev}")').run("clock")
        self.assertEqual(self.records()[1]["label"], "Tuesday, 15th December 2026 23:10:09")

    def test_snapshots(self):
        """Use exact source bytes, reuse the console and keep child logs in order."""
        child = self.root / "child.paw"
        raw = b'c = Console("bash")\r\nc.run("pwd")\r\nlog(today.date.iso)\r\n'
        child.write_bytes(raw)
        engine = self.engine('''shell = Console("bash")
result = shell.run("""for name in a b
do
    echo "$name"
done""")
for line in result:
    log(line)
call("child.paw", console=shell)
log(utc.date.iso)
''')
        child.write_text("reload()")
        engine.run("test snapshot")
        rows = self.records()
        self.assertEqual(rows[0]["reason"], "test snapshot")
        self.assertEqual(rows[0]["status"], "success")
        self.assertEqual(rows[1]["console_id"], "23")
        self.assertEqual([row["label"] for row in rows[2:4]], ["first", "last"])
        self.assertEqual(rows[4]["script_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(rows[5]["parent_id"], rows[4]["id"])
        self.assertEqual(rows[6]["label"], "2026-12-15")
        self.assertEqual(rows[7]["label"], "2026-12-14")
        self.assertEqual(self.audit.events(rows[1]["id"])[0]["data"], b" first\r\nlast \n")
        self.service.bind.assert_called_once()
        self.service.reload.assert_not_called()

    def test_reject(self):
        """Reject unsafe operations and check even unreachable child scripts."""
        for script in ("import os", "today = 1", "utc.time = 1", "log(today.__class__)",
                       "while True: pass", "log(open('x'))", "x = 2 * 3", "call(path)", "break",
                       'x = Console("bash")\nrequire(False, "no")', 'call("main.paw")',
                       'if False:\n    call("missing.paw")', 'call("../outside.paw")'):
            with self.subTest(script=script), self.assertRaises(ValueError):
                self.engine(script)
        self.assertFalse(self.records())

    def test_approval(self):
        """Reject a missing reason, a dismissed confirmation and an audit write failure."""
        script = 'Console("bash").run("pwd")'
        with self.assertRaises(StopRun):
            self.engine(script).run(" ")
        self.ask.return_value = False
        with self.assertRaises(Cancelled):
            self.engine(script).run("cancel")
        self.ask.return_value = True
        with patch.object(self.audit, "begin_step", side_effect=OSError), self.assertRaises(OSError):
            self.engine(script).run("fail")
        self.service.bind.assert_not_called()
        self.assertFalse(self.records())

    def test_inputs(self):
        """Mask secret arguments in the confirmation, commands, output and log."""
        self.ask.side_effect = ["private", True]
        self.service.execute.return_value = (b"private", 0)
        self.engine('''secret = input("Key", name="key", secret=True)
require(secret != "", "missing")
shell = Console("bash")
shell.run(f"echo {secret}")
log(capture())
''').run("secret")
        self.assertNotIn("private", str(self.ask.call_args))
        for row in self.records():
            self.assertNotIn("private", str(dict(row)))
            for event in self.audit.events(row["id"]):
                self.assertNotIn("private", str(dict(event)))

    def test_abort(self):
        """Stop all active scripts and keep secret values out of the reason."""
        self.ask.side_effect = ["private", True]
        (self.root / "stop.paw").write_text('abort("Check failed")\nreload()')
        with self.assertRaisesRegex(Aborted, "Check failed"):
            self.engine('''key = input("Key", secret=True)
try:
    call("stop.paw")

# An explicit abort must bypass both the handler and the cleanup step.
except WizardError:
    log("handled")
finally:
    reload()
''').run("check")
        rows = self.records()
        self.assertEqual([r["kind"] for r in rows], ["script", "subscript", "abort"])
        self.assertEqual([r["status"] for r in rows], ["aborted"] * 3)
        self.assertIn("Check failed", rows[0]["diagnostic"])
        self.service.reload.assert_not_called()
        self.ask.side_effect = ["private", True]
        with self.assertRaises(Aborted) as stop:
            self.engine('key = input("Key", secret=True)\nabort(key)').run("masked")
        self.assertNotIn("private", str(stop.exception))
        self.assertNotIn("private", self.records()[-1]["label"])
        with self.assertRaises(Aborted):
            self.ask.side_effect = None
            self.engine("abort()").run("no reason")

    def test_download(self):
        """Save binary blocks beside a subscript and protect existing files on failure."""
        from types import SimpleNamespace
        import requests
        account = Mock()
        self.service = ScriptService(SimpleNamespace(account=account, repository=""), "portal", {}, True)
        folder = self.root / "steps"
        folder.mkdir()
        script = folder / "copy.paw"
        script.write_text('download("/srv/file", "copy.bin")')
        account.file_chunks.return_value = (data for data in [b"data", b"\x00\xff"])
        self.engine('call("steps/copy.paw")').run("copy")
        destination = folder / "copy.bin"
        self.assertEqual(destination.read_bytes(), b"data\x00\xff")
        row = self.records()[-1]
        self.assertEqual((row["kind"], row["status"]), ("download", "success"))
        self.assertIn("/srv/file", row["label"])
        self.assertIn(str(destination), row["label"])
        with self.assertRaises(WizardError):
            self.engine('call("steps/copy.paw")').run("duplicate")
        account.file_chunks.assert_called_once_with("/srv/file")

        def interrupted(path):
            """Yield a partial block and report a lost connection."""
            yield b"partial"
            raise requests.ConnectionError()

        account.file_chunks.side_effect = interrupted
        script.write_text('download("/srv/file", "copy.bin", overwrite=True)')
        with self.assertRaises(WizardError):
            self.engine('call("steps/copy.paw")').run("interrupted")
        self.assertEqual(destination.read_bytes(), b"data\x00\xff")
        self.assertEqual(self.records()[-1]["status"], "failed")
        self.assertEqual(set(folder.iterdir()), {script, destination})
        account.file_chunks.side_effect = None
        account.file_chunks.return_value = (data for data in [b"new"])
        self.engine('call("steps/copy.paw")').run("replace")
        self.assertEqual(destination.read_bytes(), b"new")
        for path in ("relative", "/home/../file", "/folder/"):
            with self.assertRaises(WizardError):
                self.service.download(path, destination, True)
        with self.assertRaises(WizardError):
            self.service.download("/srv/file", destination, "False")
        self.assertEqual(account.file_chunks.call_count, 3)

    def test_error_handler(self):
        """Catch known failures, retain failure records and run cleanup in order."""
        self.service.execute.return_value = (b"failed", 2)
        self.engine('''try:
    Console("bash").run("false")
except WizardError as error:
    log(error)
finally:
    log("done")
''').run("handle")
        rows = self.records()
        self.assertEqual(rows[0]["status"], "success")
        self.assertEqual(rows[1]["status"], "failed")
        self.assertIn("code 2", rows[2]["label"])
        self.assertEqual(rows[3]["label"], "done")
        self.assertTrue(Result("ERROR: relation", 1, None, "postgresql").error_status)
        self.assertFalse(Result("0 errors", 1, None, "python").error_status)

    def test_unknown(self):
        """An unknown result prevents handlers, cleanup and subsequent work."""
        self.service.execute.side_effect = TimeoutError()
        with self.assertRaises(StopRun):
            self.engine('''try:
    Console("bash").run("pwd", check=False)
except WizardError:
    log("failed")
finally:
    reload()
''').run("timeout")
        self.service.reload.assert_not_called()
        self.assertEqual([r["status"] for r in self.records()], ["unknown", "unknown"])

    def test_deploy(self):
        """Exercise the default script through the interpreter with a simulated service."""
        root = Path(__file__).resolve().parents[1] / "pyAnyWizard" / "default_scripts"
        program = Program(root, "Django/deploy.paw")
        engine = Engine(program, self.audit, self.service, "sample", "portal", "main", ask=self.ask)
        engine.run("deploy")
        self.assertEqual([args[0][1] for args in self.service.execute.call_args_list],
                         ["git pull --ff-only origin master", "python manage.py migrate --noinput",
                          "python manage.py collectstatic --noinput"])
        self.service.reload.assert_called_once_with()
        self.assertEqual(self.records()[-1]["kind"], "reload")

    def test_desktop(self):
        """Run local clock logic through the desktop without network requests."""
        app = QApplication.instance() or QApplication([])
        settings = QSettings(str(self.root / "desktop.ini"), QSettings.IniFormat)
        folder, audit = prepare(settings, [self.root / "config", self.root / "data"], True)
        (folder / "example.cfg").write_text(
            "[PythonAnywhere]\nhost=www.pythonanywhere.com\nusername=example\ntoken=fake\napps=portal\n[GitHub]\n")
        window = Workspace(settings, folder, audit, online=False)
        self.addCleanup(window.close)
        (window.library / "time.paw").write_text("log(today.datetime.iso)")
        pane = window.open_view("Scripts", "example", "portal", "time.paw").widget()

        def reason(dialog):
            """Supply a nonempty reason without a modal event loop."""
            dialog.value.setText("clock")
            dialog.apply()
            return QDialog.Accepted

        def confirm(dialog):
            """Verify the safe default and approve exactly this run."""
            self.assertTrue(dialog.buttons.button(QDialogButtonBox.Cancel).isDefault())
            return QDialog.Accepted

        with patch("script_ui.RunPrompt.exec", reason), patch("script_ui.RunConfirmation.exec", confirm):
            pane.run_button.click()
            for _ in range(200):
                app.processEvents()

                # Stop waiting after the worker delivers the final status.
                if not window.runner.task:
                    break
                QTest.qWait(10)
        self.assertIn("Completed", pane.state.text())
        self.assertEqual(audit.entries("example", "portal")[0]["reason"], "clock")

    def test_regex_comparisons(self):
        """Check Boolean results, line searches and unchanged script text."""
        source = r'''pattern = r"(?m)^last$"
require(app ~== "^port", "Unexpected app")
result = Console("bash").run("echo '~=='")

# A matching output line must allow the next step.
if result ~== pattern and app == "portal":
    log("matched")
log("café 42"~==r"é \d+$")
log("abc" ~== "^b")
log(42 ~== "4")
log("portal" ~== "port" == "port")
log(False and "skip" ~== "[")
log("""literal
~==""")  # ~==
'''
        validate("test.paw", source, draft=True)
        self.engine(source).run("match")
        self.assertEqual([row["label"] for row in self.records()[2:]],
                         ["matched", "True", "False", "True", "True", "False", "literal\n~=="])
        self.assertIn("echo '~=='", self.records()[1]["label"])

    def test_regex_non_match(self):
        """Check both outcomes, mixed operators and invalid patterns in a negative test."""
        source = r'''pattern = r"(?m)^last$"
result = Console("bash").run("echo '!~='")
log(result !~= pattern)
log(result !~= "missing")
log("café"!~="x" and "42" ~== r"\d+")
log("!~=")
'''
        validate("test.paw", source, draft=True)
        self.engine(source).run("negative match")
        self.assertEqual([row["label"] for row in self.records()[2:]],
                         ["False", "True", "True", "!~="])
        with self.assertRaisesRegex(WizardError, "Invalid regular expression"):
            self.engine('log("text" !~= "[")').run("bad pattern")

    def test_regex_whole_text(self):
        """Compare complete strings and preserve comments, literals and mixed comparisons."""
        source = r'''pattern = r"\d+"
log("app42" ~== pattern and "app42" !@= pattern)
log("app42" @== pattern)
log("42"@==pattern)
log("42"!@=pattern)
log("42\n" @== pattern)
log("café" @== r"caf." and "ok" ~== "k")  # Ignore @== and !@= here.
#== This line is a comment.
log("literal @== !@=")
'''
        validate("test.paw", source, draft=True)
        self.engine(source).run("full match")
        self.assertEqual([row["label"] for row in self.records()[1:]],
                         ["True", "False", "True", "False", "False", "True", "literal @== !@="])
        with self.assertRaisesRegex(WizardError, "Invalid regular expression"):
            self.engine('log("text" !@= "[")').run("bad pattern")

    def test_regex_errors(self):
        """Report invalid patterns as script errors and stop before the next action."""
        for pattern, message in (('"["', "Invalid regular expression"), ("12", "right side")):
            with self.assertRaisesRegex(WizardError, message):
                self.engine(f'log("text" ~== {pattern})\nreload()').run("bad pattern")
        self.service.reload.assert_not_called()

    def test_language(self):
        """Check entry criteria, loops, text results, parameters and error propagation."""
        self.engine('''require(installation == "sample" and profile == "main", "bad target")
c = Console("bash")
lines = c.run("test")
log(lines[1])
for n in range(5):
    if n == 1:
        continue
    if n > 2:
        break
    log(n)
log(extract("(first)", lines))
''').run("language")
        self.assertEqual([row["label"] for row in self.records()[2:]], ["last", "0", "2", "first"])
        with self.assertRaises(WizardError):
            self.engine('require(False, "stop")\nreload()').run("criterion")
        self.service.reload.assert_not_called()

    def test_release_upload_and_override(self):
        """Keep child bindings local and resolve uploads relative to the calling script."""
        from script_engine import Release
        self.service.release.return_value = Release("example/repo", "v1", "a" * 40)
        self.service.bind.side_effect = ["1", "2"]
        (self.root / "steps").mkdir()
        (self.root / "steps/check.paw").write_text(
            'tag = input("Version", name="version")\nConsole("bash").run(tag)\nupload("a", "/srv/a")')
        self.engine('''release = select_release()
c = Console("bash")
other = Console("bash", id=2)
call("steps/check.paw", console=other, parameters={"version": release.tag})
Console("bash").run("after")
''').run("release")
        self.assertEqual([c.args[0].id for c in self.service.execute.call_args_list], ["2", "1"])
        self.assertIn("a" * 40, self.records()[0]["parameters"])
        self.service.upload.assert_called_once_with(self.root / "steps/a", "/srv/a")

    def test_remote_commands(self):
        """Record large Bash output before the next step and retain its exit status."""
        from types import SimpleNamespace
        import re
        import subprocess
        from browser_stream import BrowserStream
        account = Mock()
        site = SimpleNamespace(account=account, repository="")
        profile = dict(environment="", working_directory="/srv/demo", django="")
        self.service = ScriptService(site, "portal", profile, True)
        stream = BrowserStream()
        stream.receive("page", "$ ")
        self.ask.side_effect = [True, "12", stream]

        def read(endpoint):
            """Offer a Bash prompt and echo the setup token through the short snapshot API."""

            # The binding step needs the remote console list.
            if endpoint == "consoles":
                return [dict(id=12, executable="bash", name="Deploy")]

            # The setup check must see an idle prompt before submission.
            if not account.send_line.called:
                return {"output": "$ "}
            line = account.send_line.call_args.args[1]
            return {"output": f"PAW:{line.split()[-1]}\n$ "}

        def submit(identifier, line):
            """Run the test command in Bash and send split browser messages."""

            # The first submission verifies the app and does not start a script command.
            if "PAW:" in line:
                return
            self.assertEqual(identifier, "12")
            raw = subprocess.run(["bash", "-c", line], capture_output=True, text=True).stdout
            for part in re.findall(r"[\s\S]{1,123}", raw):
                stream.receive("page", part)

        account.send_line.side_effect = submit
        account.read_resource.side_effect = read
        with patch("script_service.time.sleep"):
            self.engine('''c = Console("bash")
result = c.run("printf '%070000d' 1; false", check=False)
log(result.return_code)
''').run("test")
        self.assertEqual(account.send_line.call_count, 2)
        rows = self.records()
        self.assertEqual(rows[-1]["label"], "1")
        events = self.audit.events(rows[-2]["id"])
        self.assertEqual(b"".join(e["data"] for e in events), b"0" * 69999 + b"1")

    def test_remote_api(self):
        """Check domain binding, multipart upload and explicit HTTP success codes."""
        from remote import PyAnyWhere
        client = PyAnyWhere(host="www.pythonanywhere.com", username="example", token="example", apps="portal")
        source = self.root / "demo"
        source.write_bytes(b"test")
        with patch("requests.post") as post:
            post.return_value.status_code = 201
            client.upload_file(source, "/home/example/a b")
            self.assertIn("content", post.call_args.kwargs["files"])
            self.assertTrue(post.call_args.args[0].endswith("/files/path/home/example/a%20b"))
            post.return_value.status_code = 200
            client.reload_app("portal.example.com")
            self.assertTrue(post.call_args.args[0].endswith("/webapps/portal.example.com/reload/"))
            with self.assertRaises(ValueError):
                client.reload_app("../other")
            self.assertEqual(post.call_count, 2)

    def test_native_boundaries(self):
        """Check split browser markers, disconnects and missing end markers."""
        from types import SimpleNamespace
        from browser_stream import BrowserStream
        from script_engine import Console
        site = SimpleNamespace(account=Mock(), repository="")
        service = ScriptService(site, "portal", {}, True)
        stream = BrowserStream()
        service.streams["42"] = stream

        def submit(identifier, line):
            """Split each boundary across consecutive messages from the same page."""
            for text in ("echo\r\nBEG", "INtoken\r\none\r\ntwo", "\r\nthree\r\nENDto", "ken\r\n>>> "):
                stream.receive("page", text)

        def interrupt(identifier, line):
            """Break the connection before a complete end marker arrives."""
            stream.receive("page", "BEGINtoken\nstart")
            stream.disconnect()

        with patch("script_service.uuid.uuid4", return_value=SimpleNamespace(hex="token")):
            for kind in ("python", "django", "postgresql"):
                handle = Console(kind, "42")
                stream.receive("page", "ready")
                site.account.send_line.side_effect = submit
                raw, code = service.execute(handle, "example")
                self.assertEqual(raw, "one\r\ntwo\r\nthree")
                self.assertIsNone(code)
                site.account.send_line.side_effect = interrupt
                with self.assertRaises(StopRun) as stopped:
                    service.execute(handle, "example")
                self.assertEqual(stopped.exception.partial, "start")
                with self.assertRaises(StopRun):
                    service.execute(handle, "example")

    def test_release_tag(self):
        """Resolve an annotated release tag before confirmation without sending a token."""
        from types import SimpleNamespace
        site = SimpleNamespace(account=Mock(), repository="owner/project")
        self.service = ScriptService(site, "portal", {}, True)
        self.service.github = Mock(side_effect=[
            [{"name": "First", "tag_name": "v1"}],
            {"object": {"type": "tag", "sha": "a" * 40}},
            {"object": {"type": "commit", "sha": "b" * 40}},
        ])
        self.ask.side_effect = ["v1", True]
        self.engine('release = select_release()\nlog(release.commit)').run("release")
        self.assertIn("b" * 40, str(self.ask.call_args))
        self.assertEqual(self.records()[-1]["label"], "b" * 40)

    def test_online_only(self):
        """Stop offline runs before a console, API operation or GitHub request."""
        from types import SimpleNamespace
        account = Mock()
        self.service = ScriptService(SimpleNamespace(account=account, repository="x/y"), "portal", {}, False)
        with patch("requests.get") as read:
            for source in ('Console("bash")', 'upload("file", "/a")', 'reload()', 'download("/a", "file")', 'tag = select_release()'):
                with self.assertRaises(WizardError):
                    self.engine(source).run("offline")
            read.assert_not_called()
            self.assertFalse(account.mock_calls)
