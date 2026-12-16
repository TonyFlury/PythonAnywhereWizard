"""Render terminal snapshots and edit pending input at the remote cursor."""

from copy import copy, deepcopy
from itertools import groupby
from hashlib import sha256
from tempfile import NamedTemporaryFile
from pathlib import Path
import json
import re
import shlex

import pyte
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QTextCharFormat, QTextCursor, QKeySequence, QPainter
from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit

PALETTE = {
    "black": "#101922", "red": "#ff7979", "green": "#79e6aa", "brown": "#e9c46a",
    "blue": "#80afff", "magenta": "#da9cf1", "cyan": "#60dbe2", "white": "#d9e5ed",
    "brightblack": "#8799a8", "brightred": "#ff9999", "brightgreen": "#adffc4",
    "brightbrown": "#ffe990", "brightblue": "#a4cfff", "brightmagenta": "#f2bfff",
    "brightcyan": "#a1f6ff", "brightwhite": "#ffffff",
}
BACKGROUND = "#142d3f"
FOREGROUND = "#a5f3d9"
REPLAY_LIMIT = 65536


def bash_setup_lines(session):
    """Return display text for the verified Bash profile. Never submit this text to the shell."""

    # Other interpreters do not run Bash commands.
    if Path(session.get("executable", "")).name != "bash":
        return ""
    lines = []
    directory = session.get("working_directory")
    environment = session.get("environment")

    # Show only the operations that apply to this profile.
    if directory:
        lines.append("cd " + shlex.quote(directory))

    # Quote the activation path as a single shell argument.
    if environment:
        lines.append("source " + shlex.quote(environment.rstrip("/") + "/bin/activate"))
    return "".join(line + "\r\n" for line in lines)


def clean_setup_echo(text):
    """Remove repeated Bash setup echoes from raw snapshots and older saved displays."""

    # Ordinary console output must retain its exact text and terminal controls.
    if "PAW:" not in text or "printf" not in text:
        return text
    output = []
    start = 0
    for match in re.finditer(r"PAW:([a-f0-9]{32})(?:\r\n|\n|\r|$)", text):
        before = text[start:match.start()]
        token = match.group(1)
        end = r"printf 'PAW:%s\n' " + token
        flattened = re.sub(r"[\r\n]", "", before)

        # Require the same token in the generated command and its result.
        if not flattened.rstrip().endswith(end):
            continue
        # Match the first copy even if the terminal wrapped a path or the token.
        first = flattened.index(token)
        prefix = re.search(r"\{ (?:builtin cd -- |\[\[ |source |export DJANGO_SETTINGS_MODULE=)", flattened[:first])
        offset = flattened.rfind(end, 0, first + len(token))

        # A truncated snapshot can start inside the first shell check.
        if prefix:
            offset = prefix.start()
        # An incomplete first command can start after the original path.
        elif offset < 0:
            offset = 0
        echo = flattened[offset:]
        position = 0

        # Map the unwrapped command back to the start of its original terminal line.
        for line in before.splitlines(keepends=True):
            width = len(line.rstrip("\r\n"))

            # The first setup line can include a prompt. Replace it with the clean commands.
            if position + width > offset:
                break
            output.append(line)
            position += width
        session = {"executable": "bash"}
        for field, prefix in (("working_directory", "builtin cd -- "), ("environment", "source ")):
            position = echo.find(prefix)

            # A short API snapshot can contain only the end of the command.
            if position < 0:
                continue
            try:

                # Use shell word boundaries so paths can contain spaces or apostrophes.
                words = shlex.shlex(echo[position + len(prefix):], posix=True)
                words.whitespace_split = True
                words.commenters = ""
                value = next(words, "")

            # An incomplete quoted path must never appear as a valid command.
            except ValueError:
                continue

            # Display only absolute paths from a recognised setup instruction.
            if value.startswith("/") and value.isprintable():
                session[field] = value

                # The profile stores the environment directory without the activation file.
                if field == "environment":
                    session[field] = value.removesuffix("/bin/activate")
        output.append(bash_setup_lines(session))
        start = match.end()
    output.append(text[start:])
    return "".join(output)


