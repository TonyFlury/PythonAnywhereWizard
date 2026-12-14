Python syntax for Wizard scripts
================================

This proposal is an alternative to :doc:`Scripting`. The engine does not
yet exist. The examples use Python 3.11 syntax. The Wizard interprets a
defined subset of Python. The console runs the commands that it receives.

Edit a script
-------------

Open the script library. Select **New** to create a script or **Edit**
to open a script in the dockable editor. The editor shows line numbers
and highlights keywords, Wizard functions, strings and comments.
Select **Check syntax** to find errors. Select an error to move the
cursor to its line and column. The check does not run the script.

Code completion (future release)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The editor will suggest names as you type. For example, after
``shell = Console("bash")``, typing ``shell.`` can suggest ``run()``.
You can accept a suggestion or continue typing.

Import and export scripts
-------------------------

Use plain UTF-8 ``.paw`` files to review changes in a version control
system.

#. Select **Import…** in the library. Select the file and its language.
   Review the source in the editor. Check any missing subscript references.
#. If a file already exists, review the differences. Cancel the operation,
   choose another name or confirm replacement.
#. Select **Export…** to save a copy in a local working directory.
   Keep the same relative paths for scripts that call other scripts.
   Review the changes in your version control system before you commit.

An import followed by an export without edits preserves the original
file bytes, including comments, indentation and line endings. The Wizard
does not add settings, credentials or run history to the source file.
Check the source for embedded secrets before you share it.

Make a script from an interactive console
-----------------------------------------

Select **Make script…** in the interactive console. Select the commands
to keep from the current session. Check the status of each command.
The editor shows the selected commands in their original order.

For example, select these two commands in a Bash console.

.. code-block:: console

   $ cd ~/portal
   $ python manage.py check

The Wizard generates this script.

.. code-block:: python

   shell = Console("bash")
   shell.run("cd ~/portal")
   shell.run("python manage.py check")

The Wizard copies the submitted commands without prompts or output.
It preserves quotes, line breaks and indentation in each command.
It uses one console handle so the second command runs in the directory
that the first command selected.

Review the script for settings that depend on the original session.
Replace any marked secret values with secure inputs. Edit the preview,
choose a file name and save the script in the library. Saving the script
does not run it. To run it later, select the target, supply a reason and
confirm the run.

Example
-------

The operator selects an installation, an app and a profile in the Wizard.
This script checks the app before a release. It uses the same Bash
session for the checks and the subscript.

**check.paw**

.. code-block:: python

   release = input("Release identifier", name="release")
   log(f"Check {installation}/{app} for release {release}")
   shell = Console("bash")

   try:
       result = shell.run("python manage.py check")
       log(result)
       call("versions.paw", console=shell, parameters={"release": release})

   # Stop the release check if a command or the subscript fails.
   except WizardError as error:
       log(f"Check failed for {app}. {error}")
       raise

**versions.paw**

.. code-block:: python

   release = input("Release identifier", name="release")
   shell = Console("bash")
   result = shell.run("python --version")
   log(f"Release {release} uses {result}")

The second call to ``input`` uses the supplied value. It does not open
another dialog. The second call to ``Console`` returns the same session.

Select a GitHub release
-----------------------

Use ``select_release()`` to ask the operator which release to deploy.
This example assumes that the app directory contains a Git checkout
and that its ``origin`` refers to the installation's GitHub repository.

.. code-block:: python

   release = select_release()
   shell = Console("bash")
   log(f"Deploy {release.tag} to {installation}/{app}")
   shell.run("git fetch origin --tags")
   shell.run(f"git checkout --detach {release.commit}")
   shell.run("python manage.py check")

The Wizard lists releases from the installation's configured repository.
The operator selects a release by name and tag. Show the repository, tag
and full commit ID before confirmation. Record all three values with the
run. Use the confirmed commit even if the tag changes later.

Put ``select_release()`` at the start of the main script. Resolve this
input before the run confirmation dialog. Return a read-only object
with three string attributes, ``repository``, ``tag`` and ``commit``.
The commit must be a verified full hexadecimal commit ID. Later calls
in this run, including calls from subscripts, return the same selection
without another prompt.

If the repository is missing, no releases are available or the Wizard
cannot resolve the tag, report the cause and stop. Cancellation stops
the run. Never select another release automatically.

Source and syntax
-----------------

The grammar below defines the built-in language. Use the internal
interfaces in :doc:`Plugins` to register language features. Keep the
parser separate from the interpreter and the editor.

Use UTF-8 text. Use Python rules for indentation, comments, string
literals, line continuation and source locations. The file extension
``.paw`` identifies a Wizard script. Select the language explicitly in
the script library. Do not infer the language from the file contents.

The following grammar defines the permitted statements. Braces indicate
repetition. Square brackets indicate an optional part. The grammar uses
Python tokens. Each simple statement ends with a newline.

