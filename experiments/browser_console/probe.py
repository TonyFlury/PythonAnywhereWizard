"""Compare visible and hidden Qt terminal capture against a fixed local WebSocket stream."""

import hashlib
import json
from pathlib import Path
from secrets import token_hex
from base64 import b64encode
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from PySide6.QtCore import Qt, QUrl
from PySide6.QtNetwork import QHostAddress
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebSockets import QWebSocketServer
from PySide6.QtWidgets import QApplication, QDockWidget, QMainWindow


def wait_for(condition, seconds=15):
    """Process Qt events until the check succeeds. Raise TimeoutError on a stalled test."""
    deadline = monotonic() + seconds

    # The browser and the local socket need the Qt event loop to make progress.
    while not condition():

        # Bound each wait so a frozen page cannot block the test indefinitely.
        if monotonic() >= deadline:
            raise TimeoutError(condition.__doc__)
        QTest.qWait(25)


def evaluate(view, expression):
    """Return a JavaScript value from the local fixture after the browser responds."""
    values = []
    view.page().runJavaScript(expression, values.append)
    wait_for(values.__len__)
    return values[0]


def run_case(window, root, package, hidden):
    """Send one fixed burst. Return the observations before and after the dock opens."""
    server = QWebSocketServer("Wizard fixture", QWebSocketServer.NonSecureMode)

    # A loopback listener with a random port keeps this test independent of external services.
    if not server.listen(QHostAddress.LocalHost, 0):
        raise OSError(server.errorString())
    token = token_hex(16)
    source = Path(__file__).with_name("fixture.html").read_text(encoding="utf-8")
    page = root / f"{token}.html"
    source = source.replace("PORT", str(server.serverPort())).replace("SESSION", token)
    script = b64encode((package / "lib/xterm.js").read_bytes()).decode()
    css = b64encode((package / "css/xterm.css").read_bytes()).decode()
    source = source.replace("xterm.js", "data:text/javascript;base64," + script)
    page.write_text(source.replace("xterm.css", "data:text/css;base64," + css), encoding="utf-8")
    dock = QDockWidget("Local console test", window)
    profile = QWebEngineProfile(dock)
    view = QWebEngineView(profile, dock)
    dock.setWidget(view)
    window.addDockWidget(Qt.LeftDockWidgetArea, dock)
    dock.show()
    view.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
    view.load(QUrl.fromLocalFile(str(page)))
    wait_for(server.hasPendingConnections)
    socket = server.nextPendingConnection()

    # Only the local page with the test token can receive the test output.
    if socket.requestUrl().path() != "/" + token:
        raise RuntimeError("Unexpected test client.")
    server.close()
    inputs = []
    socket.textMessageReceived.connect(inputs.append)

    # The hidden test keeps the same browser page alive after the pane closes.
    if hidden:
        dock.hide()
    QTest.qWait(300)
    visibility = evaluate(view, "document.visibilityState")
    observer = Path(__file__).with_name("observe.js").read_text(encoding="utf-8")
    installed = evaluate(view, observer)
    assert installed

    # Use the terminal input interface when there is no visible keyboard target.
    if hidden:
        evaluate(view, r'term.input("tesx\x7ft\r", true); true')

    # Send ordinary Qt keyboard events to the visible terminal.
    else:
        view.setFocus()
        QTest.qWait(100)
        target = view.focusProxy()
        QTest.keyClicks(target, "tesx")
        QTest.keyClick(target, Qt.Key_Backspace)
        QTest.keyClick(target, Qt.Key_T)
        QTest.keyClick(target, Qt.Key_Return)

    def submitted():
        """Wait until the local server receives the end of the input line."""
        return "".join(inputs).endswith("\r")

    wait_for(submitted)
    payload = "".join(f"ROW{i:05d} " + "X" * 56 + "\r\n" for i in range(40000))
    payload += "\033[32mEND-OF-TEST\033[0m"
    expected = hashlib.sha256(payload.encode()).hexdigest()
    size = 32768
    parts = range(0, len(payload), size)
    for offset in parts:
        socket.sendTextMessage(payload[offset:offset + size])

    def complete():
        """Check that xterm has parsed all of the messages."""
        return evaluate(view, f"received.length === {len(parts)} && pending === 0")

    def reported():
        """Wait for the browser to calculate both digests."""
        return evaluate(view, "result !== null")

    wait_for(complete)
    QTest.qWait(300)
    evaluate(view, "report(); true")
    wait_for(reported)
    result = json.loads(evaluate(view, "JSON.stringify(result)"))
    result["observedRows"] = evaluate(view, "seen.size")
    result["qtHash"] = hashlib.sha256(evaluate(view, 'writes.join("")').encode()).hexdigest()
    dock.show()
    QTest.qWait(500)
    result.update(initial=visibility, expected=expected, bytes=len(payload.encode()),
                  receivedInput="".join(inputs), connected=socket.isValid(),
                  reopened=evaluate(view, 'document.body.innerText.includes("END-OF-TEST")'))
    print(json.dumps(result), flush=True)
    socket.close()
    dock.hide()
    view.page().deleteLater()
    QTest.qWait(100)
    dock.deleteLater()
    QTest.qWait(100)
    return result


def main():
    """Run the two local cases with xterm.js from the supplied package directory."""
    package = Path(sys.argv[1])
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    window = QMainWindow()
    window.resize(850, 530)
    window.show()
    with TemporaryDirectory() as directory:
        root = Path(directory)
        for hidden in (False, True):
            result = run_case(window, root, package, hidden)
            assert result["visibility"] == result["initial"] == ("visible", "hidden")[hidden]
            assert result["receivedInput"] == result["keys"] == "tesx\x7ft\r"
            assert result["socket"] == result["qtHash"] == result["terminal"] == result["expected"]
            assert result["connected"] and result["reopened"]
    window.close()


# Imports must not start a browser or a local server.
if __name__ == "__main__":
    main()
