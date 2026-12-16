"""Create one replacement session and check its environment before use."""

from datetime import datetime, timezone
import json
import re
from pathlib import PurePosixPath
import shlex
import sqlite3
import time
import uuid

import requests
from PySide6.QtCore import QRunnable

from installations import Response
from terminal import bash_setup_lines


def now():
    """Return the UTC time for a session boundary."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def session_spec(folder, spec, console):
    """Save the remote start options and the selected profile. Exclude local paths."""
    path = folder / "profiles.json"
    profiles = {}

    # An installation without profiles uses the remote console defaults.
    if path.exists():
        profiles = json.loads(path.read_text(encoding="utf-8")).get(
            spec["site"], {}).get(spec["app"], {})
    name = profiles.get("_default", "main")
    profile = profiles.get(name, {})
    return dict(wizard=uuid.uuid4().hex, profile=name, name=console.get("name") or "",
                executable=console.get("executable") or "", arguments=console.get("arguments") or "",
                working_directory=profile.get("Remote directory") or console.get("working_directory") or "",
                environment=profile.get("Virtual environment") or console.get("virtualenv_path") or "",
                django=profile.get("Django settings", ""),
                started=console.get("created") or now(), history=[])


def create_options(session):
    """Return the API fields for the original command and its remote directory."""
    fields = {key: session[key] for key in ("executable", "arguments", "working_directory")}
    executable = PurePosixPath(fields["executable"]).name
    environment = session["environment"]

    # An incomplete profile cannot identify the process to start.
    if not executable or not all(isinstance(value, str) for value in fields.values()):
        raise ValueError("Unknown console settings.")

    # Start the interpreter with the selected environment before Python loads modules.
    if executable.startswith("python") and environment:
        fields["executable"] = str(PurePosixPath(environment, "bin", executable))

    # Supply Django settings before the interpreter imports the application.
    if executable.startswith("python") and session["django"]:
        fields["arguments"] = shlex.join(["DJANGO_SETTINGS_MODULE=" + session["django"],
                                          fields["executable"]]) + " " + fields["arguments"]
        fields["executable"] = "/usr/bin/env"
    return fields


def probe(session, marker):
    """Return a setup command for a new process. Split the marker to exclude echoed input."""
    shell = PurePosixPath(session["executable"]).name
    directory = session["working_directory"]
    environment = session["environment"]
    django = session["django"]
    token = marker[4:]

    # A control character can submit a second instruction to an interactive prompt.
    if directory and (not directory.startswith("/") or not directory.isprintable()):
        raise ValueError("Use an absolute remote directory without control characters.")

    # A relative activation path could load a script from the wrong project.
    if shell == "bash" and environment and (not environment.startswith("/") or not environment.isprintable()):
        raise ValueError("Use an absolute virtual environment path without control characters.")
    existing = session.get("opening_app", False)

    # Check the existing environment before changing the directory or activating a profile.
    if shell == "bash":
        def checked(command, setting):
            """Report the failed setting and stop the remaining checks on failure."""
            return f"{{ {command} || {{ printf 'PAW-FAIL:%s:{setting}\\n' {token}; false; }}; }}"

        steps = []

        # Do not replace an environment that the user already selected in this shell.
        if environment and existing:
            steps.append(checked(f"[[ -z ${{VIRTUAL_ENV:-}} || ${{VIRTUAL_ENV:-}} -ef "
                                 f"{shlex.quote(environment)} ]]", "conflict"))

        # An unset Django module can be set after activation. Keep a different module intact.
        if django and existing:
            steps.append(checked(f"[[ -z ${{DJANGO_SETTINGS_MODULE:-}} || ${{DJANGO_SETTINGS_MODULE:-}} == "
                                 f"{shlex.quote(django)} ]]", "django"))

        # A shell startup file can override the directory in the creation request.
        if directory:
            path = shlex.quote(directory)
            steps.append(checked(f"builtin cd -- {path} && [[ $PWD -ef {path} ]]", "directory"))

        # Reuse the selected environment when it is active. Otherwise activate it in this shell.
        if environment:
            target = shlex.quote(environment)
            activate = shlex.quote(str(PurePosixPath(environment, "bin", "activate")))
            steps.append(checked(f"[[ ${{VIRTUAL_ENV:-}} -ef {target} ]] || source {activate}", "environment"))
            steps.append(checked(f"[[ ${{VIRTUAL_ENV:-}} -ef {target} ]]", "environment"))

        # Export the settings before the user starts Django.
        if django:
            steps.append(checked("export DJANGO_SETTINGS_MODULE=" + shlex.quote(django), "django"))
        return " && ".join(steps + [f"printf 'PAW:%s\\n' {token}"])

    # Check the running interpreter instead of modifying an existing Python environment.
    if shell.startswith("python"):
        checks = ["True"]

        # The interpreter prefix identifies the active virtual environment.
        if environment:
            checks.append(f"__import__('os').path.samefile(__import__('sys').prefix, {environment!r})")

        # Check the settings that the interpreter inherited at startup.
        if django:
            checks.append(f"__import__('os').getenv('DJANGO_SETTINGS_MODULE') == {django!r}")

        # Change the Python process directory only after the environment checks pass.
        if directory:
            checks.extend([f"__import__('os').chdir({directory!r}) is None",
                           f"__import__('os').path.samefile('.', {directory!r})"])

        # Print the marker only when every environment check succeeds.
        return f"print('PAW:' + '{token}' if {' and '.join(checks)} else 'Setup failed')"

    # A PostgreSQL client can verify its local directory with a shell command.
    if shell in ("psql", "postgres", "postgresql"):
        check = ""

        # Database clients do not use the Python virtual environment.
        if directory:
            check = f"test . -ef {shlex.quote(directory)} && "
        return f"\\! {check}printf 'PAW:%s\\n' {token}"
    raise ValueError("Cannot verify this console type.")


class RecoveryTask(QRunnable):
    """Run one creation or environment check outside the desktop thread."""

    def __init__(self, spec, account, audit, action, key):
        """Copy the remote target, audit store and operation before the worker starts."""
        super().__init__()
        self.spec = spec.copy()
        self.session = self.spec["session"].copy()
        self.account = account
        self.audit = audit
        self.action = action
        self.response = Response()
        self.key = key
        self.pending = self.session.get("setup_check")

    def run(self):
        """Report the result to all views of the original session. Never repeat a POST."""
        result = {"action": self.action, "spec": self.spec}
        try:

            # Validate the start options before the server allocates a console.
            if self.action in ("new", "create"):
                probe(self.session, "PAW:test")
                fields = create_options(self.session)
                operation = {"new": "creation", "create": "replacement"}[self.action]
                self.audit.session_event(self.spec, operation + " requested")
                record = self.account.create_console(fields)
                identifier = int(record["id"])

                # A replacement must have a new valid identity before the desktop changes panes.
                if identifier <= 0 or str(identifier) == self.spec["item"]:
                    raise ValueError("Invalid replacement ID.")
                result["new"] = str(identifier)
                result["record"] = record
                self.audit.session_event(self.spec, operation + " created", result["new"])

                # Keep the confirmed ID even if the inventory request fails.
                if self.action == "new":
                    try:
                        records = self.account.read_resource("consoles")

                        # Only complete records can populate the account menu.
                        if isinstance(records, list) and all(isinstance(row, dict) and "id" in row
                                                             for row in records):
                            result["inventory"] = records

                    # The desktop can add the new record to the previous list.
                    except (requests.RequestException, ValueError):
                        pass

            # The browser must start the process before the verification command.
            else:
                result.update(self.verify())

        # Keep a known new ID even if the final audit write fails.
        except (requests.RequestException, ValueError, KeyError, TypeError, OSError, sqlite3.Error) as error:
            result["failed"] = True
            status = getattr(getattr(error, "response", None), "status_code", None)

            # A status code helps the user check account limits without exposing a token.
            if status:
                result["status"] = status

            # A process can take time to start. Retry reads without repeating a submitted command.
            if self.action == "verify" and (status in (404, 502, 503, 504) or
                                            isinstance(error, (requests.Timeout, requests.ConnectionError))):
                result["retry"] = True

            # A storage error needs a different remedy from a connection error.
            if isinstance(error, sqlite3.Error):
                result["notice"] = "Cannot save the setup check. Check audit storage."

        # Preserve the expected response even when a read fails after delivery.
        if self.pending:
            result["setup_check"] = self.pending
        self.response.ready.emit(self.key, result)

    def verify(self):
        """Check the target and its directory. Return the new output or a setup diagnostic."""
        identifier = self.spec["item"]
        endpoint = f"consoles/{identifier}"
        details = self.account.read_resource(endpoint)
        text = self.account.read_resource(endpoint + "/get_latest_output")["output"]

        # Do not send setup to an unstarted process or to a different console.
        if str(details["id"]) != identifier or not text or details.get("running") is False:
            return {"waiting": True}

        # A slow response can arrive after the previous check or a connection failure.
        if self.pending:
            return self.check_output(text)

        # The console list can omit the executable. Use details for the same ID only.
        if not self.session["executable"] and details.get("executable"):
            self.session["executable"] = details["executable"]
        shell = PurePosixPath(self.session["executable"]).name
        plain = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]", "", text)
        plain = re.sub(r"\x1b\][^\x07]*\x07", "", plain)

        # Protect running programs, password prompts and incomplete multiline commands.
        if self.session.get("opening_app"):
            prompt = plain.rstrip().split("\n")[-1]
            ready = (shell == "bash" and prompt.endswith(("$", "#"))) or (
                shell.startswith("python") and prompt == ">>>")

            # A database client needs its own prompt check below.
            if not ready and shell not in ("psql", "postgres", "postgresql"):
                return {"failed": True, "preview": text, "notice": "Cannot verify an idle prompt. Return to the prompt and "
                        "select Read latest output, or open a new console for this app."}

        # Wait for the database prompt. A password request must receive no setup input.
        if shell in ("psql", "postgres", "postgresql"):

            # The default psql prompt ends with an equals sign and the user privilege symbol.
            if not re.search(r"=[>#]\s*$", plain):
                return {"waiting": True}
        directory = self.session["working_directory"]

        # Reject invalid paths before sending input to a console.
        if directory and (not directory.startswith("/") or not directory.isprintable()):
            return {"failed": True, "notice": "Set an absolute remote directory in App settings."}
        marker = "PAW:" + uuid.uuid4().hex
        try:
            command = probe(self.session, marker)

        # Report an invalid profile before the shell receives a command.
        except ValueError as error:
            return {"failed": True, "notice": str(error)}

        # The psql client keeps its own directory. A child shell cannot change it.
        if shell in ("psql", "postgres", "postgresql") and self.session["working_directory"]:
            path = self.session["working_directory"].replace("\\", "\\\\").replace("'", "''")
            command = f"\\cd '{path}'\n" + command
        entry = self.audit.record_input(self.spec, command, verification=True)
        self.pending = dict(marker=marker, entry=entry)
        self.account.send_line(identifier, command)
        for delay in (0.5, 1.6, 2):
            time.sleep(delay)
            text = self.account.read_resource(endpoint + "/get_latest_output")["output"]
            result = self.check_output(text)

            # Stop reading as soon as the original check completes.
            if not self.pending:
                return result
        return result

    def check_output(self, text):
        """Keep the full API snapshot for the audit. Display only output after the setup result."""
        marker = self.pending["marker"]
        failures = {
            "conflict": "A different virtual environment is active. Open a new console for this app.",
            "directory": "Check the remote directory in App settings. Correct it and open a new console.",
            "environment": "Check the virtual environment in App settings. Correct it and open a new console.",
            "django": "Check the Django settings in App settings. Correct them and open a new console.",
        }
        results = {marker: ""}
        for code, notice in failures.items():
            results[f"PAW-FAIL:{marker[4:]}:{code}"] = notice

        # Terminal colours can split the marker. Preserve the original codes in the prompt.
        controls = r"(?:\x1b\[[0-9;?]*[ -/]*[@-~])*"
        for expected, notice in results.items():
            pattern = controls.join(map(re.escape, expected))
            # A repeated result must not expose an earlier copy of the setup command.
            match = None
            for occurrence in re.finditer(pattern + r"(?:\r\n|\n|\r)?", text):
                match = occurrence

            # The shell echo contains the marker in separate parts. Wait for the actual result.
            if not match:
                continue
            prompt = text[match.end():]
            entry = self.pending["entry"]

            # Report the failed setting without showing the setup code or its private marker.
            if notice:
                self.audit.record_response(entry, "setup failed", text)
                self.pending = None
                return {"preview": text, "stream": prompt, "failed": True, "notice": notice}
            self.audit.record_response(entry, "verified", text)
            self.pending = None
            return {"text": text, "stream": bash_setup_lines(self.session) + prompt}

        # A partial echo can fill the entire snapshot. Keep the previous screen until setup ends.
        return {"preview": text, "stream": "",
                "notice": "Waiting for setup output. Select Read latest output to check again."}