.. code-block:: text

   script     = statement { statement }
   statement  = simple NEWLINE | branch | loop | handler
   simple     = NAME "=" expression | call | "break" | "continue"
              | "pass" | "raise"
   suite      = NEWLINE INDENT statement { statement } DEDENT
   branch     = "if" expression ":" suite
                { "elif" expression ":" suite } [ "else" ":" suite ]
   loop       = "for" NAME "in" expression ":" suite
   handler    = "try" ":" suite
                "except" "WizardError" [ "as" NAME ] ":" suite
                [ "finally" ":" suite ]
   call       = function "(" [ arguments ] ")"
   function   = "select_release" | "input" | "Console" | "require" | "call" | "log"
              | "upload" | "reload" | "range" | "len" | "extract"
              | expression "." method
   method     = "run" | "strip" | "splitlines"

Use Python precedence and evaluation order. Permit only these expressions:

* Strings, integers, booleans, ``None``, variable names and calls.
* Lists, dictionaries with string keys, parentheses and single indexes.
* Boolean operations, comparisons, membership tests and integer addition
  and subtraction. Use Python truth values and short-circuit evaluation.
* Formatted strings with simple variable names or allowed attributes.
  Omit conversions and format specifications.
* The release attributes ``repository``, ``tag`` and ``commit``.
* The result attributes ``return_code``, ``error_status``, ``code_source``
  and ``console_id``.

Use positional and named arguments as specified below. Do not unpack
arguments. Use ``strip()`` and ``splitlines()`` only on strings. Use
``len(value)`` and ``range(stop)`` with their Python meanings for Python
values. Iterate over lists, strings, dictionary keys, finite ranges or
the lines of a command result. Use ``break`` and
``continue`` only inside a loop. Use a bare ``raise`` only in an exception
handler to report the original failure again.

Reject all other syntax, including imports, arbitrary attribute access,
function definitions and unbounded loops. Check the main script and all
literal subscript paths before the first remote action. Report the file,
line and column of an error. Use a dedicated interpreter for the permitted
operations. Do not pass script files to Python's ``exec`` or ``eval``.

Run context and entry criteria
------------------------------

The Wizard supplies three read-only strings, ``installation``, ``app`` and
``profile``. They identify the target that the operator confirmed. A change
in the UI cannot change these values during a run. Reserve these names,
the global function names and ``WizardError``. All other variables belong
to the current script invocation. Reading an undefined name is an error.

``require(condition, message)``
   Check a Boolean condition. If it is false, stop this invocation before
   its first command and report the message. Use a string for the message.
   Put entry checks at the start of the script, after any necessary inputs.
   Only inputs, local calculations and other entry checks can precede them.
   Check the same rules for each subscript. A failed entry check cannot
   be caught inside the rejected script.

``input(prompt, *, name=None, default=None, secret=False)``
   Return a nonempty string. If a named parameter has a nonempty value,
   return that value. Otherwise, open a modal dialog for this run. Show
   the target and prompt. Use the default as editable text. Save the
   answer under the supplied name for later calls in this invocation.
   Without a name, always prompt. Mask secret input and omit the value
   from audit records. Cancel stops the entire run. If a prompt is
   necessary and no UI is available, fail the run.

Console sessions
----------------

``Console(kind, *, id=None)``
   Return a handle for ``"bash"``, ``"python"``, ``"django"`` or
   ``"postgresql"``. Use the confirmed installation, app and profile.
   An explicit ID selects one existing compatible console. Without an ID,
   use the binding for that type. If no binding exists, use the only
   compatible console or ask the operator to select one. If no console
   exists, offer to create one. Wait for the session to be ready.
   Never silently change the target or create a session for each command.

``handle.run(command, *, check=True)``
   Send one string to the selected session. Wait for completion and
   return a result object. Use the result directly as text or process
   its lines in a loop. Keep the raw terminal stream separately.
   Record output even when the script discards the result.

   Use a triple-quoted string for a multiline command. Preserve its
   contents, including indentation. Send the complete block as one step.
   Use the completion rules for the target console. A timeout, a lost
   session or incomplete output gives an unknown result. Stop the run
   and record the uncertainty. Never resend the command automatically.

The first loop below runs remotely in Python. The second loop runs in
the Wizard. The import belongs to the remote command.

.. code-block:: python

   python = Console("python")
   result = python.run("""import sys
   for part in sys.version_info[:3]:
       print(part)
   """)

   # Record each version component separately for the audit review.
   for component in result:
       log(component)

Command results
---------------

Use the result wherever a script needs text. For example, if the Bash
console returns ``/home/example`` and a newline, the comparison below
succeeds. The log message contains no extra newline.

