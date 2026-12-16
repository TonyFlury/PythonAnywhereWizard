/** Count synthetic marker IDs on the public test page only. Keep no message bodies. */
(function installMarkerCounter() {

    // Never install this experiment on account pages or other sites.
    if (location.origin !== "https://console.python.org") return;
    window.testRows = new Set();
    window.messageCount = 0;

    /** Count only complete, numbered public test markers in text messages. */
    function countMarkers(event) {
        window.messageCount++;

        // Binary messages have no defined text representation in this experiment.
        if (typeof event.data !== "string") return;
        for (const row of event.data.matchAll(/WZprobe[VHB][0-9]{3}/g)) testRows.add(row[0]);
    }

    /** Observe incoming test data without changing the application's message handler. */
    class PublicTestSocket extends WebSocket {
        /** Retain the browser's connection options and attach the marker counter. */
        constructor(...options) {
            super(...options);
            this.addEventListener("message", countMarkers);
        }
    }
    window.WebSocket = PublicTestSocket;
})();
