"""Check visible and hidden output on the public Python.org shell without account data."""

import json
from pathlib import Path
from PySide6.QtCore import QUrl, Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEngineScript
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QMainWindow, QDockWidget
from live import submit
from probe import evaluate, wait_for


def report(view, stage):
    """Print and return the unique marker counts for the page and the transport."""
    script = """(() => {
        const doc = frames[0].frames[0].document;
        const snapshot = new Set(doc.body.innerText.match(/WZprobe[VHB][0-9]{3}/g) || []);
        /** Return unique rows for the visible, hidden and background input tests. */
        function counts(rows) {
            const totals = {V:0,H:0,B:0};
            for (const row of rows) totals[row[7]]++;
            return totals;
        }
        const stream = new Set();
        let messages = 0;
        for (const page of [window, frames[0], frames[0].frames[0]]) {
            messages += page.messageCount || 0;
            for (const row of page.testRows || []) stream.add(row);
        }
        return JSON.stringify({state:doc.visibilityState, snapshot:counts(snapshot),
                               observed:counts(seen), messages, stream:counts(stream)});
    })()"""
    result = json.loads(evaluate(view, script))
    print(stage, result, flush=True)
    return result


def main():
    """Use a fixed Python command to compare the page before, during and after hiding."""
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    window = QMainWindow()
    profile = QWebEngineProfile()
    dock = QDockWidget("Python.org public console", window)
    view = QWebEngineView(profile, dock)
    dock.setWidget(view)
    window.addDockWidget(Qt.LeftDockWidgetArea, dock)
    window.resize(940, 550)
    window.show()
    counter = QWebEngineScript()
    counter.setName("Public test marker counts")
    counter.setInjectionPoint(QWebEngineScript.DocumentCreation)
    counter.setWorldId(QWebEngineScript.MainWorld)
    counter.setRunsOnSubFrames(True)
    counter.setSourceCode(Path(__file__).with_name("public_markers.js").read_text(encoding="utf-8"))
    view.page().scripts().insert(counter)
    view.load(QUrl("https://console.python.org/python-dot-org-console/"))
    try:
        def ready():
            """Wait for the Python prompt in the public terminal frame."""
            return evaluate(view, 'frames[0]?.frames[0]?.document?.body?.innerText.includes(">>>")')

        wait_for(ready, 25)
        QTest.mouseClick(view.focusProxy(), Qt.LeftButton, pos=QPoint(80, 100))
        observer = """(() => {
            const doc = frames[0].frames[0].document;
            window.seen = new Set();
            /** Collect only numbered test output, including lines lost on the next repaint. */
            function scan() {
                const rows = doc.body.innerText.matchAll(/WZprobe[VHB][0-9]{3}/g);
                for (const row of rows) seen.add(row[0]);
            }
            new MutationObserver(scan).observe(doc.body, {subtree:true, childList:true, characterData:true});
            return true;
        })()"""
        installed = evaluate(view, observer)
        print("Observer installed", installed, flush=True)
        submit(view, r"import time; print(''.join('WZprobeV%03d\n'%i for i in range(120))); time.sleep(5); print(''.join('WZprobeH%03d\n'%i for i in range(120)))")
        QTest.qWait(3000)
        visible = report(view, "visible")
        dock.hide()
        QTest.qWait(5200)
        hidden = report(view, "hidden")
        submit(view, "print('WZprobeB%03d'%1)")
        QTest.qWait(2000)
        background = report(view, "background input")
        dock.show()
        QTest.qWait(1300)
        restored = report(view, "restored")
        assert visible["state"] == restored["state"] == "visible"
        assert hidden["state"] == background["state"] == "hidden"
        assert visible["stream"]["V"] == hidden["stream"]["H"] == 120
        assert background["stream"]["B"] == restored["snapshot"]["B"] == 1
    finally:
        window.close()
        view.page().deleteLater()
        QTest.qWait(100)


# Import the test helpers without opening a network connection.
if __name__ == "__main__":
    main()
