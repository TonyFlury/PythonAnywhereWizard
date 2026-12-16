"""Transfer console output from the browser to one audited worker at a time."""

import re
from queue import Empty, Queue
from threading import Event, Lock
from time import monotonic


class OutputGap(Exception):
    """Stop a command when its browser cannot supply a complete response."""

    def __init__(self, message, partial=""):
        """Keep the known response prefix for the audit trail."""
        super().__init__(message)
        self.partial = partial


class BrowserStream:
    """Keep the browser connection independent of the visible console dock."""

    def __init__(self):
        """Start with no verified stream or active reader."""
        self.ready = Event()
        self.lock = Lock()
        self.reader = None
        self.source = None

    def disconnect(self):
        """Invalidate the active recording on navigation, socket loss or shutdown."""
        with self.lock:
            self.ready.clear()
            self.source = None

            # Do not join output from different connections.
            if self.reader is not None:
                self.reader.put(None)
                self.reader = None

    def receive(self, source, text):
        """Pass one ordered browser message to the current command."""
        with self.lock:

            # A new socket can replay old output. Stop before accepting it.
            if self.source != source and self.reader is not None:
                self.reader.put(None)
                self.reader = None
            self.source = source
            self.ready.set()

            # Ignore idle messages outside a command recording.
            if self.reader is not None:
                self.reader.put(text)

    def start(self):
        """Reserve a connected stream before submission or raise OutputGap."""
        with self.lock:

            # A command without an observer could lose its entire response.
            if not self.ready.is_set() or self.reader is not None:
                raise OutputGap("Console recording unavailable or busy. Check the browser connection.")
            self.reader = Queue()
            return self.reader

    def release(self, reader):
        """Release only the reader that started the operation."""
        with self.lock:

            # An old worker must not disconnect a replacement session.
            if self.reader is reader:
                self.reader = None


def collect(reader, start, end, bash, publish=None, timeout=120):
    """Return the marked response and exit code. Keep incomplete output on loss or timeout."""
    pending = ""
    parts = []
    started = False
    deadline = monotonic() + timeout
    begin = re.compile(r"(?:^|\n)" + re.escape(start) + r"\r?\n")
    suffix = r"\r?\n"

    # Bash reports the exit code on the same line as the end marker.
    if bash:
        suffix = r":(\d{1,3})\r?\n"
    finish = re.compile(r"\r?\n" + re.escape(end) + suffix)

    def save(text):
        """Send complete text to the audit writer and retain the result for the script."""
        parts.append(text)

        # Secret-bearing runs defer display until the engine masks the complete response.
        if publish and text:
            publish(text.encode())

    # Only an independent end marker confirms completion.
    while monotonic() < deadline:
        try:
            chunk = reader.get(timeout=max(0, deadline - monotonic()))

        # Never retry a command after a timeout.
        except Empty:
            break

        # A disconnected socket cannot supply the remaining data.
        if chunk is None:
            break
        pending += chunk

        # The command echo and old prompt precede the start marker.
        if not started:
            match = begin.search(pending)

            # Retain a possible partial marker across message boundaries.
            if not match:
                pending = pending[-(len(start) + 4):]
                continue
            pending = pending[match.end():]
            started = True
        match = finish.search(pending)

        # Exclude both the marker and the next prompt from the command result.
        if match:
            save(pending[:match.start()])
            code = None

            # Other interpreters use the diagnostic rules in Result.
            if bash:
                code = int(match[1])
            return "".join(parts), code

        keep = len(end) + 12

        # Keep enough text to recognise a split end marker and its exit code.
        if len(pending) > keep:
            save(pending[:-keep])
            pending = pending[-keep:]

    # Preserve the final unconfirmed bytes only when a start marker was present.
    if started:
        save(pending)
    raise OutputGap("Incomplete browser output. Check the remote session.", "".join(parts))
