# Browser console experiments

These tests run separately from the Wizard. They do not open the Wizard
configuration, audit database or saved browser profile.

## Results

Tests ran on Linux with Python 3.12, PySide6 6.12.1 and PySide6-WebEngine
6.12.1.140. The local test used xterm.js 5.5.0. The public service can use
a different terminal.

### Local terminal

The local WebSocket server sent 40,000 numbered lines and a colour marker.
Each test sent 2,680,020 bytes in 82 text messages. The SHA-256 digest was
`644db945a492e119bbc075b31d1275ac5c721685d9a7692e26e4a68cb8b5fee6`.
The browser message data, terminal input stream for display and copy read
back into Qt all had the same digest in both tests.

| Measurement before the dock reopened | Visible | Hidden |
| --- | ---: | ---: |
| Bytes received by the terminal | 2,680,020 | 2,680,020 |
| Numbered lines seen by the page observer in one run | 141 | 0 |
| Lines in the terminal buffer, including the last marker | 1,024 | 1,024 |
| Last marker visible in the page | Yes | No |

The hidden page displayed the last marker when the dock reopened. The
connection stayed open. The local server stopped listening after the
first connection, so a second connection could not replace the first.

The visible test used Qt keyboard events. The hidden test used the
terminal input function. Both gave the server the sequence
`tesx`, Delete, `t`, Enter. This test shows why an input log alone
cannot identify the command that the shell executes. The fixture does
not execute commands.

### Public PythonAnywhere console

The public test uses the [Python.org shell](https://www.python.org/shell/)
in a Qt dock. The test runs Python print statements. The WebSocket
observer counts only the test markers on the public console origin.
It does not save message bodies. Each burst has 120 distinct markers.
A third command prints one marker while the dock is hidden.

| Observation in one run | Visible burst | Hidden burst |
| --- | ---: | ---: |
| Page text at the end of each burst | 14 | 1 |
| Unique rows seen by the page observer by that time | 24 | 1 |
| Unique rows seen in incoming browser messages | 120 | 120 |

The incoming messages included the third command's result before the
dock reopened. The page showed that result after the dock reopened.
Page counts depend on window size and timing. Marker counts cannot
confirm byte order, duplicate counts, escape codes or complete output.
A marker split between two messages can escape detection.

## Run the tests

Use a separate environment. Run these commands from the repository root.

```sh
python3 -m venv /tmp/wizard-browser-env
. /tmp/wizard-browser-env/bin/activate
python -m pip install PySide6-WebEngine==6.12.1.140
npm install --prefix /tmp/wizard-terminal --ignore-scripts @xterm/xterm@5.5.0
python experiments/browser_console/probe.py /tmp/wizard-terminal/node_modules/@xterm/xterm
```

For the public test, run the following command. It requires a network
connection. A timeout or a failed check can indicate a change to the
public page or a slow connection.

```sh
QT_QPA_PLATFORM=offscreen python experiments/browser_console/public_probe.py
```

For the separate account test, run `python experiments/browser_console/live.py`.
Sign in and open a disposable Bash console. Click the idle Bash prompt.
Select **Run Bash test**. Wait for the dock to reopen. The test prints
two sets of 120 lines with a six-second interval. It reports page counts
only. It does not install the public WebSocket observer. The test command
can stay in the shell history. Close the window to discard the temporary
browser session. Close the remote console separately on PythonAnywhere.

## Test limits

The Wizard now reads browser messages. A browser dock can display
a real console. A page scraper can miss most of a response. The public
test depends on the current frame layout and message format. It does
not establish a supported interface for authenticated consoles.

For each authenticated console, check the submitted command after edits
and history expansion, secret input, exit status, missing frames,
reconnection and independent account profiles. Test each interpreter
with a known output digest. Stop a run if the result is incomplete.
