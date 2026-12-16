"""Validate and interpret the permitted Python syntax in a Wizard script."""

import ast
from bisect import bisect_left
import hashlib
import io
import json
import operator
import tokenize
from functools import partial
import re
from pathlib import Path
from typing import NamedTuple

from script_library import library_path
from script_time import Clock, Formats, clocks


class WizardError(Exception):
    """Identify a known failure that a script can handle."""


class StopRun(Exception):
    """Stop all script steps, including error handlers and cleanup commands."""


class Aborted(StopRun):
    """Identify a deliberate stop from an abort call in a script."""


class Cancelled(StopRun):
    """Stop the entire run when the user cancels a request."""


class Release(NamedTuple):
    """Identify the repository, tag and commit that the user selected."""

    repository: str
    tag: str
    commit: str


class Result(str):
    """Expose command text as lines with a separate status and console ID."""

    def __new__(cls, raw, identifier, code=None, kind="bash"):
        """Normalise text. Infer a code only for a complete response without an exit code."""
        text = raw.replace("\r\n", "\n").replace("\r", "\n").strip()
        result = super().__new__(cls, text)
        result.lines = text.splitlines()
        result.console_id = identifier
        result.code_source = "console"
        result.evidence = ""

        # Only interpreters without an exit code need a diagnostic check.
        if code is None:
            result.code_source = "inferred"
            pattern = {
                "bash": r"(?:command not found|permission denied|no such file or directory)",
                "python": r"^(?:Traceback \(most recent call last\)|[\w.]*(?:Error|Exception):)",
                "django": r"^(?:Traceback \(most recent call last\)|[\w.]*(?:Error|Exception):)",
                "postgresql": r"^\s*(?:ERROR|FATAL|PANIC):",
            }[kind]
            match = re.search(pattern, text, re.I | re.M)
            code = int(bool(match))

            # Keep the matched diagnostic separate from the original stream.
            if match:
                result.evidence = match.group()
        result.return_code = code
        result.error_status = code != 0
        return result

    def __iter__(self):
        """Iterate over response lines without line endings."""
        return iter(self.lines)

    def __len__(self):
        """Return the number of response lines."""
        return len(self.lines)

    def __getitem__(self, index):
        """Return the indexed line. Raise IndexError for a missing line."""
        return self.lines[index]


FUNCTIONS = {"input", "require", "Console", "call", "log", "upload", "download", "abort", "reload", "range", "len",
             "extract", "select_release", "capture"}
RESERVED = FUNCTIONS | {"installation", "app", "profile", "today", "utc", "WizardError"}
METHODS = {"run", "strip", "splitlines"}
FIELDS = {Clock: Clock._fields, Formats: Formats._fields, Release: Release._fields,
          Result: ("return_code", "error_status", "code_source", "console_id")}


class RegexMatch(ast.cmpop):
    """Identify a Wizard regular expression comparison in the parsed script."""


class RegexNonMatch(ast.cmpop):
    """Identify a negative regular expression test in the parsed script."""


class RegexFullMatch(ast.cmpop):
    """Test whether a pattern matches the complete text."""


class RegexNonFullMatch(ast.cmpop):
    """Test whether a pattern fails to match the complete text."""


REGEX_OPERATORS = {"~==": RegexMatch, "!~=": RegexNonMatch,
                   "@==": RegexFullMatch, "!@=": RegexNonFullMatch}


def regex_match(value, pattern, *, whole=False):
    """Search the text or match all of it. Raise ValueError for an invalid pattern."""

    # Only a string can specify the regular expression.
    if not isinstance(pattern, str):
        raise TypeError("The right side of a regex comparison must be a regular expression string.")
    try:

        # A whole match must include every character, including a final newline.
        if whole:
            return re.fullmatch(pattern, str(value)) is not None
        return re.search(pattern, str(value)) is not None

    # Report a pattern error through the same handler as other script errors.
    except (re.error, OverflowError) as error:
        raise ValueError(f"Invalid regular expression. {error}") from error


def regex_non_match(value, pattern, *, whole=False):
    """Invert the selected comparison. Report invalid patterns as errors."""
    return not regex_match(value, pattern, whole=whole)