class ConsoleCache:
    """Store the latest terminal stream separately from workspace preferences."""

    def __init__(self, directory, site, identifier):
        """Identify a remote session without storing credentials in the file name."""
        identity = [site.name, site.account.host, site.account.username, str(identifier)]
        key = sha256(json.dumps(identity).encode()).hexdigest()
        self.path = directory / "console-cache" / (key + ".json")

    def restore(self, view):
        """Replay a saved screen. Return False if this console has no cache."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))

        # A new session has no saved output.
        except FileNotFoundError:
            return False

        # Reject damaged files before changing the terminal.
        if not isinstance(data, list) or len(data) != 2 or not all(isinstance(s, str) for s in data):
            raise ValueError("Invalid console cache.")
        stream, previous = data

        # A saved recording can differ from the short snapshot used for overlap checks.
        if max(len(stream), len(previous)) > REPLAY_LIMIT:
            raise ValueError("Invalid console history.")
        view.display_snapshot(stream)
        view.previous = previous
        return True

    def save(self, view):
        """Replace the private cache after a complete write. Propagate file errors."""
        self.path.parent.mkdir(mode=0o700, exist_ok=True)
        with NamedTemporaryFile(dir=self.path.parent, delete=False) as file:
            temporary = Path(file.name)
        try:
            temporary.write_text(json.dumps([view.replay, view.previous]), encoding="utf-8")
            temporary.replace(self.path)
        finally:
            temporary.unlink(missing_ok=True)


def colour(name, default):
    """Map a terminal colour name or RGB value to a Qt colour."""

    # A reset restores the original foreground or background.
    if name == "default":
        return QColor(default)
    return QColor(PALETTE.get(name, "#" + name))


def style(cell):
    """Return the attributes of a cell without its text."""
    return cell._replace(data="")


def formatting(cell):
    """Translate terminal attributes to a Qt text format."""
    foreground = colour(cell.fg, FOREGROUND)
    background = colour(cell.bg, BACKGROUND)

    # Reverse video swaps both colours until the next reset.
    if cell.reverse:
        foreground, background = background, foreground
    fmt = QTextCharFormat()
    fmt.setForeground(foreground)
    fmt.setBackground(background)
    fmt.setFontItalic(cell.italics)
    fmt.setFontUnderline(cell.underscore)
    fmt.setFontStrikeOut(cell.strikethrough)

    # Leave the default font weight intact for normal text.
    if cell.bold:
        fmt.setFontWeight(QFont.Bold)
    return fmt


def edited_line(line):
    """Return the visible line after local terminal edits. Keep normal text and indentation."""

    # Ordinary command text needs no terminal processing.
    if not re.search(r"[\x00-\x08\x0b-\x1f\x7f]", line):
        return line

    # A raw Backspace at the end of input removes a character without a subsequent redraw.
    if line.endswith("\b") and not line.endswith("\b \b"):
        line += "\x1b[K"

    # Some saved inputs contain the Delete key code instead of the terminal's erase sequence.
    line = line.replace("\x7f", "\b\x1b[P").replace("\x1b[3~", "\x1b[P")
    screen = pyte.Screen(max(80, 2 * len(line) + 1), 1)
    pyte.Stream(screen).feed(line)
    return screen.display[0].rstrip(" ")


def audit_command(text):
    """Return the final command for the audit tree and playback. Keep multiline commands separate."""
    return "\n".join(map(edited_line, text.replace("\r\n", "\n").rstrip("\r\n").split("\n")))


def render_transcript(view, text):
    """Show saved text and terminal colours without letting cursor controls erase earlier commands."""
    screen = pyte.Screen(1, 1)
    cursor = QTextCursor(view.document())
    cursor.beginEditBlock()
    start = 0
    # Omit residual control bytes such as a bell. Keep tabs and line breaks in the text.
    controls = r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|[\x00-\x08\x0b-\x1f\x7f]"
    for control in re.finditer(controls, text):
        cursor.insertText(text[start:control.start()], formatting(screen.cursor.attrs))
        start = control.end()
        match = re.fullmatch(r"\x1b\[([0-9;]*)m", control.group())

        # Limit the length of colour codes to avoid large numbers in damaged records.
        if match and len(match[1]) <= 128:
            values = [int(value or 0) for value in match[1].split(";")]
            screen.select_graphic_rendition(*values)
    cursor.insertText(text[start:], formatting(screen.cursor.attrs))
    cursor.endEditBlock()
    view.moveCursor(QTextCursor.Start)


def overlap_length(previous, text):
    """Return the number of leading characters already in the previous snapshot."""
    overlap = min(len(previous), len(text))

    # The server can drop the start of the previous response as output grows.
    while overlap and not previous.endswith(text[:overlap]):
        overlap -= 1
    return overlap


class TerminalView(QPlainTextEdit):
    """Keep an independent terminal screen and parser for each console pane."""

    def __init__(self):
        """Set up a terminal with an initial size for use before Qt shows the pane."""
        super().__init__()
        self.setReadOnly(True)
        self.setObjectName("terminal")
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.command = QLineEdit(self)
        self.command.hide()
        self.command.setEnabled(False)
        self.command.cursorPositionChanged.connect(self.paint_screen)
        self.command.textChanged.connect(self.paint_screen)
        self.caret = None
        self.pending = ""
        self.history = []
        self.history_index = 0
        self.previous = ""
        self.columns, self.rows = 80, 24
        self.reset_stream()
        self.resize_timer = QTimer(self, singleShot=True)
        self.resize_timer.timeout.connect(self.fit_to_viewport)

    def resizeEvent(self, event):
        """Update the Qt viewport and combine successive changes to the pane size."""
        super().resizeEvent(event)
        self.resize_timer.start(60)

    def fit_to_viewport(self):
        """Fit complete cells in the pane. Rebuild the display from saved output."""
        self.resize_timer.stop()
        area = self.viewport().size()
        margin = 2 * self.document().documentMargin()
        width = QFontMetricsF(self.font()).horizontalAdvance("M")
        height = self.blockBoundingRect(self.document().firstBlock()).height()
        columns = int((area.width() - margin - self.cursorWidth()) / max(1, width))
        rows = int((area.height() - margin) / max(1, height))

        # Keep the last usable size while Qt hides or collapses the pane.
        if not self.isVisible() or columns < 1 or rows < 1:
            return

        # A change of less than one cell can leave the grid size unchanged.
        if (columns, rows) == (self.columns, self.rows):
            return
        screen, stream = self.new_screen(columns, rows)
        try:
            stream.feed(self.replay)

        # A partial escape sequence in saved output can prevent a complete replay.
        except (TypeError, ValueError, IndexError):
            return
        self.columns, self.rows = columns, rows
        self.screen, self.stream = screen, stream
        self.history_rows = None
        self.paint_screen()

    def keyPressEvent(self, event):
        """Edit one local line. Keep copying and scrolling available in saved output."""

        bar = self.verticalScrollBar()

        # Scroll through output without moving the insertion point in the command.
        if event.key() in (Qt.Key_PageUp, Qt.Key_PageDown):
            direction = {Qt.Key_PageUp: -1, Qt.Key_PageDown: 1}[event.key()]
            bar.setValue(bar.value() + direction * max(1, bar.pageStep() - 1))
            return

        # Let Qt copy selected terminal text or navigate a read-only screen.
        if (not self.command.isEnabled() or self.command.isReadOnly()
                or event.matches(QKeySequence.Copy)):
            super().keyPressEvent(event)
            return
        bar.setValue(bar.maximum())

        # Paste only a single line. Never send clipboard contents automatically.
        if event.matches(QKeySequence.Paste):
            text = QApplication.clipboard().text()

            # Reject control characters before they can affect terminal state.
            if text.isprintable():
                self.command.insert(text)
            return

        # Keep history local to this console and require Enter to submit it.
        if event.key() in (Qt.Key_Up, Qt.Key_Down):
            delta = {Qt.Key_Up: -1, Qt.Key_Down: 1}[event.key()]
            self.history_index = max(0, min(len(self.history), self.history_index + delta))
            self.command.setText((self.history + [""])[self.history_index])
            return

        # Do not let a hidden editor put a Return event back into its parent.
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.command.returnPressed.emit()
            return
        self.command.keyPressEvent(event)

    def begin_input(self, command):
        """Keep a temporary echo until the server supplies the actual response."""
        self.pending = command
        self.history.append(command)
        self.history_index = len(self.history)
        self.command.clear()
        self.paint_screen()

    @staticmethod
    def new_screen(columns, rows):
        """Return a screen of the specified size and its terminal parser."""
        screen = pyte.HistoryScreen(columns, rows, history=1000)
        stream = pyte.Stream(screen)

        # The API already decoded Unicode. Enable DEC line drawing character sets.
        stream.use_utf8 = False
        return screen, stream

    def reset_stream(self):
        """Clear the screen and saved output after a break in the data stream."""
        self.screen, self.stream = self.new_screen(self.columns, self.rows)
        self.history_rows = None
        self.previous = ""
        self.replay = ""

    def display_snapshot(self, text):
        """Feed only new characters. Return False when a snapshot has no overlap."""

        # An unchanged result must not repeat cursor movement or scrolling.
        if text == self.previous:
            return True
        overlap = overlap_length(self.previous, text)
        continuous = not self.previous or bool(overlap)

        # A missing span can contain an escape sequence or a terminal reset.
        if not continuous:
            self.reset_stream()
        self.append_stream(clean_setup_echo(text[overlap:]), text)
        return continuous

    def append_stream(self, data, snapshot):
        """Apply terminal data and keep the remote snapshot for later overlap checks."""
        try:
            self.stream.feed(data)

        # An invalid sequence must not leave the parser in a partial state.
        except (TypeError, ValueError, IndexError):
            self.reset_stream()
            raise ValueError("Cannot interpret the console output.") from None
        self.replay = (self.replay + data)[-REPLAY_LIMIT:]
        self.previous = snapshot
        self.paint_screen()

    def paint_screen(self):
        """Overlay editable input on a copy. Keep the remote screen unchanged."""
        vertical = self.verticalScrollBar()
        top = vertical.value()
        left = self.horizontalScrollBar().value()
        reviewing = top < vertical.maximum()
        screen = self.screen
        self.caret = None
        position = None

        # Only the active line can affect the preview. Never cache unsubmitted input.
        if self.pending or (self.command.isEnabled() and not self.command.isReadOnly()):
            history = self.screen.history
            preview = history._replace(top=copy(history.top), bottom=copy(history.bottom))
            screen = deepcopy(self.screen, {id(history): preview})
            text = self.pending or self.command.text()
            split = len(text.encode("utf-16-le")[:self.command.cursorPosition() * 2]
                        .decode("utf-16-le", errors="ignore"))
            screen.draw(text[:split])
            y, x = screen.cursor.y, screen.cursor.x
            screen.draw(text[split:])

            # An input preview must not expose a cursor on a hidden or busy terminal.
            if not self.pending and not screen.cursor.hidden:
                position = (y, x)
        rows = []
        for y in range(screen.lines):
            line = screen.buffer[y]
            row = [line[x] for x in range(screen.columns)]

            # Keep coloured blanks and indentation but omit unused trailing cells.
            while row and row[-1] == screen.default_char:
                row.pop()
            rows.append(row)

        # Do not add blank lines below the last visible output.
        while rows and not rows[-1] and (position is None or len(rows) > position[0] + 1):
            rows.pop()

        # Reuse the formatted scrollback on each keystroke until the screen scrolls.
        signature = tuple(map(id, screen.history.top))
        cursor = QTextCursor(self.document())
        cursor.beginEditBlock()

        # Scrolling or resetting the terminal changes the list of retained rows.
        if signature != self.history_rows:

            # Track the same visible line when the history drops its oldest rows.
            if reviewing and self.history_rows and top < len(self.history_rows):
                anchor = self.history_rows[top]

                # The first retained line is the nearest one after the anchor expires.
                if anchor in signature:
                    top = signature.index(anchor)
                else:
                    top = 0
            cursor.select(QTextCursor.Document)
            cursor.removeSelectedText()
            for line in screen.history.top:
                cells = [line[x] for x in range(screen.columns)]

                # Keep blank rows without storing their right padding.
                while cells and cells[-1] == screen.default_char:
                    cells.pop()
                for attributes, run in groupby(cells, style):
                    cursor.insertText("".join(cell.data for cell in run), formatting(attributes))
                cursor.insertBlock()
            self.history_rows = signature
        else:
            cursor.setPosition(self.document().findBlockByNumber(len(signature)).position())
            cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
            cursor.removeSelectedText()
        for index, row in enumerate(rows):

            # Add a separator only between terminal rows.
            if index:
                cursor.insertBlock()
            for attributes, cells in groupby(row, style):
                cursor.insertText("".join(cell.data for cell in cells), formatting(attributes))
        cursor.endEditBlock()

        # Translate cell coordinates to Qt's UTF-16 offsets without adding spaces to copied text.
        if position:
            y, x = position
            block = self.document().findBlockByNumber(len(signature) + y)
            prefix = "".join(cell.data for cell in rows[y][:x])
            cursor.setPosition(block.position() + len(prefix.encode("utf-16-le")) // 2)
            self.caret = (cursor, max(0, x - len(rows[y])))
        self.setTextCursor(cursor)

        # Preserve the reading position until the user scrolls down or starts typing.
        if reviewing:
            vertical.setValue(top)
            self.horizontalScrollBar().setValue(left)
        else:
            self.ensureCursorVisible()
            vertical.setValue(vertical.maximum())
        self.document().clearUndoRedoStacks()
        self.viewport().update()

    def paintEvent(self, event):
        """Draw the terminal block cursor at the input position."""
        super().paintEvent(event)

        # Leave the document untouched so the block never enters a selection or the audit log.
        if self.caret:
            cursor, spaces = self.caret
            rect = self.cursorRect(cursor)
            rect.setWidth(self.fontMetrics().horizontalAdvance("M"))
            rect.translate(rect.width() * spaces, 0)
            painter = QPainter(self.viewport())
            painter.fillRect(rect, QColor(165, 243, 217, 165))
            painter.end()
