"""Test HTTP byte ranges on a file that grows in a PythonAnywhere account."""

import argparse
import configparser
import re
import secrets
import shlex
import time
from pathlib import Path

import requests

from remote import PyAnyWhere


def record(number):
    """Return the 64 bytes for one numbered line in the test file."""
    return f"{number:063d}\n".encode("ascii")


def writer_command(name):
    """Return a Bash command that creates two temporary files for two minutes."""
    source = f"""import os, time
from contextlib import ExitStack
from pathlib import Path
path = Path.home() / {name!r}
control = path.with_name('closed-' + path.name)
with ExitStack() as cleanup:
    with control.open('xb') as sample:
        cleanup.callback(control.unlink)
        sample.write(b''.join(('%063d\\n' % n).encode('ascii') for n in range(16)))
    print('Closed control:', control.stat().st_size, 'bytes')
    with path.open('xb') as stream:
        cleanup.callback(path.unlink)
        for n in range(120):
            stream.write(('%063d\\n' % n).encode('ascii'))
            stream.flush()
            os.fsync(stream.fileno())

            # Confirm the first write before the user starts the downloads.
            if n == 0:
                print('Writer ready. Press Enter in the local probe.')

            # Show growth on the server independently of the API.
            if n % 5 == 0:
                print('Open file:', path.stat().st_size, 'bytes', flush=True)
            time.sleep(1)
"""
    return "python3 -c " + shlex.quote(f"exec({source!r})")