def parse_script(name, source):
    """Parse Wizard comparisons at Python equality precedence. Preserve source positions."""

    # Ordinary Python syntax needs no change.
    if not any(symbol in source for symbol in REGEX_OPERATORS):
        return ast.parse(source, filename=name)
    lines = source.split("\n")
    positions = []
    operators = []
    try:
        tokens = tokenize.generate_tokens(io.StringIO(source).readline)
        for token in tokens:
            line, column = token.start

            # Some Python versions classify a single exclamation mark as an error token.
            # Check the token itself to exclude quoted strings and comments.
            # Python reads the first two characters of @== as one assignment token.
            if token.string in ("~", "!", "@="):
                text = lines[line - 1]
                symbol = text[column:column + 3]

                # Leave other uses of these characters for the Python parser.
                if symbol not in REGEX_OPERATORS:
                    continue
                positions.append((line, len(text[:column].encode("utf-8"))))
                operators.append(REGEX_OPERATORS[symbol])
                lines[line - 1] = text[:column] + "== " + text[column + 3:]

    # Let the Python parser give the source position for incomplete editor input.
    except (tokenize.TokenError, IndentationError):
        pass
    tree = ast.parse("\n".join(lines), filename=name)
    for node in ast.walk(tree):

        # Only comparisons can contain a temporary equality operator.
        if isinstance(node, ast.Compare):
            left = node.left
            for index, right in enumerate(node.comparators):
                start = (left.end_lineno, left.end_col_offset)
                pos = bisect_left(positions, start)

                # Limit each replacement to the gap between its operands in a comparison chain.
                if pos < len(positions) and positions[pos] < (right.lineno, right.col_offset):
                    node.ops[index] = operators[pos]()
                left = right
    return tree


COMPARE = {RegexMatch: regex_match, RegexNonMatch: regex_non_match,
           RegexFullMatch: partial(regex_match, whole=True),
           RegexNonFullMatch: partial(regex_non_match, whole=True),
           ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.Gt: operator.gt,
           ast.LtE: operator.le, ast.GtE: operator.ge, ast.In: operator.contains, ast.NotIn: operator.contains}
ALLOWED = (ast.Module, ast.Assign, ast.Name, ast.Load, ast.Store, ast.Expr, ast.Call, ast.keyword,
           ast.Constant, ast.List, ast.Dict, ast.Subscript, ast.BoolOp, ast.And, ast.Or, ast.Compare,
           ast.BinOp, ast.Add, ast.Sub, ast.UnaryOp, ast.USub, ast.UAdd, ast.Not, ast.JoinedStr,
           ast.FormattedValue, ast.Attribute, ast.If, ast.For, ast.Break, ast.Continue, ast.Pass,
           ast.Try, ast.ExceptHandler, ast.Raise, *COMPARE)


def location(name, node):
    """Return a file name, line and one-based column for a source node."""
    return f"{name}:{getattr(node, 'lineno', 1)}:{getattr(node, 'col_offset', 0) + 1}"


class ScriptSyntaxError(ValueError):
    """Give the editor a message and a one-based source position."""

    def __init__(self, name, line, column, message, kind="SyntaxError"):
        """Keep the position separate from the text that identifies the script."""
        self.line = max(1, line or 1)
        self.column = max(1, column or 1)
        self.message = f"{kind}: {message}"
        super().__init__(f"{name}:{self.line}:{self.column} {self.message}")


def assignment_problem(node):
    """Return a correction for the invalid target of an assignment."""
    target = node.targets[0]

    # A method call needs parentheses directly after the method name.
    if isinstance(target, ast.Attribute) and target.attr in METHODS:
        method = ast.unparse(target)
        example = method + "()"

        # A console command requires a string argument.
        if target.attr == "run":
            example = method + '("...")'
        return f"cannot assign to method '{method}' in a Wizard script. Use {example} or result = {example}."

    # Properties and indexed values cannot receive new values in a Wizard script.
    if isinstance(target, (ast.Attribute, ast.Subscript)):
        return f"cannot assign to {ast.unparse(target)!r} in a Wizard script. Store the value in a new variable."

    # A chained assignment requires a separate statement for each variable.
    if len(node.targets) > 1:
        return "chained assignment is not supported in Wizard scripts. Assign each variable separately."
    return "unpacking is not supported in Wizard scripts. Store the result in one variable, then read each item by index."


