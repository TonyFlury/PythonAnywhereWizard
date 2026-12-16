"""Check browser ownership and output recording without a remote account."""

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pyAnyWizard"))

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from browser_console import BrowserConsoles
from browser_stream import BrowserStream, OutputGap
from terminal import TerminalView


class BrowserTest(unittest.TestCase):
    """Check that each script keeps its browser when its dock closes."""

    def pane(self):
        """Return a new console dock body with the standard command field."""
        pane = QWidget()
        pane.output = TerminalView()
        pane.command = pane.output.command
        pane.update_data = Mock()
        layout = QVBoxLayout(pane)
        layout.addWidget(QWidget())
        layout.addWidget(pane.output)
        return pane

    def browser_profile(self, owner):
        """Represent a private profile when Chromium is unavailable."""
        return Mock()

    def browser_view(self, profile, owner):
        """Supply a Qt widget without starting a Chromium process in restricted tests."""
        view = QWidget(owner)
        view.page = Mock()
        view.loadStarted = Mock()
        view.urlChanged = Mock()
        view.renderProcessTerminated = Mock()
        view.load = self.load
        return view

    def test_reopen(self):
        """Reuse the live stream across two docks and isolate different installations."""
        app = QApplication.instance() or QApplication([])
        owner = QWidget()
        browsers = BrowserConsoles(owner)
        account = SimpleNamespace(host="example.invalid", username="example")
        site = SimpleNamespace(name="One", account=account)
        # Run the real Qt lifecycle test only where Chromium can start its sandbox.
        if os.environ.get("PAW_TEST_WEBENGINE") == "1":
            loader = patch("browser_console.QWebEngineView.load")

        # Keep the same widget ownership checks in restricted offline builds.
        else:
            self.load = Mock()
            from contextlib import nullcontext
            loader = nullcontext(self.load)
            for name, factory in (("QWebEngineView", self.browser_view), ("QWebEngineProfile", self.browser_profile)):
                replacement = patch("browser_console." + name, factory)
                replacement.start()
                self.addCleanup(replacement.stop)
        with loader as load:
            try:
                stream = browsers.open(site, "42")
                stream.receive("socket", "old prompt")
                reader = stream.start()
                first = self.pane()
                self.assertIs(browsers.open(site, "42", first), stream)
                page = first.web
                browsers.release(first)
                self.assertTrue(page.view.isHidden())
                stream.receive("socket", "background")
                second = self.pane()
                self.assertIs(browsers.open(site, "42", second), stream)
                self.assertIs(second.web, page)
                self.assertEqual(reader.get_nowait(), "background")
                self.assertEqual(load.call_count, 1)
                other = SimpleNamespace(name="Two", account=account)
                self.assertIsNot(browsers.open(other, "42"), stream)
                self.assertEqual(len(browsers.profiles), 2)
                for profile in browsers.profiles.values():
                    self.assertTrue(profile.isOffTheRecord())
                browsers.release(second, terminate=True)
                self.assertIsNone(reader.get_nowait())
                self.assertFalse(stream.ready.is_set())
            finally:
                browsers.shutdown()
                QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
                app.processEvents()

    def test_socket_change(self):
        """Reject concurrent readers and exclude replay after a socket change."""
        stream = BrowserStream()
        stream.receive("first", "ready")
        reader = stream.start()
        with self.assertRaises(OutputGap):
            stream.start()
        stream.receive("first", "partial")
        stream.receive("second", "replay")
        self.assertEqual(reader.get_nowait(), "partial")
        self.assertIsNone(reader.get_nowait())
        replacement = stream.start()
        stream.release(reader)
        stream.receive("second", "new")
        self.assertEqual(replacement.get_nowait(), "new")
