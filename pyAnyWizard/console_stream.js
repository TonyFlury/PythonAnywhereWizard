/** Observe only terminal output on the selected console. Do not read form or keyboard data. */
(function install() {
    try {

        // Leave sign-in pages, unrelated tabs and external frames alone.
        if (window.top.location.origin !== ORIGIN || window.top.location.pathname !== PATH ||
            location.origin !== ORIGIN) return;
    } catch (error) {
        return;
    }

    // Use one queue for the console and its same-origin terminal frames.
    if (!window.top.wizardOutput) window.top.wizardOutput = {events:[], size:0};
    const queue = window.top.wizardOutput;

    /** Mark a broken recording before the next connection can supply data. */
    function lost() {
        queue.events.push(null);
    }

    /** Receive terminal text from the console transport. Ignore heartbeats. */
    function observe(event) {
        const data = event.data;

        // Accept only the text array format used by the console.
        if (typeof data !== "string" || !data.startsWith("a[")) {

            // A close message or an unsupported payload invalidates an active recording.
            if (this.wizardActive && data !== "h" && data !== "o") lost();
            return;
        }
        try {
            const parts = JSON.parse(data.slice(1));
            for (const part of parts) {

                // An unexpected packet must never be reported as a complete command.
                if (typeof part !== "string") return lost();
                this.wizardActive = true;
                queue.size += part.length;

                // Stop the recording if the desktop cannot drain the queue fast enough.
                if (queue.size > 8388608) {
                    queue.events = [null];
                    queue.size = 0;
                    return;
                }
                queue.events.push([this.wizardId, part]);
            }
        } catch (error) {
            lost();
        }
    }

    /** Report a connection loss only for a socket that supplied terminal text. */
    function closed() {

        // Other page connections do not belong to this recording.
        if (this.wizardActive) lost();
    }

    /** Keep the browser's own socket and add a receive-only observer. */
    class ConsoleSocket extends WebSocket {
        /** Keep all connection options and assign a unique source to each stream. */
        constructor(...options) {
            super(...options);
            this.wizardId = crypto.randomUUID();
            this.addEventListener("message", observe);
            this.addEventListener("close", closed);
        }
    }
    window.WebSocket = ConsoleSocket;

    /** Direct terminal input would bypass the Wizard audit commit. */
    function blockInput(event) {
        event.preventDefault();
        event.stopImmediatePropagation();
    }
    for (const type of ["keydown","keyup","keypress","beforeinput","paste","drop","compositionstart"]) {
        window.addEventListener(type, blockInput, true);
    }
})();