def validate(name, source, *, draft=False):
    """Return parsed statements. Raise ScriptSyntaxError at the invalid source position."""
    try:
        source = source.replace("\r\n", "\n").replace("\r", "\n")
        tree = parse_script(name, source)

    # Python reports syntax errors in characters, including positions at the end of a line.
    except SyntaxError as error:
        raise ScriptSyntaxError(name, error.lineno, error.offset, error.msg, type(error).__name__) from error

    # A Python draft can be saved before all Wizard operations are valid.
    if draft:
        return tree.body

    def fail(node, message, kind="SyntaxError"):
        """Convert the parser's UTF-8 byte offset to a one-based character column."""
        line = source.split("\n")[node.lineno - 1]
        prefix = line.encode("utf-8")[:node.col_offset].decode("utf-8")
        raise ScriptSyntaxError(name, node.lineno, len(prefix) + 1, message, kind)

    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

        # Reject every operation outside the language before any server action.
        if not isinstance(node, ALLOWED):
            position = node

            # An operator has no position. Use the enclosing expression.
            if not hasattr(node, "lineno"):
                position = parents[node]
            suggestions = {
                ast.While: "'while' is not supported in Wizard scripts. Use a for loop with a finite collection or range.",
                ast.Import: "'import' is not supported in Wizard scripts. Use a Python console to import modules.",
                ast.ImportFrom: "'import' is not supported in Wizard scripts. Use a Python console to import modules.",
                ast.FunctionDef: "function definitions are not supported in Wizard scripts. Use call() to run a separate script.",
                ast.AugAssign: "augmented assignment is not supported in Wizard scripts. Use a full assignment such as count = count + 1.",
            }
            message = "unsupported syntax in a Wizard script. See Script language help."
            fail(position, suggestions.get(type(node), message))
        problem = ""

        # Do not permit mutation through an index, an attribute or a reserved name.
        if isinstance(node, ast.Assign) and (len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name)):
            problem = assignment_problem(node)

        # Loops require a single variable and a finite iterable.
        elif isinstance(node, ast.For) and (not isinstance(node.target, ast.Name) or node.orelse):
            problem = "Use a single loop variable without a loop else clause."

        # Preserve built-in values across all statements.
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and node.id in RESERVED:
            problem = f"cannot assign to read-only name {node.id!r}"

        # Exclude binary data, floating point values and complex literals.
        elif isinstance(node, ast.Constant) and not isinstance(node.value, (str, int, type(None))):
            problem = "Use a string, integer, Boolean or None."

        # The interpreter never exposes Python object internals.
        elif isinstance(node, ast.Attribute) and node.attr not in METHODS.union(*FIELDS.values()):
            fail(node, f"{ast.unparse(node.value)!r} has no attribute {node.attr!r}", "AttributeError")

        # Formatted strings cannot invoke conversions or format instructions.
        elif isinstance(node, ast.FormattedValue) and (node.conversion != -1 or node.format_spec
                                                       or not isinstance(node.value, (ast.Name, ast.Attribute))):
            problem = "Use a variable or property without a format specification."

        # Reject dictionary expansion and statements that discard non-call expressions.
        elif isinstance(node, ast.Dict) and None in node.keys:
            problem = "dictionary unpacking is not supported in Wizard scripts"

        # Reject statements that discard a value without calling a function.
        elif isinstance(node, ast.Expr) and not isinstance(node.value, ast.Call):
            problem = "Use an assignment or a call."

        # A handler can catch only known command failures.
        elif isinstance(node, ast.Try) and (len(node.handlers) != 1 or node.orelse):
            problem = "Use one except WizardError handler."

        # Reject handlers for other exceptions and reserved variable names.
        elif isinstance(node, ast.ExceptHandler) and (not isinstance(node.type, ast.Name)
                or node.type.id != "WizardError" or node.name in RESERVED):
            problem = "Use except WizardError with an optional variable."

        # Only a handler can report its original error again.
        elif isinstance(node, ast.Raise) and node.exc is not None:
            problem = "Use a bare raise in a handler."

        # Resolve calls by registered name only. Never call an arbitrary script value.
        elif isinstance(node, ast.Call):
            func = node.func
            keywords = set()
            for keyword in node.keywords:

                # An expanded dictionary can hide the names of arguments.
                if keyword.arg is None:
                    fail(keyword, "keyword argument unpacking is not supported in Wizard scripts")

                # Point to the second use of the name so the user can correct it.
                if keyword.arg in keywords:
                    fail(keyword, f"keyword argument repeated: {keyword.arg}")
                keywords.add(keyword.arg)

            # Only registered global functions can start an operation.
            if isinstance(func, ast.Name) and func.id in FUNCTIONS:

                # Resolve every subscript path before a run starts.
                if func.id == "call" and (not node.args or not isinstance(node.args[0], ast.Constant)
                                          or not isinstance(node.args[0].value, str)):
                    problem = "Specify a literal subscript path."

            # Reject indirect calls and unknown receiver methods.
            elif not isinstance(func, ast.Attribute) or func.attr not in METHODS:

                # A console variable receives commands through its run method.
                if isinstance(func, ast.Name):
                    fail(func, f"function {func.id!r} is not defined. "
                         f'For a console, use {func.id}.run("...").', "NameError")

                # Show the object and the method name to help the user find a spelling error.
                if isinstance(func, ast.Attribute):
                    fail(func, f"{ast.unparse(func.value)!r} has no callable attribute {func.attr!r}", "AttributeError")
                problem = "indirect calls are not supported in Wizard scripts"

        # A validation failure must identify the original source file.
        if problem:
            fail(node, problem)
    check_blocks(fail, tree.body)
    return tree.body