.. code-block:: python

   shell = Console("bash")
   directory = shell.run("pwd")
   log(f"Working directory {directory}")

   # Report when the shell starts in the account's home directory.
   if directory == "/home/example":
       log("The shell is in the home directory.")

The Wizard removes the command echo and prompt from the response.
It converts line endings to newline characters and removes whitespace
from the start and end of the complete response. It keeps indentation
and blank lines inside the response. These changes apply only to the
script result. They do not change the recording or the audit record.

* Use ``log(result)``, a formatted string or a comparison with a string
  to use the complete text. A result with no text is false in a condition.
  A successful command can have no output.
* Use ``for line in result:`` to read one line at a time without the
  line ending. An empty response gives zero iterations. A single line
  gives one iteration.
* Use ``result[0]`` for the first line and ``len(result)`` for the number
  of lines. Check for an empty result before reading the first line.

Optional status information
~~~~~~~~~~~~~~~~~~~~~~~~~~~

``result.return_code``
   Use the integer exit code from the console when available. Otherwise,
   the Wizard generates a code from the complete response. Never use
   the HTTP status code as the command exit code.

``result.code_source``
   ``"console"`` for an exit code from the console or ``"inferred"`` for
   a code that the Wizard generates.

``result.error_status``
   ``True`` for a nonzero code and ``False`` for zero.

``result.console_id``
   The remote console ID for this command.

How the Wizard generates a code
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Wait for the command to finish. If the console supplies no code, check
only the response to this command. Exclude the prompt, command echo,
terminal formatting and previous output. Apply these rules to all lines
of a multiline response.

* For Python and Django, look for an unhandled exception at the end
  of a traceback or a syntax error from the interpreter.
* For PostgreSQL, look for server diagnostics with severity ``ERROR``,
  ``FATAL`` or ``PANIC``.
* For Bash, look for shell diagnostics such as a command lookup failure
  or a permission failure.

Generate code 1 if a rule detects a failure. Otherwise, generate code 0.
Warnings alone and messages such as ``0 errors`` do not indicate failure.
An inferred zero means that the Wizard found no error. A command can
fail silently, so this code does not prove success.

Record the code, its source and the matching diagnostic in the audit
trail. If the response is incomplete or the session ends before command
completion, record an unknown outcome and stop the run. Do not generate
a code in this case.

By default, any nonzero code raises ``WizardError``. Use
``check=False`` to inspect a failure in the script. The Wizard
still records the failure. This option does not suppress connection
errors, timeouts or incomplete responses.

.. code-block:: python

   shell = Console("bash")
   result = shell.run("test -f ready.txt", check=False)

   # The test command can fail silently. Require a code from Bash.
   if result.code_source == "console" and result.return_code == 0:
       log("The file exists.")
   else:
       log("Cannot confirm that the file exists.")

Text extraction
~~~~~~~~~~~~~~~

``extract(pattern, text)``
   Return the first capture group of the first Python regular expression
   match in the text. Require one group. Raise ``WizardError`` if the
   pattern is invalid or no value matches.

Other operations
----------------

``call(path, *, console=None, parameters=None)``
   Run a subscript synchronously. Use a literal path relative to the
   calling file. Reject recursive calls. Pass named string values in a
   dictionary. Give the child its own variables and a copy of the console
   bindings. A supplied handle overrides the binding for its type in the
   child and its descendants. Preserve changes to the remote session.
   Return ``None`` on success. Record each call under the calling step.

``log(message)``
   Write a string to the audit trail. Return ``None``. Do not send the
   message to a console.

``upload(local_path, remote_path)``
   Resolve a relative local path from the calling script's directory.
   Upload the file to the absolute remote path. An existing file at
   that path will be replaced. Return ``None`` on success.

``reload()``
   Reload the confirmed web app and wait for the API response. Return
   ``None`` on success.

Errors, confirmation and audit
------------------------------

By default, a known command, API or subscript failure raises ``WizardError``.
A handler can recover or report the failure again. An unhandled failure
stops the script. Run ``finally`` after normal completion or a known
failure. Cancellation and unknown results stop all subsequent script
actions, including cleanup commands.

Before a manual run, show the target, script, reason and known parameters.
Require explicit confirmation. Save the audit record before execution.
For each script and subscript call, calculate the SHA-256 digest of the
source bytes before decoding or changing line endings. Include comments
and whitespace. Save the digest with that invocation before its first
step. Execute the same source snapshot. Do not read the file again
between the calculation and execution.
Record later prompt answers when supplied. Follow the same rules for
secret values. Link every command, response and message to the run,
invocation and source line. Record the operator, start time, duration
and result. Preserve the audit hierarchy when a handler catches an error.

Only run scripts from trusted sources. Remote commands have the account's
permissions. A formatted string does not quote values for Bash, Python
or SQL. Do not insert untrusted input directly into command strings.
