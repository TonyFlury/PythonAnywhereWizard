"""Connect one confirmed Wizard run to the selected remote service."""

import os
import re
import shlex
import time
import uuid
from contextlib import closing
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from urllib.parse import quote

import requests

from browser_stream import OutputGap, collect
from recovery import create_options, probe
from script_engine import Release, StopRun, WizardError


def interpreter(row):
    """Return the script type for a server console or an empty string."""
    name = PurePosixPath(row.get("executable") or "").name.lower()
    arguments = row.get("arguments") or ""

    # A Django console starts the Python management shell.
    if name.startswith("python") or (name == "env" and "python" in arguments):

        # Do not substitute a plain Python process for a Django shell.
        if "manage.py shell" in arguments:
            return "django"
        return "python"
    return {"bash": "bash", "psql": "postgresql", "postgres": "postgresql",
            "postgresql": "postgresql"}.get(name, "")


class ScriptService:
    """Use one account and app profile for the lifetime of a run."""

    def __init__(self, site, app, profile, online):
        """Copy target data without retaining references to desktop controls."""
        self.account = site.account
        self.repository = site.repository
        self.app = app
        self.profile = profile.copy()
        self.online = online
        self.bound = {}
        self.streams = {}
        self.last_read = 0
        self.on_output = None
        self.engine = None

    def connected(self):
        """Stop before any network access when the workspace is offline."""

        # Offline runs may use local logic and logging only.
        if not self.online:
            raise WizardError("Restart online for remote operations.")

    def github(self, endpoint):
        """Read public GitHub release metadata without sending account credentials."""
        response = requests.get("https://api.github.com/repos/" + endpoint, timeout=(5, 20),
                                allow_redirects=False)

        # A redirect or error must never choose a different repository.
        if response.status_code != 200:
            raise StopRun("Cannot read the selected GitHub repository.")
        return response.json()

    def release(self):
        """Ask for a release and resolve its tag to a full Git commit ID."""
        self.connected()
        repo = self.repository.removeprefix("https://github.com/").removesuffix(".git")

        # Bind the selection to a single public owner and repository.
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
            raise StopRun("Set the GitHub repository to owner/repository.")
        releases = self.github(repo + "/releases?per_page=100")
        choices = {}
        for row in releases:
            tag = row["tag_name"]
            choices[f"{row.get('name') or tag} · {tag}"] = tag

        # Never silently substitute a branch for a release.
        if not choices:
            raise StopRun("No published releases are available.")
        tag = self.engine.request("choice", prompt=repo, choices=choices)
        ref = self.github(repo + "/git/ref/tags/" + quote(tag, safe="/"))
        obj = ref["object"]

        # An annotated tag can point to another tag. Limit the number of requests.
        for _ in range(8):

            # Stop when the reference points directly to a commit.
            if obj["type"] != "tag":
                break
            obj = self.github(repo + "/git/tags/" + obj["sha"])["object"]
        commit = obj["sha"]

        # Use the same full commit identifier in the confirmation and the audit.
        if obj["type"] != "commit" or not re.fullmatch("[a-fA-F0-9]{40}", commit):
            raise StopRun("Cannot verify the selected commit.")
        return Release(repo, tag, commit)

    def upload(self, local, remote):
        """Send one local file to the confirmed account."""
        self.connected()
        self.api(self.account.upload_file, local, remote)

    def download(self, remote, local, overwrite=False):
        """Save a complete server file. Raise WizardError if the local copy cannot be saved."""
        self.connected()

        # Require an absolute file path so the request stays inside the Files API.
        if (not isinstance(remote, str) or not remote.startswith("/") or remote.endswith("/")
                or set(remote[1:].split("/")).intersection({"", ".", ".."})):
            raise WizardError("Enter an absolute server file path.")

        # A string such as "False" must never permit replacement.
        if not isinstance(overwrite, bool):
            raise WizardError("Set overwrite to True or False.")
        try:

            # Check before the request so a known conflict does not use network time.
            if local.is_symlink() or (local.exists() and not (overwrite and local.is_file())):
                raise WizardError("Choose a new file or use overwrite=True for an existing regular file.")
            with TemporaryDirectory(dir=local.parent) as folder:
                pending = Path(folder) / "download"
                with pending.open("xb") as output, closing(self.account.file_chunks(remote)) as chunks:
                    for block in chunks:
                        output.write(block)

                # Replace an existing file only after the download and the local write finish.
                if overwrite:
                    pending.replace(local)

                # A hard link fails safely if another process created the file during the transfer.
                else:
                    os.link(pending, local)

        # A failed read leaves the destination unchanged. The script can handle this error.
        except requests.RequestException as error:
            raise WizardError("Cannot download the server file. Check the path and connection.") from error

        # Local access errors include a missing folder and insufficient disk space.
        except (OSError, ValueError) as error:
            raise WizardError(f"Cannot save the download. {error}") from error

    def reload(self):
        """Reload only the selected app domain."""
        self.connected()
        self.api(self.account.reload_app, self.app)

    @staticmethod
    def api(operation, *args):
        """Report known rejections separately from an unknown delivery status."""
        try:
            return operation(*args)

        # A client error confirms that the API rejected this request.
        except requests.RequestException as error:
            status = getattr(error.response, "status_code", 0)

            # A lost connection after submission is not safe to repeat.
            if 400 <= status < 500:
                raise WizardError(f"API request rejected (HTTP {status}).") from error
            raise StopRun("Cannot confirm the API result. Check the server.") from error

        # An invalid path or unreadable input file prevents submission.
        except (OSError, ValueError) as error:
            raise WizardError(str(error)) from error

    def latest(self, identifier):
        """Read the current snapshot and space requests to respect the output limit."""
        time.sleep(max(0, self.last_read + 1.55 - time.monotonic()))
        self.last_read = time.monotonic()
        text = self.account.read_resource(f"consoles/{int(identifier)}/get_latest_output")["output"]
        return text or ""

    def bind(self, kind, identifier, frame):
        """Select one session and verify its prompt and profile before sending commands."""
        self.connected()

        # A repeated explicit reference must not reset the session between commands.
        if identifier in self.bound:

            # Prevent an ID from changing interpreter type.
            if self.bound[identifier] != kind:
                raise WizardError("Console type mismatch.")
            return identifier
        choices = {}
        for row in self.account.read_resource("consoles"):

            # Only sessions of the requested interpreter type can accept these commands.
            if interpreter(row) == kind:
                choices[f"{row.get('name') or kind} · #{row['id']}"] = str(row["id"])
        fresh = False

        # An explicit ID cannot fall back to another session.
        if identifier is not None:

            # The requested ID must belong to this account and interpreter.
            if identifier not in choices.values():
                raise WizardError(f"Cannot find {kind} console #{identifier}.")

        # A database connection requires the account-specific PostgreSQL settings.
        else:

            # Offer creation only for interpreters that require no database login.
            if kind != "postgresql":
                choices[f"Create a new {kind} console"] = "new"

            # Keep PostgreSQL passwords out of scripts and audit records.
            if not choices:
                raise WizardError("Open a PostgreSQL console and sign in first.")
            identifier = self.engine.request("choice", prompt=f"Select a {kind} console", choices=choices)

            # Creation requires an explicit selection and browser permission.
            if identifier == "new":
                fresh = True
                identifier = frame.operation("console", f"Create {kind} console", self.create, kind)
        stream = self.engine.request("reserve", identifier=identifier, kind=kind)

        # The browser must receive terminal data before setup can send input.
        if not stream.ready.wait(90):
            raise StopRun("No browser output. Sign in and check the console before another run.")
        self.streams[identifier] = stream
        frame.operation("setup", f"Verify {kind} console #{identifier}", self.verify, kind, identifier, fresh)
        self.bound[identifier] = kind
        return identifier

    def options(self, kind):
        """Return the start options appropriate for the selected interpreter."""
        executable = {"bash": "bash", "python": "python3", "django": "python3", "postgresql": "psql"}[kind]
        options = dict(self.profile, executable=executable, arguments="")

        # Start the management shell with the profile interpreter.
        if kind == "django":
            options["arguments"] = "manage.py shell -i python"
        return options

    def create(self, kind):
        """Create a server console and ask the desktop to start its browser process."""
        options = self.options(kind)
        probe(options, "PAW:test")
        row = self.api(self.account.create_console, create_options(options))
        identifier = str(int(row["id"]))
        self.engine.request("browser", identifier=identifier, options=options, kind=kind, row=row)
        return identifier

    def verify(self, kind, identifier, fresh):
        """Check for an idle interpreter and verify the configured environment."""
        pattern = {"bash": r"[$#]$", "python": ">>>$", "django": ">>>$", "postgresql": r"=[>#]$"}[kind]
        deadline = time.monotonic() + 60

        # A new console waits for the user's browser to start its process.
        while True:
            text = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]", "", self.latest(identifier)).rstrip()

            # Do not send setup text to a busy process or a password prompt.
            if re.search(pattern, text):
                break

            # Never wait for an existing busy process to accept an unexpected command.
            if not fresh or time.monotonic() >= deadline:
                raise WizardError("Cannot verify the idle prompt. Open a new compatible console.")
        options = self.options(kind)
        options["opening_app"] = not fresh
        token = uuid.uuid4().hex
        marker = "PAW:" + token
        line = probe(options, marker)
        directory = options["working_directory"]

        # Existing sessions must match the profile without changing their environment.
        if not fresh:
            environment = options["environment"]
            django = options["django"]

            # Test the shell settings without sourcing a different activation file.
            if kind == "bash":
                checks = []

                # Compare directory identity so equivalent links are accepted.
                if directory:
                    checks.append(f"[[ $PWD -ef {shlex.quote(directory)} ]]")

                # A configured environment must already be active.
                if environment:
                    checks.append(f"[[ ${{VIRTUAL_ENV:-}} -ef {shlex.quote(environment)} ]]")

                # Do not override a different Django module in a running process.
                if django:
                    checks.append(f"[[ ${{DJANGO_SETTINGS_MODULE:-}} == {shlex.quote(django)} ]]")
                line = " && ".join(checks + [f"printf 'PAW:%s\\n' {token}"])

            # Test the interpreter prefix and directory without calling chdir.
            elif kind in ("python", "django"):
                checks = ["True"]

                # Reject a different Python installation.
                if environment:
                    checks.append(f"__import__('os').path.samefile(__import__('sys').prefix, {environment!r})")

                # Reject a different project.
                if directory:
                    checks.append(f"__import__('os').path.samefile('.', {directory!r})")

                # A Django shell must have loaded the selected settings.
                if django:
                    checks.append(f"__import__('os').getenv('DJANGO_SETTINGS_MODULE') == {django!r}")
                line = f"print('PAW:' + '{token}' if {' and '.join(checks)} else 'Profile mismatch')"
        self.account.send_line(identifier, line)
        for _ in range(5):
            output = self.latest(identifier)

            # Accept only an independent marker line. The echo contains a split marker.
            if marker in output.splitlines():
                return
        raise WizardError("The console does not match the app profile. Select a new console.")

    def execute(self, handle, command):
        """Submit one marked command and collect its output from the selected browser."""
        self.connected()
        stream = self.streams.get(handle.id)

        # A short API snapshot cannot verify the full result of a script command.
        if stream is None:
            raise StopRun("No browser connection for this console.")
        token = uuid.uuid4().hex
        start, end = "BEGIN" + token, "END" + token

        # Bash evaluates the command in the current shell. Preserve the exit code immediately.
        if handle.kind == "bash":
            line = (f"builtin printf '\\nBEGIN%s\\n' {token}; builtin eval -- {shlex.quote(command)}; "
                    f"builtin printf '\\nEND%s:%d\\n' {token} \"$?\"")

        # PostgreSQL uses separate client commands for the two boundaries.
        elif handle.kind == "postgresql":
            line = f"\\echo {start}\n{command}\n\\echo {end}"

        # Python and Django share the interpreter namespace across commands.
        else:
            block = (f"print('BEGIN' + '{token}')\ntry:\n    exec({command!r}, globals())\n"
                     f"except Exception:\n    __import__('traceback').print_exc()\n"
                     f"finally:\n    print('\\nEND' + '{token}')")
            line = f"exec({block!r})"
        try:
            reader = stream.start()
            try:
                self.account.send_line(handle.id, line)
                return collect(reader, start, end, handle.kind == "bash", self.on_output)
            finally:
                stream.release(reader)

        # A lost browser must stop this run without repeating the command.
        except OutputGap as error:
            failure = StopRun(str(error))
            failure.partial = error.partial
            raise failure from error