def check_blocks(fail, body, loop=False, handler=False, top=True):
    """Check loop controls, handlers and the order of entry criteria."""
    started = False
    for node in body:
        criterion = False
        for child in ast.walk(node):

            # Inputs and entry checks must precede console or API work.
            if isinstance(child, ast.Call) and isinstance(child.func, ast.Name):
                function = child.func.id

                # A nested handler must not bypass an entry criterion.
                if function == "require" and (started or not top or not isinstance(node, ast.Expr)
                                              or child is not node.value):
                    fail(child, "Put require at the start of the script.")

                # A command or side effect ends the entry section.
                if function in {"Console", "log", "upload", "download", "abort", "reload", "call"}:

                    # A check cannot send commands while it evaluates its arguments.
                    if criterion:
                        fail(child, "Use local values in an entry check.")
                    started = True
                criterion = criterion or function == "require"

        # The parser accepts these control statements outside a loop or handler.
        if isinstance(node, (ast.Break, ast.Continue)) and not loop:
            fail(node, f"'{ast.unparse(node)}' outside loop. Use {ast.unparse(node)} inside a for loop.")

        # Only a handler can supply the original error.
        if isinstance(node, ast.Raise) and not handler:
            fail(node, "'raise' outside an exception handler. Use raise inside an except WizardError handler.")

        # Check each branch before it can affect a remote target.
        if isinstance(node, (ast.If, ast.For, ast.Try)):
            started = True
            check_blocks(fail, node.body, loop or isinstance(node, ast.For), handler, False)
            check_blocks(fail, node.orelse, loop, handler, False)

            # Only the exception branch can use a bare raise.
            if isinstance(node, ast.Try):
                check_blocks(fail, node.handlers[0].body, loop, True, False)
                check_blocks(fail, node.finalbody, loop, handler, False)


class Source(NamedTuple):
    """Keep the exact source bytes, validated statements and hash together."""

    raw: bytes
    body: list
    digest: str


class Program:
    """Load and check a complete script tree before the first operation."""

    def __init__(self, root, name):
        """Load the main file and literal children. Reject unsafe paths and recursion."""
        self.root = Path(root)
        self.name = name
        self.files = {}
        self.load(name, ())

    def child(self, parent, relative):
        """Resolve a subscript against its caller inside the script library."""
        path = Path(parent).parent / relative

        # Absolute paths must never override the script library.
        if Path(relative).is_absolute() or "\\" in relative:
            raise ValueError("Use a relative subscript path.")
        name = path.as_posix()
        library_path(self.root, name)
        return name

    def load(self, name, stack):
        """Read each source once and reject cyclic or excessively deep calls."""

        # Prevent a call from returning to an active parent.
        if name in stack or len(stack) >= 32:
            raise ValueError(f"{name}: Recursive or excessively deep call.")

        # Multiple callers share the same immutable source snapshot.
        if name in self.files:
            return
        raw = library_path(self.root, name).read_bytes()
        body = validate(name, raw.decode("utf-8-sig"))
        for statement in body:
            for node in ast.walk(statement):

                # Validate children even when the parent branch will not run.
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "call":
                    try:
                        self.load(self.child(name, node.args[0].value), stack + (name,))

                    # Identify the caller for missing or invalid files.
                    except (OSError, ValueError) as error:
                        raise ValueError(f"{location(name, node)} {error}") from error
        self.files[name] = Source(raw, body, hashlib.sha256(raw).hexdigest())


class Flow(Exception):
    """Carry break or continue to the nearest loop."""


class Console:
    """Keep one remote console binding for an invocation and its children."""

    def __init__(self, kind, identifier):
        """Store a supported interpreter type and its verified remote ID."""
        self.kind = kind
        self.id = str(identifier)


class Engine:
    """Run a checked program with one fixed target, clock and set of console bindings."""

    def __init__(self, program, audit, service, installation, app, profile, *, ask=None, display=None,
                 instant=None, locale=None):
        """Bind the selected target, service, optional prompt and output callbacks."""
        self.program = program
        self.audit = audit
        self.service = service

        # The remote adapter requests user decisions through this run.
        if hasattr(service, "engine"):
            service.engine = self
        self.ask = ask
        self.display = display
        self.globals = dict(installation=installation, app=app, profile=profile)
        self.globals.update(clocks(instant, locale))
        self.target = installation, app
        self.bindings = {}
        self.secrets = set()
        self.release = None
        self.remaining = 100000
        self.root_id = None
        self.used = False

    def mask(self, value):
        """Remove known secret input from display text and stored messages."""
        for secret in sorted(self.secrets, key=len, reverse=True):

            # Preserve byte streams when masking terminal output.
            if isinstance(value, bytes):
                value = value.replace(secret.encode(), b"[hidden]")
            else:
                value = value.replace(secret, "[hidden]")
        return value

    def emit(self, value):
        """Send masked text to the run monitor when one is attached."""

        # A run without an open window still writes to the audit database.
        if self.display:
            self.display(self.mask(str(value)))

    def request(self, request_type, **details):
        """Ask the host for input. Treat dismissal as cancellation of the entire run."""

        # Never guess an answer in a background run.
        if not self.ask:
            raise StopRun("The run requires user input.")
        reply = self.ask(request_type, details)

        # Cancellation must bypass script error handlers.
        if reply is None:
            raise Cancelled("Run cancelled.")
        return reply

    def run(self, reason, parameters=None):
        """Collect initial values, require confirmation and run the main snapshot once."""

        # A repeated run needs a new snapshot, clock and confirmation.
        if self.used or not reason.strip() or not all(self.target):
            raise StopRun("Select a target and enter a reason for a new run.")
        self.used = True
        self.reason = reason.strip()
        frame = Frame(self, self.program.name, parameters or {}, None, {})
        frame.prepare()
        summary = dict(script=frame.name, reason=self.mask(self.reason), parameters=frame.parameters_json(),
                       digest=frame.source.digest, profile=self.globals["profile"])

        # A dismissed dialog must never authorise a remote action.
        if self.request("confirm", **summary) is not True:
            raise Cancelled("Run cancelled.")
        frame.execute()
        return self.root_id


