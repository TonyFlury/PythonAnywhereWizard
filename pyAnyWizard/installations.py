"""Read installation files and retrieve account information outside the UI thread."""

import configparser
import sqlite3
import time
import re
import uuid
from dataclasses import dataclass, field

import requests
from PySide6.QtCore import QObject, QRunnable, Signal
from PySide6.QtWidgets import QComboBox, QLineEdit

from queue import Empty
from browser_stream import OutputGap
from dialogs import Form
from remote import PyAnyWhere

HOSTS = ("www.pythonanywhere.com", "eu.pythonanywhere.com")


@dataclass
class Site:
    """Keep an installation's configuration and last server response in memory."""

    name: str
    account: PyAnyWhere
    repository: str
    apps: list
    consoles: list = field(default_factory=list)
    cpu: dict = field(default_factory=dict)
    tasks: list = field(default_factory=list)
    status: str = "Offline"
    directories: dict = field(default_factory=dict)
    environments: dict = field(default_factory=dict)


def load_site(path):
    """Read one INI file. Reject unknown hosts before sending any token."""
    cfg = configparser.ConfigParser(interpolation=None)
    with path.open(encoding="utf-8") as stream:
        cfg.read_file(stream)
    account = PyAnyWhere(**cfg["PythonAnywhere"])
    name = cfg.get("PythonAnywhere", "name", fallback=account.username).strip()

    # Restrict authentication to known API hosts and valid account paths.
    if not name or not re.fullmatch(r"[\w.-]+", account.username) or account.host not in HOSTS:
        raise ValueError("Check the installation name, username and host.")
    apps = list(account._apps)

    # Ignore empty items left by a trailing comma.
    while "" in apps:
        apps.remove("")
    return Site(name, account, cfg["GitHub"].get("repository", ""), list(dict.fromkeys(apps)))


class InstallationDialog(Form):
    """Create a personal installation file without replacing another installation."""

    def __init__(self, parent):
        """Collect the server account, optional app names and repository."""
        super().__init__("New installation", "Use a PythonAnywhere account. The Wizard saves "
                         "the token in your private configuration folder.", "Add installation", parent)
        self.name = self.field("Installation", QLineEdit(), "Give this installation a unique name.")
        self.host = self.field("Server", QComboBox(), "Select the region of your account.")
        self.host.addItems(HOSTS)
        self.user = self.field("Username", QLineEdit(), "Enter the PythonAnywhere username.")
        self.token = self.field("API token", QLineEdit(), "Enter the API token without a prefix.")
        self.token.setEchoMode(QLineEdit.Password)
        self.repo = self.field("GitHub repository", QLineEdit(), "Optional. Use owner/repository.")
        self.apps = self.field("Web apps", QLineEdit(), "Optional. Separate app names with commas.")

    def apply(self):
        """Validate settings and create a private INI file in the selected directory."""
        name = self.name.text().strip()
        user = self.user.text().strip()
        token = self.token.text().strip()

        # Require a distinct target before saving any credentials.
        if not name or name in self.parent().sites or not re.fullmatch(r"[\w.-]+", user) or not token:
            raise ValueError("Enter a unique installation name, a username and an API token.")
        cfg = configparser.ConfigParser(interpolation=None)
        cfg["PythonAnywhere"] = dict(name=name, username=user, token=token,
                                     host=self.host.currentText(), apps=self.apps.text())
        cfg["GitHub"] = dict(repository=self.repo.text().strip())
        path = self.parent().folder / (uuid.uuid4().hex + ".cfg")
        path.touch(mode=0o600, exist_ok=False)
        with path.open("w", encoding="utf-8") as stream:
            cfg.write(stream)
        self.site = load_site(path)


class Response(QObject):
    """Send read-only API results back to the desktop thread."""

    ready = Signal(str, dict)


class AccountReader(QRunnable):
    """Read one installation's inventories without starting a console."""

    def __init__(self, site):
        """Store the site and the signal used to deliver the result."""
        super().__init__()
        self.site = site
        self.response = Response()

    def run(self):
        """Report available resources and a safe status without response secrets."""
        account = self.site.account
        result = {}
        for key in ("webapps", "consoles", "cpu", "schedule"):
            try:
                data = account.read_resource(key)

                # Only the CPU endpoint returns a single record.
                if key == "cpu" and isinstance(data, dict):
                    result[key] = data

                # Require records before passing data to the view.
                elif isinstance(data, list) and all(isinstance(item, dict) for item in data):
                    result[key] = data

            # A missing endpoint must not erase the other account data.
            except (requests.RequestException, ValueError):
                continue
        self.response.ready.emit(self.site.name, result)


