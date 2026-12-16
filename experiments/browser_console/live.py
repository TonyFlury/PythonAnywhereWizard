"""Run an opt-in display test in an isolated PythonAnywhere Bash console."""

from secrets import token_hex

from PySide6.QtCore import Qt, QUrl, QTimer, QEvent
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QMainWindow, QLabel, QPushButton, QDockWidget, QToolBar
from probe import evaluate


def submit(view, command):
    """Send a fixed test line to the focused terminal without using the clipboard."""
    target = view.focusProxy()
    for character in command:
        for event in (QEvent.KeyPress, QEvent.KeyRelease):
            key = QKeyEvent(event, ord(character.upper()), Qt.NoModifier, character)
            QApplication.sendEvent(target, key)
    QTest.keyClick(target, Qt.Key_Return)


class LiveWindow(QMainWindow):
    """Offer one manual Bash test. Keep sign-in data inside an off-the-record profile."""

    def __init__(self, profile):
        """Open the sign-in page and wait for the operator to select a test console."""
        super().__init__()
        self.setWindowTitle("Wizard • PythonAnywhere browser experiment")
        self.resize(1160, 750)
        self.bar = QToolBar()
        self.addToolBar(self.bar)
        self.start = QPushButton("Run Bash test")
        self.start.setToolTip("Print numbered lines in this disposable Bash console. The test does not change files.")
        self.start.setWhatsThis(self.start.toolTip())
        self.start.clicked.connect(self.run)
        self.bar.addWidget(self.start)
        self.state = QLabel("   Sign in, open a disposable Bash console, click its prompt, then select Run Bash test.")
        self.bar.addWidget(self.state)
        self.dock = QDockWidget("PythonAnywhere • private session", self)
        self.dock.setFeatures(QDockWidget.NoDockWidgetFeatures)
        self.view = QWebEngineView(profile, self.dock)
        self.dock.setWidget(self.view)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.dock)
        self.view.page().newWindowRequested.connect(self.open_tab)
        self.view.load(QUrl("https://www.pythonanywhere.com/login/"))

    def open_tab(self, request):
        """Keep console links inside the same temporary profile."""
        request.openIn(self.view.page())

    def run(self):
        """Start the fixed test only on the selected HTTPS console page."""
        url = self.view.url()

        # Do not type or observe anything on login pages or third-party sites.
        if (url.scheme() != "https" or url.host() not in ("www.pythonanywhere.com", "eu.pythonanywhere.com")
                or "/consoles/" not in url.path() or not url.path().rstrip("/").split("/")[-1].isdigit()):
            self.state.setText("   Open a Bash console first. Wait for the prompt.")
            print("Waiting for a console page.", flush=True)
            return
        self.target = url
        self.start.setEnabled(False)
        self.token = "WZ" + token_hex(4)
        self.state.setText("   Test active. Do not type until the test ends.")
        self.view.setFocus()
        QTimer.singleShot(400, self.send)

    def send(self):
        """Submit two short output bursts with a delay for the hidden test."""

        # Navigation during the focus delay cancels input to prevent delivery to a different page.
        if self.view.url() != self.target:
            self.start.setEnabled(True)
            self.state.setText("   Page changed. Select the test console again.")
            return
        print("Starting live test", flush=True)
        submit(self.view, "printf '" + self.token + "V%03d\\n' {1..120}; sleep 6; printf '" +
               self.token + "H%03d\\n' {1..120}")
        QTimer.singleShot(3200, self.hide_test)

    def sample(self, stage):
        """Return only test marker counts and rendering information from same-origin frames."""
        script = """(() => {
            const rows=[];
            function scan(w) {
                try {
                    const doc=w.document, text=doc.body.innerText;
                    rows.push([doc.visibilityState,doc.querySelectorAll('canvas').length,
                        (text.match(/TOKENV[0-9]{3}/g)||[]).length,
                        (text.match(/TOKENH[0-9]{3}/g)||[]).length]);
                    for(let i=0;i<w.frames.length;i++) scan(w.frames[i]);
                } catch(e) {rows.push(['unavailable']);}
            }
            scan(window);
            return JSON.stringify(rows);
        })()""".replace("TOKEN", self.token)
        print(stage, evaluate(self.view, script), flush=True)

    def hide_test(self):
        """Measure the visible burst before hiding the dock."""
        self.sample("visible")
        self.dock.hide()
        self.state.setText("   Background test active. The console will reopen in 8 seconds.")
        QTimer.singleShot(8000, self.restore)

    def restore(self):
        """Measure the background burst and restore the same page."""
        self.sample("hidden")
        self.dock.show()
        QTimer.singleShot(1500, self.finish)

    def finish(self):
        """Report the final counts and let the operator inspect the console."""
        self.sample("restored")
        self.state.setText("   Test complete. Check the output. Close the window to discard this browser session.")
        self.start.setEnabled(True)


def main():
    """Keep the private profile alive until the operator closes the window."""
    app = QApplication([])
    profile = QWebEngineProfile()
    window = LiveWindow(profile)
    window.show()
    app.exec()
    window.view.page().deleteLater()
    QTest.qWait(100)


# Require an explicit launch for a real sign-in session.
if __name__ == "__main__":
    main()