class Frame:
    """Interpret one invocation with its own variables and input values."""

    def __init__(self, engine, name, parameters, parent, bindings):
        """Bind a source snapshot to its caller, arguments and console overrides."""
        self.engine = engine
        self.name = name
        self.source = engine.program.files[name]
        self.parent = parent
        self.bindings = bindings.copy()
        self.parameters = dict(parameters)
        for statement in self.source.body:
            for node in ast.walk(statement):

                # Mask supplied secret values before writing the invocation record.
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "input":
                    options = {item.arg: item.value for item in node.keywords}
                    key = getattr(options.get("name"), "value", None)

                    # A secret with a dynamic name requires conservative masking.
                    if "secret" in options and getattr(options["secret"], "value", True):
                        for parameter, value in self.parameters.items():

                            # Retain non-secret arguments for readable confirmation.
                            if value and key in (None, parameter):
                                engine.secrets.add(str(value))
        self.values = engine.globals.copy()
        self.entry = None
        self.line = name
        self.error = None
        self.last = None
        self.start = 0
        self.answers = {}

    def parameters_json(self):
        """Return masked parameters and the selected release for confirmation and audit."""
        values = {}
        for key, value in (self.parameters | self.answers).items():
            values[key] = self.engine.mask(str(value))
        values["profile"] = self.engine.globals["profile"]

        # Keep the selected commit unchanged in every invocation.
        if self.engine.release:
            values["release"] = self.engine.release._asdict()
        return json.dumps(values, ensure_ascii=False)

    def prepare(self):
        """Collect initial inputs and local assignments without sending a command."""
        for statement in self.source.body:

            # Leave entry checks and all side effects for the audited invocation.
            if not isinstance(statement, ast.Assign):
                break
            for node in ast.walk(statement):

                # Stop before the first remote or script action.
                if isinstance(node, ast.Call) and (not isinstance(node.func, ast.Name)
                        or node.func.id not in {"input", "len", "range", "select_release", "extract"}):
                    return
            self.block([statement])
            self.start += 1

    def execute(self):
        """Write the invocation hash before execution. Close the record on every outcome."""
        run = self.engine
        kind = "script"
        parent = None
        caller = ""

        # Each call gets a separate child record and source location.
        if self.parent:
            kind = "subscript"
            parent = self.parent.entry
            caller = self.parent.line
        self.entry = run.audit.begin_step(*run.target, kind, self.name, parent=parent,
                                          reason=run.mask(run.reason), parameters=self.parameters_json(),
                                          digest=self.source.digest, source=caller)

        # Report the root identifier only after the audit commit succeeds.
        if not self.parent:
            run.root_id = self.entry
        run.emit(f"Started {self.name} · #{self.entry}")
        try:
            self.block(self.source.body[self.start:])

        # Stop the run if an operation fails or its result is unknown.
        except Exception as error:
            status = "failed"

            # Keep the script's decision on each active invocation up to the main script.
            if isinstance(error, Aborted):
                status = "aborted"

            # A user can cancel a prompt during the run.
            elif isinstance(error, Cancelled):
                status = "cancelled"

            # An interrupted command can have an unknown result.
            elif isinstance(error, StopRun):
                status = "unknown"
            message = type(error).__name__

            # Avoid storing untrusted network response bodies or credentials.
            if isinstance(error, (StopRun, WizardError)):
                message = run.mask(str(error))
            run.audit.finish_step(self.entry, status, message)
            raise
        run.audit.finish_step(self.entry, "success")
        run.emit(f"Completed {self.name}")

    def block(self, body):
        """Interpret statements in source order and identify the failing statement."""
        for node in body:
            self.engine.remaining -= 1
            self.line = location(self.name, node)

            # Bound nested loops even when a script builds a very large range.
            if self.engine.remaining < 0:
                raise StopRun(f"{self.line} Statement limit reached.")
            try:
                self.statement(node)

            # Convert value errors to script diagnostics without exposing Python internals.
            except (TypeError, ValueError, KeyError, IndexError, OverflowError, AttributeError) as error:
                raise WizardError(f"{self.line} {error}") from error

    def statement(self, node):
        """Apply a validated assignment, branch, loop or exception handler."""
        value = self.expression

        # Assignments affect the current invocation only.
        if isinstance(node, ast.Assign):
            self.values[node.targets[0].id] = value(node.value)

        # A standalone call still records its results.
        elif isinstance(node, ast.Expr):
            value(node.value)

        # Evaluate only the selected branch.
        elif isinstance(node, ast.If):
            branch = node.orelse

            # A true condition selects the first suite.
            if value(node.test):
                branch = node.body
            self.block(branch)

        # Permit finite containers and command response lines.
        elif isinstance(node, ast.For):
            items = value(node.iter)

            # Exclude opaque handles and clock records from iteration.
            if not isinstance(items, (list, dict, range, str)):
                raise WizardError(f"{self.line} Expected a finite collection.")
            for item in items:
                self.values[node.target.id] = item
                try:
                    self.block(node.body)

                except Flow as control:

                    # Break ends the loop. Continue proceeds to its next item.
                    if control.args[0] == "break":
                        break

        # Loop control must pass through nested handlers.
        elif isinstance(node, ast.Break):
            raise Flow("break")

        # Skip the remaining statements for this item.
        elif isinstance(node, ast.Continue):
            raise Flow("continue")

        # A bare raise preserves the original failure.
        elif isinstance(node, ast.Raise):
            raise self.error

        # Run cleanup only after normal completion or a known script failure.
        elif isinstance(node, ast.Try):
            try:
                self.handle(node)
            except (WizardError, Flow):
                self.block(node.finalbody)
                raise
            self.block(node.finalbody)

    def handle(self, node):
        """Run the handler for known failures and restore the enclosing error."""
        try:
            self.block(node.body)

        # Unknown results and cancellations bypass this handler.
        except WizardError as error:
            handler = node.handlers[0]
            previous, self.error = self.error, error

            # Supply the diagnostic as text only when the script requests it.
            if handler.name:
                self.values[handler.name] = self.engine.mask(str(error))
            try:
                self.block(handler.body)
            finally:
                self.error = previous

    def expression(self, node):
        """Evaluate one permitted expression without accessing Python globals."""
        read = self.expression

        # Constants and names are restricted during validation.
        if isinstance(node, ast.Constant):
            return node.value

        # Read only the current invocation and its fixed globals.
        if isinstance(node, ast.Name):
            return self.values[node.id]

        # Build containers from validated values only.
        if isinstance(node, ast.List):
            return [read(item) for item in node.elts]

        # Build each named value in the order specified by the script.
        if isinstance(node, ast.Dict):
            result = {}
            for key, val in zip(node.keys, node.values):
                key = read(key)

                # Restrict keys to names usable as script parameters.
                if not isinstance(key, str):
                    raise ValueError("Use string dictionary keys.")
                result[key] = read(val)
            return result

        # Index text, collections and results without exposing record internals.
        if isinstance(node, ast.Subscript):
            obj = read(node.value)

            # Console handles and clock components are not collections.
            if not isinstance(obj, (str, list, dict, range)):
                raise ValueError("This value has no index.")
            return obj[read(node.slice)]

        # Permit only fields registered for the actual result type.
        if isinstance(node, ast.Attribute):
            obj = read(node.value)

            # Reject attributes that belong to a different script type.
            if node.attr not in FIELDS.get(type(obj), ()):
                raise ValueError(f"Unknown property {node.attr}.")
            return getattr(obj, node.attr)

        # Formatted text has no access to Python format specifications.
        if isinstance(node, ast.JoinedStr):
            return "".join(str(read(part)) for part in node.values)

        # Insert only the value of a checked expression.
        if isinstance(node, ast.FormattedValue):
            return str(read(node.value))

        # Preserve short-circuit order so an unused expression has no side effects.
        if isinstance(node, ast.BoolOp):
            for part in node.values:
                current = read(part)

                # Stop on the first false AND operand or first true OR operand.
                if bool(current) == isinstance(node.op, ast.Or):
                    break
            return current

        # Chained comparisons evaluate each operand once.
        if isinstance(node, ast.Compare):
            left = read(node.left)
            for op, right in zip(node.ops, node.comparators):
                other = read(right)

                # Membership tests use the collection on the right.
                if isinstance(op, (ast.In, ast.NotIn)):
                    match = (left in other) != isinstance(op, ast.NotIn)
                else:
                    match = COMPARE[type(op)](left, other)

                # A failed comparison skips the remaining operands.
                if not match:
                    return False
                left = other
            return True

        # Restrict binary arithmetic to integers.
        if isinstance(node, ast.BinOp):
            left, right = read(node.left), read(node.right)

            # Disallow concatenation of containers through arithmetic.
            if type(left) is not int or type(right) is not int:
                raise ValueError("Use integers for arithmetic.")
            return {ast.Add: operator.add, ast.Sub: operator.sub}[type(node.op)](left, right)

        # Apply a sign or a Boolean inversion to one value.
        if isinstance(node, ast.UnaryOp):
            return {ast.Not: operator.not_, ast.UAdd: operator.pos, ast.USub: operator.neg}[type(node.op)](
                read(node.operand))

        # Validation limits the remaining expression type to a named call or method.
        return self.invoke(node)

    def invoke(self, node):
        """Dispatch a named built-in or an approved method with evaluated arguments."""
        read = self.expression
        functions = dict(Console=self.console, log=self.log, input=self.prompt, call=self.call,
                         require=self.require, upload=self.upload, reload=self.reload,
                         abort=self.abort, download=self.download,
                         select_release=self.select_release, capture=self.capture,
                         range=self.finite_range, len=len, extract=self.extract)

        # Resolve the receiver before the arguments to preserve source order.
        if isinstance(node.func, ast.Name):
            function = functions[node.func.id]
        else:
            obj = read(node.func.value)
            name = node.func.attr

            # The run method requires a handle that belongs to this run.
            if isinstance(obj, Console) and name == "run":
                function = partial(self.command, obj)

            # Text operations cannot call arbitrary object methods.
            elif isinstance(obj, str) and name in ("strip", "splitlines"):
                function = getattr(obj, name)
            else:
                raise ValueError("Invalid method for this value.")
        args = [read(arg) for arg in node.args]
        kwargs = {kw.arg: read(kw.value) for kw in node.keywords}
        return function(*args, **kwargs)

    @staticmethod
    def finite_range(stop):
        """Return a finite range starting at zero."""
        return range(stop)

    @staticmethod
    def extract(pattern, text):
        """Return the first capture group. Report invalid patterns or missing values."""
        try:
            expression = re.compile(pattern)

        # An invalid pattern is a known script error.
        except re.error as error:
            raise ValueError(str(error)) from error
        match = expression.search(text)

        # A missing value must not silently become a command argument.
        if expression.groups != 1 or not match or match[1] is None:
            raise ValueError("Expected one matching capture group.")
        return match[1]

    def require(self, condition, message):
        """Reject this invocation if the entry criterion is false."""

        # Entry criteria precede all commands and cannot be caught by this invocation.
        if condition is not True:
            raise WizardError(f"{self.line} {message}")

    def prompt(self, prompt, *, name=None, default=None, secret=False):
        """Read a parameter or prompt once. Mask secret values before storing answers."""
        response = self.parameters.get(name)

        # Ask the user only when a named value is absent.
        if not response:
            response = self.engine.request("input", prompt=str(prompt), default=default, secret=secret)

        # Empty input must not silently substitute a missing argument.
        if not isinstance(response, str) or not response.strip():
            raise ValueError("Enter a value.")

        # Mask the value before confirmation, display and audit.
        if secret:
            self.engine.secrets.add(response)

        # Named answers are available to subsequent calls within this invocation.
        if name:
            self.parameters[name] = response
        else:
            self.answers[f"input {len(self.answers) + 1}"] = response

        # Later inputs need a separate audit update after the invocation has started.
        if self.entry:
            self.engine.audit.step_parameters(self.entry, self.parameters_json())
        return response

    def select_release(self):
        """Resolve the repository tag before confirmation and reuse the same release."""
        run = self.engine

        # No script may switch to another commit after the user confirms.
        if run.release is None:

            # A first selection must occur in the main input section.
            if self.entry:
                raise WizardError("Select a release before the run confirmation.")
            run.release = run.service.release()
        return run.release

    def call(self, path, *, console=None, parameters=None):
        """Invoke a checked child snapshot with a private parameter and binding scope."""
        name = self.engine.program.child(self.name, path)
        bindings = self.bindings.copy()

        # Explicit overrides apply to this call and its descendants only.
        if console is not None:

            # Reject a raw ID that has no verified console type.
            if not isinstance(console, Console):
                raise ValueError("Use a Console handle.")
            bindings[console.kind] = console

        # Each subscript must receive a mapping of named string parameters.
        if parameters is not None and (not isinstance(parameters, dict) or
                                       not all(isinstance(v, str) for v in parameters.values())):
            raise ValueError("Pass a dictionary of string parameters.")
        child = Frame(self.engine, name, parameters or {}, self, bindings)
        child.execute()

    def console(self, kind, *, id=None):
        """Reuse a binding or ask the service for one compatible console."""
        kind = kind.lower()
        run = self.engine

        # Do not dispatch a command to an unknown interpreter.
        if kind not in ("bash", "python", "django", "postgresql"):
            raise ValueError("Unsupported console type.")

        # An explicit handle does not change the default choice for the caller.
        if id is not None:
            return Console(kind, run.service.bind(kind, str(id), self))

        # Subscripts can supply an inherited override.
        if kind in self.bindings:
            return self.bindings[kind]

        # Reuse the same default process across repeat calls and subscripts.
        if kind not in run.bindings:
            run.bindings[kind] = Console(kind, run.service.bind(kind, None, self))
        return run.bindings[kind]

    def capture(self):
        """Return the last command result without changing the recording."""

        # A new invocation cannot read a command from another script by accident.
        if self.last is None:
            raise ValueError("No previous command.")
        return self.last

    def begin(self, kind, label, identifier=None):
        """Save a masked step before its side effect and return the committed ID."""
        run = self.engine
        entry = run.audit.begin_step(*run.target, kind, run.mask(str(label)), parent=self.entry,
                                     console=identifier, source=self.line)
        run.emit(label)
        return entry

    def log(self, message):
        """Write a message directly to the current invocation's audit tree."""
        entry = self.begin("log", message)
        self.engine.audit.finish_step(entry, "success")

    def abort(self, message=""):
        """Record the optional reason and raise Aborted to stop all active scripts."""
        reason = self.engine.mask(str(message)).strip()
        label = "Script aborted."

        # Keep the default message when the script gives no reason.
        if reason:
            label = f"Script aborted. {reason}"
        entry = self.begin("abort", label)
        self.engine.audit.finish_step(entry, "aborted")
        raise Aborted(f"{self.line} {label}")

    def download(self, remote_path, local_path, *, overwrite=False):
        """Audit a file download. Resolve relative destinations from the current script."""
        local = (self.engine.program.root / self.name).parent / local_path
        self.operation("download", f"Download {remote_path} to {local}", self.engine.service.download,
                       remote_path, local, overwrite)

    def upload(self, local_path, remote_path):
        """Copy a file relative to the current script to an absolute server path."""
        local = (self.engine.program.root / self.name).parent / local_path
        self.operation("upload", f"Upload {local_path} to {remote_path}", self.engine.service.upload,
                       local, remote_path)

    def reload(self):
        """Request a reload of the confirmed application."""
        self.operation("reload", "Reload " + self.engine.target[1], self.engine.service.reload)

    def operation(self, kind, label, action, *args):
        """Audit a service action and return its value. Never retry unknown outcomes."""
        entry = self.begin(kind, label)
        try:
            result = action(*args)

        # Keep a rejected request separate from an unconfirmed request.
        except WizardError as error:
            self.engine.audit.finish_step(entry, "failed", self.engine.mask(str(error)))
            raise

        # An interruption cannot prove whether the server applied the action.
        except Exception:
            self.engine.audit.finish_step(entry, "unknown")
            raise
        self.engine.audit.finish_step(entry, "success")
        return result

    def command(self, handle, command, *, check=True):
        """Commit a command, collect its response once and return the text and status."""
        run = self.engine

        # Reject non-text and empty commands before sending input.
        if not isinstance(command, str) or not command.strip() or not isinstance(check, bool):
            raise ValueError("Enter a command.")
        entry = self.begin("command", command, handle.id)
        delivered = False

        def publish(data):
            """Commit verified output before displaying it in live playback."""
            nonlocal delivered
            run.audit.step_output(entry, data)
            delivered = True
            run.emit(data.decode(errors="replace"))

        # A secret can span two packets. Mask complete output in runs with secrets.
        if hasattr(run.service, "on_output"):
            run.service.on_output = None

            # Publish in real time only when a packet cannot expose a secret.
            if not run.secrets:
                run.service.on_output = publish
        try:
            raw, code = run.service.execute(handle, command)

        # Save partial data when the browser cannot prove completion.
        except Exception as error:
            data = getattr(error, "partial", b"")

            # Published messages are already in the audit trail.
            if not delivered:
                run.audit.step_output(entry, run.mask(data))
            run.audit.finish_step(entry, "unknown", "Incomplete response.")
            message = "Command delivery or output is unknown."

            # Only display explicit service diagnostics, never transport exception bodies.
            if isinstance(error, StopRun):
                message = str(error)
            raise StopRun(f"{self.line} {message}") from error
        masked = run.mask(raw)

        # A complete native response or a masked stream has one audit event.
        if not delivered:
            run.audit.step_output(entry, masked)
        text = raw

        # Preserve terminal bytes in SQLite and decode only the value used by the script.
        if isinstance(raw, bytes):
            text = raw.decode(errors="replace")
        result = Result(text, handle.id, code, handle.kind)
        self.last = result
        status = {True: "failed", False: "success"}[result.error_status]
        info = f"{handle.kind} · {result.code_source} code {result.return_code} {result.evidence}"
        run.audit.finish_step(entry, status, run.mask(info))

        # The live monitor has already received the browser output.
        if not delivered:
            run.emit(text)
        run.emit(info)

        # An explicit check=False permits inspection of a known unsuccessful result.
        if check and result.error_status:
            raise WizardError(f"{self.line} {info}")
        return result