class Snapshot(AccountReader):
    """Read a single console snapshot in a worker thread."""

    def __init__(self, site, identifier, dock):
        """Associate the requested remote ID with its local dock ID."""
        super().__init__(site)
        self.identifier = int(identifier)
        self.dock = dock
        self.reconnect = False
        self.allow_recovery = False

    def missing_session(self, failure):
        """Read an explicit idle reason from the server. A bare HTTP error has no cause."""
        try:
            body = failure.response.json()
            reason = str(body.get("reason") or body.get("detail") or "").lower()

        # An empty error page does not establish why the process stopped.
        except (ValueError, AttributeError):
            reason = ""
        expired = reason.strip(" .") in {"idle_timeout", "idle timeout", "expired due to inactivity",
                                          "console expired due to inactivity", "idle_expired"}
        terminated = reason.strip(" .") in {"user_terminated", "terminated by user", "deleted by user"}
        return {"missing": True, "browser": True, "expired": expired, "terminated": terminated,
                "notice": "Console not found. Check the account before requesting a replacement."}

    def diagnose(self, error):
        """Check the console list and details after a failed read. Return a safe status."""
        status = getattr(getattr(error, "response", None), "status_code", None)

        # More requests cannot correct an access or rate limit error.
        if status in (401, 403):
            return {"notice": f"Access denied (HTTP {status}). Check the installation and API token."}

        # Wait for the next request period before the user tries again.
        if status == 429:
            return {"notice": "Request limit reached. Wait one minute and try again."}

        # A network failure gives no information about the remote process.
        if isinstance(error, (requests.Timeout, requests.ConnectionError)):
            return {"notice": "Cannot connect. Check the connection and select Read latest output."}
        notice = "Cannot verify the console. Select Read latest output to try again."

        # Show the response code without displaying server data or credentials.
        if status:
            notice = f"HTTP {status}. " + notice

        # Avoid extra calls during a server outage.
        if status and status >= 500:
            return {"notice": notice}
        account = self.site.account
        ids = None
        try:
            consoles = account.read_resource("consoles")

            # A missing or invalid list cannot establish that the console is absent.
            if not isinstance(consoles, list):
                return {"notice": notice}
            ids = {int(row["id"]) for row in consoles}
            details = account.read_resource(f"consoles/{self.identifier}")

            # A known console can need a browser connection to start its process.
            if int(details["id"]) == self.identifier:
                return {"browser": True, "notice": "Output unavailable. Open the console in your "
                        "browser, then select Read latest output."}

        # Require both a valid list and a missing detail record before marking history.
        except requests.HTTPError as failure:

            # A failed list request leaves the console status unknown.
            if failure.response is not None and failure.response.status_code in (404, 410) and (
                    ids is not None and self.identifier not in ids):
                return self.missing_session(failure)

        # Keep the original read error when the status check also fails.
        except (requests.RequestException, ValueError, KeyError, TypeError):
            pass
        return {"notice": notice}

    def run(self):
        """Return the latest output or instructions for a failed read to the original pane."""
        try:
            details = {}

            # Verify the target separately before the user resumes an idle session.
            if self.reconnect:
                records = self.site.account.read_resource("consoles")

                # An empty object is not a valid list of consoles.
                if not isinstance(records, list):
                    self.finish({"notice": "Cannot verify the console list."})
                    return
                ids = {int(row["id"]) for row in records}
                try:
                    details = self.site.account.read_resource(f"consoles/{self.identifier}")

                # Only two independent absence checks can establish a missing ID.
                except requests.HTTPError as error:

                    # A failed detail request for a listed console leaves its status unknown.
                    if (self.identifier not in ids and error.response is not None
                            and error.response.status_code in (404, 410)):
                        self.finish(self.missing_session(error))
                        return
                    raise

                # Do not trust output after inconsistent inventory responses.
                if self.identifier not in ids or int(details["id"]) != self.identifier:
                    self.finish({"notice": "Console status uncertain. Check the account."})
                    return
            payload = self.site.account.read_resource(f"consoles/{self.identifier}/get_latest_output")
            output = payload["output"]

            # An error response without terminal text cannot enable input.
            if not isinstance(output, str):
                raise ValueError("Invalid console output.")
            result = {"text": output, "details": details}

        # Keep the previous screen until the server supplies terminal text.
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            result = self.diagnose(error)
        self.finish(result)

    def finish(self, result):
        """Include the original ID so that the desktop can discard late responses."""
        result.update(remote=str(self.identifier), allow_recovery=self.allow_recovery)
        self.response.ready.emit(self.dock, result)


