"""Keep a private Qt browser profile per installation and a page per console."""

import json
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl, Qt, QEvent
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEngineScript
from PySide6.QtWebEngineWidgets import QWebEngineView

from browser_stream import BrowserStream


DRAIN = """(() => {
    const queue = window.wizardOutput;

    // The login page has no terminal queue.
    if (!queue || !queue.events.length) return "";
    const events = queue.events;
    queue.events = [];
    queue.size = 0;
    return JSON.stringify(events);
})()"""


def observer(origin, path):
    """Return the console observer restricted to the specified origin and path."""
    script = QWebEngineScript()
    script.setName("Wizard console output")
    script.setInjectionPoint(QWebEngineScript.DocumentCreation)
    script.setWorldId(QWebEngineScript.MainWorld)
    script.setRunsOnSubFrames(True)
    code = Path(__file__).with_name("console_stream.js").read_text(encoding="utf-8")
    script.setSourceCode(code.replace("ORIGIN", json.dumps(origin)).replace("PATH", json.dumps(path)))
    return script


class ConsolePage(QObject):
    """Read terminal output on the GUI thread while the dock is visible or hidden."""

    def __init__(self, owner, profile, url):
        """Open one remote console and keep its worker queue separate from the browser."""
        super().__init__(owner)
        self.url = url
        self.stream = BrowserStream()
        self.view = QWebEngineView(profile, owner)
        self.view.hide()
        self.view.setWindowTitle("PythonAnywhere • Sign in for the Wizard")
        self.view.setToolTip("Read console output here. Enter commands in the command field below.")
        self.view.setWhatsThis(self.view.toolTip())
        self.view.page().scripts().insert(observer("https://" + url.host(), url.path()))
        self.busy = False
        self.closed = False
        self.pane = None
        self.generation = 0
        self.view.loadStarted.connect(self.reset)
        self.view.urlChanged.connect(self.navigated)
        self.view.renderProcessTerminated.connect(self.reset)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(75)
        self.view.load(url)

    def reset(self):
        """Stop a recording before a reload can mix old and new messages."""
        self.generation += 1
        self.stream.disconnect()

        # A navigation invalidates the connection even when the API still lists the ID.
        if self.pane:
            self.pane.update_data()

    def navigated(self, url):
        """Show a hidden login page and hide it again when the console returns."""
        login = url.host() == self.url.host() and "/login" in url.path()

        # Scripts can need a login before the first background connection.
        if self.view.isWindow() and (login or url == self.url):
            self.view.setVisible(login)

    def poll(self):
        """Read the selected page only. Keep a single request in flight."""
        url = self.view.url()

        # Login forms and other pages never supply audit output.
        if self.busy or url.host() != self.url.host() or url.path() != self.url.path() or url.scheme() != "https":
            return
        self.busy = True
        generation = self.generation

        def receive(payload):
            """Reject stale replies and forward each message in the order received."""
            self.busy = False

            # Navigation or shutdown can finish before the JavaScript callback.
            if self.closed or generation != self.generation or not payload:
                return
            ready = self.stream.ready.is_set()
            try:
                for packet in json.loads(payload):

                    # A close or overflow event invalidates the active recording.
                    if packet is None:
                        self.reset()

                    # Deliver only complete messages from the current browser page.
                    else:
                        source, text = packet
                        self.stream.receive(source, text)

            # A malformed page response cannot verify command completion.
            except (TypeError, ValueError):
                self.reset()

            # Enable the local command field only when a browser stream is available.
            if self.pane and ready != self.stream.ready.is_set():
                self.pane.update_data()

        self.view.page().runJavaScript(DRAIN, receive)

    def attach(self, pane):
        """Show the browser in the dock and keep the local terminal for history."""
        self.pane = pane
        self.view.setParent(pane)
        pane.layout().insertWidget(2, self.view, 1)
        pane.output.hide()
        pane.command.setParent(pane)
        pane.layout().insertWidget(3, pane.command)
        pane.command.setPlaceholderText("Enter a command and press Enter. Do not enter secrets.")
        pane.command.setToolTip(pane.command.placeholderText())
        pane.command.setWhatsThis(pane.command.toolTip())
        pane.command.installEventFilter(self)
        pane.command.show()
        pane.web = self
        self.view.show()
        pane.update_data()

    def eventFilter(self, watched, event):
        """Recall submitted lines with the arrow keys in the command field."""

        # Leave normal editing shortcuts and the browser login form to Qt.
        if (self.pane and watched is self.pane.command and event.type() == QEvent.KeyPress
                and event.key() in (Qt.Key_Up, Qt.Key_Down)):
            self.pane.output.keyPressEvent(event)
            return True
        return super().eventFilter(watched, event)

    def detach(self):
        """Keep a page alive after the user closes its dock."""

        # A background page must not retain a reference to a deleted command field.
        if self.pane:
            self.pane.command.removeEventFilter(self)
            self.pane = None
        self.view.hide()
        self.view.setParent(None)

    def close(self):
        """Stop the timer and release workers before the profile closes."""
        self.closed = True
        self.pane = None
        self.timer.stop()
        self.reset()
        self.view.hide()
        self.view.deleteLater()
        self.deleteLater()


class BrowserConsoles:
    """Share a background connection with the next dock for the same target."""

    def __init__(self, host):
        """Keep the pages and profiles private to this workspace."""
        self.host = host
        self.pages = {}
        self.profiles = {}

    def open(self, site, identifier, pane=None):
        """Attach a browser or start a hidden session. Return the command stream."""
        account = site.account
        identity = (site.name, account.host, account.username)
        key = identity, str(identifier)

        # A second installation must never inherit the first installation's login.
        if identity not in self.profiles:
            self.profiles[identity] = QWebEngineProfile(self.host)
        profile = self.profiles[identity]
        page = self.pages.get(key)

        # Concurrent docks can display the same remote session independently.
        if pane and getattr(pane, "web", None) and pane.web.url.path().endswith(f"/{identifier}/"):
            return pane.web.stream

        # Reuse a hidden session, but leave a visible browser in its original dock.
        if page is None or (pane and page.view.parentWidget() is not None):
            url = QUrl(f"https://{account.host}/user/{account.username}/consoles/{int(identifier)}/")
            page = ConsolePage(self.host, profile, url)
            page.detach()

            # Keep the first page for any active script when another view opens.
            if key not in self.pages:
                self.pages[key] = page

        # A script without a dock still owns the browser connection.
        if pane:
            page.attach(pane)
        return page.stream

    def release(self, pane, terminate=False):
        """Detach one dock or close its page when the remote session ends."""
        page = getattr(pane, "web", None)

        # A restored offline or unconnected pane has no browser.
        if not page:
            return
        pane.web = None
        page.detach()

        # A terminated page or extra view cannot be reused for another script.
        if terminate or page not in self.pages.values():
            for key, saved in list(self.pages.items()):

                # Never remove another installation's active page.
                if saved is page:
                    del self.pages[key]
            page.close()
        pane.output.show()
        pane.command.hide()

    def shutdown(self):
        """Close browser pages before Qt destroys the account profiles."""
        for page in self.host.findChildren(ConsolePage):
            page.close()
        self.pages.clear()