class RangeProbe(PyAnyWhere):
    """Read a temporary test file through the PythonAnywhere Files API."""

    def read_file(self, name, offset=None):
        """Return the HTTP response for the file or its suffix at byte offset.

        A request failure raises requests.RequestException.
        """
        url = self._url(f"files/path/home/{self.username}/{name}").removesuffix("/")
        headers = {"Authorization": f"Token {self.token}", "Accept-Encoding": "identity",
                   "Cache-Control": "no-cache"}

        # Omit Range for the initial and final size measurements.
        if offset is not None:
            headers["Range"] = f"bytes={offset}-"

        response = requests.get(url, headers=headers, timeout=15, allow_redirects=False)
        print(f"{headers.get('Range', 'Full file')}: HTTP {response.status_code}, "
              f"{len(response.content)} bytes, "
              f"Content-Type {response.headers.get('Content-Type', 'unknown')!r}, "
              f"Content-Range {response.headers.get('Content-Range', 'absent')!r}")
        return response

    def check_control(self, name):
        """Test a closed copy of the records and print the range result.

        A network failure raises requests.RequestException.
        """
        print("Closed control file (1024 bytes)")
        control = "closed-" + name
        expected = b"".join(record(i) for i in range(16))
        full = self.read_file(control)

        # Only a verified download can serve as the reference for the range.
        if full.status_code != 200 or full.content != expected:
            print("Closed file failed verification. The open file alone cannot explain this.")
            return

        part = self.read_file(control, 512)
        header = part.headers.get("Content-Range")

        # Verify the exact suffix and its position before reporting support.
        if (part.status_code == 206 and header == "bytes 512-1023/1024"
                and part.content == expected[512:]):
            print("Closed file: range supported.")

        # A complete body shows that the server ignored the requested offset.
        elif part.status_code == 200 and not header and part.content == expected:
            print("Closed file: range ignored.")

        # Keep an unexpected response separate from the live test result.
        else:
            print("Closed file: range result inconclusive.")

    def snapshot(self, name, stage):
        """Verify the full file at the specified stage and return its byte count.

        Raise ValueError for an invalid response. Retry a short first write.
        """
        print(stage, 'snapshot')
        response = self.read_file(name)

        # Allow the first write to finish before the probe chooses an offset.
        if stage == "Initial" and response.status_code == 200 and len(response.content) < 64:
            time.sleep(2)
            response = self.read_file(name)

        data = response.content
        size = len(data)

        # A full file request must succeed before we can compare byte ranges.
        if response.status_code != 200:
            raise ValueError(f"{stage} download failed. Check the account and file path.")

        # An empty response cannot establish a nonzero range offset.
        if not data:
            raise ValueError(f"{stage} download is empty. Compare the server sizes above in the Bash console.")

        # Identify common API or login responses without printing their contents.
        if data.lstrip().startswith((b"{", b"[", b"<")):
            raise ValueError(f"{stage} response looks like JSON or HTML. Expected numbered lines.")

        expected = b"".join(record(i) for i in range(120))

        # Extra bytes indicate that the downloaded file differs from the test file.
        if size > len(expected):
            raise ValueError(f"{stage} download exceeds the {len(expected)}-byte test file.")

        # Report the first mismatch without exposing file data.
        for index, byte in enumerate(data):

            # A different byte makes the reference data unreliable.
            if byte != expected[index]:
                raise ValueError(f"{stage} file differs at byte {index} (zero-based). "
                                 f"Complete lines: {data.count(bytes([10]))}. "
                                 "Run the new writer command from this test.")

        # Do not use an incomplete record as the start of the requested range.
        if size % 64:
            raise ValueError(f"{stage} file ends with a partial record ({size % 64}/64 bytes).")

        return size

    def check(self, name):
        """Print the range result and return 0 for support or 1 for an ignored range.

        Raise ValueError for an inconclusive result. Network errors propagate.
        """
        self.check_control(name)
        print("Open file")
        offset = self.snapshot(name, "Initial")
        time.sleep(2.5)
        response = self.read_file(name, offset)
        status = response.status_code
        header = response.headers.get("Content-Range", "")
        time.sleep(2.5)
        final = self.snapshot(name, "Final")

        # A full response proves that the server ignored this range request.
        if status == 200 and not header:
            start = 0
            total = len(response.content)

        # A partial response must identify the exact byte interval and file size.
        elif status == 206:
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", header)

            # Without valid positions, the client cannot resume the download.
            if not match:
                raise ValueError("Missing or invalid Content-Range.")
            start, end, total = map(int, match.groups())

            # The open range must include all bytes from the requested offset.
            if start != offset or end != total - 1:
                raise ValueError("The server returned a different range.")

        # API errors and redirects give no evidence about range support.
        else:
            raise ValueError(f"Unexpected HTTP response ({status}).")

        print(f"File sizes in bytes: {offset}, {total}, {final}")

        # Growth on both sides of the request confirms that the writer was active.
        if not offset < total < final or total % 64:
            raise ValueError("Cannot confirm continuous writes. Restart the probe.")

        expected = b"".join(record(i) for i in range(start // 64, total // 64))

        # Check the payload because HTTP headers alone cannot prove byte accuracy.
        if response.content != expected:
            raise ValueError("The response does not contain the expected bytes.")

        # Distinguish a valid full download from a successful incremental read.
        if status == 200:
            print("Range ignored. The server returned the complete file.")
            return 1

        print("Range supported. The server returned exactly the new bytes.")
        return 0


def main():
    """Read the Wizard configuration and guide the user through the test.

    Return 2 if the test cannot establish a result. Otherwise return the probe status.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-c", "--config", type=Path, default=Path("pyAnyWizard.cfg"))
    args = parser.parse_args()
    config = configparser.ConfigParser()
    try:
        with args.config.open() as stream:
            config.read_file(stream)
        client = RangeProbe(**config["PythonAnywhere"])

        # Send the token only to a PythonAnywhere API host.
        if client.host not in {"www.pythonanywhere.com", "eu.pythonanywhere.com"}:
            raise ValueError("Check the PythonAnywhere host setting.")

        name = f"wizard-range-{secrets.token_hex(8)}.log"
        print(f"Run this command in a PythonAnywhere Bash console for {client.username}:")
        print(writer_command(name))
        input("Wait for Writer ready, then press Enter here. ")
        return client.check(name)

    # Do not print configuration errors that can contain credentials.
    except (configparser.Error, KeyError, AttributeError, UnicodeError):
        print("Inconclusive. Check the PythonAnywhere settings in the configuration file.")

    # A failed request does not establish whether the server supports ranges.
    except requests.RequestException as error:
        print(f"Inconclusive. Request failed ({type(error).__name__}).")

    # Report local file errors and failed checks separately from range results.
    except (OSError, ValueError, EOFError) as error:
        print(f"Inconclusive. {error}")
    return 2


# Do not start an interactive test when another module imports this file.
if __name__ == "__main__":
    raise SystemExit(main())