class ConsoleInput(Snapshot):
    """Record and send one interactive command without blocking the desktop."""

    def __init__(self, pane, audit, command):
        """Copy the target and latest response so the worker needs no widgets."""
        super().__init__(pane.site, pane.spec["item"], pane.spec["id"])
        self.spec = pane.spec.copy()
        self.audit = audit
        self.command = command
        self.stream = pane.web.stream

    def run(self):
        """Commit the user command, send it once and save the browser response."""
        try:
            reader = self.stream.start()

        # Keep the command local if a disconnect occurred before submission.
        except OutputGap as error:
            self.finish(dict(command_result=True, notice=str(error)))
            return
        try:
            self.send(reader)
        finally:
            self.stream.release(reader)

    def send(self, reader):
        """Store input before sending it. Keep partial output if the prompt does not return."""
        try:
            entry = self.audit.record_input(self.spec, self.command)

        # A command without an audit record must never reach the server.
        except (sqlite3.Error, OSError):
            self.finish(dict(command_result=True, notice="Cannot save the audit record. Nothing sent."))
            return
        result = dict(command_result=True, notice="Delivery unknown. Check the console before sending again.")
        status = "unknown"
        parts = []
        try:
            self.site.account.send_line(self.identifier, self.command)
            deadline = time.monotonic() + 120
            tail = ""

            # A quiet interval after a prompt ends an interactive response.
            while time.monotonic() < deadline:
                try:
                    chunk = reader.get(timeout=max(0, deadline - time.monotonic()))

                # A slow command can pause for several seconds before it prints more text.
                except Empty:
                    status = "sent · incomplete"
                    break

                # Never merge output after a page reload or a disconnected browser.
                if chunk is None:
                    break
                parts.append(chunk)
                tail = (tail + chunk)[-512:]
                plain = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", tail)

                # A prompt can be split across browser messages.
                if re.search(r"(?:[$#]|>>>|=>|\.\.\.)\s*\Z", plain) and "\n" in plain:
                    status = "sent"
                    break
            output = "".join(parts)
            result.update(text=output[-500:], stream=output, notice="Sent · Browser output")

            # Do not describe an interrupted stream as a complete recording.
            if status != "sent":
                result["notice"] = "Incomplete response. Check the console before continuing."

        # A timeout after submission must not repeat the command.
        except requests.RequestException as error:
            result["check_closure"] = getattr(error.response, "status_code", None) in (404, 410)
        try:
            self.audit.record_response(entry, status, "".join(parts) or result["notice"])

        # Storage failure leaves the original command record in an unknown state.
        except (sqlite3.Error, OSError):
            result["notice"] += " Cannot save the response."
        self.finish(result)


class TerminateConsole(AccountReader):
    """Stop a single remote process and check the account without repeating the request."""

    def __init__(self, site, spec, key):
        """Keep the confirmed remote ID independent of the current window selection."""
        super().__init__(site)
        self.spec = spec.copy()
        self.key = key

    def run(self):
        """Refresh the list after deletion. Check the ID separately on an uncertain result."""
        account = self.site.account
        identifier = self.spec["item"]
        result = dict(spec=self.spec, closed=False, active=False)
        try:
            account.terminate_console(identifier)
            result["closed"] = True

        # A lost reply does not prove that the server received the request.
        except requests.RequestException as error:
            result["error"] = "Cannot confirm termination."
            code = getattr(getattr(error, "response", None), "status_code", None)

            # A status code gives a diagnostic without disclosing the response body.
            if code:
                result["error"] = f"Termination failed (HTTP {code})."
        try:
            records = account.read_resource("consoles")

            # Only replace the inventory with a complete list of identified consoles.
            if isinstance(records, list) and all(isinstance(row, dict) and "id" in row for row in records):
                result["inventory"] = records

        # A list failure cannot reverse a confirmed termination.
        except (requests.RequestException, ValueError):
            pass

        # Never send a second DELETE after an ambiguous response.
        if not result["closed"]:
            ids = {str(row["id"]) for row in result.get("inventory", [])}
            try:
                details = account.read_resource(f"consoles/{int(identifier)}")
                result["active"] = identifier in ids and str(details["id"]) == identifier

            # An absent ID requires agreement between the list and the detail endpoint.
            except requests.HTTPError as error:
                result["closed"] = ("inventory" in result and identifier not in ids and
                                    error.response is not None and error.response.status_code in (404, 410))

            # Leave input locked until a later status check succeeds.
            except (requests.RequestException, ValueError, KeyError, TypeError):
                pass
        self.response.ready.emit(self.key, result)
