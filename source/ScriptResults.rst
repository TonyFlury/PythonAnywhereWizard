Use command output
==================

Assign the result of ``run()`` to a variable. Use the variable as text.
This example writes the working directory to the audit trail.

.. code-block:: python

   shell = Console("bash")
   directory = shell.run("pwd")
   log(f"Working directory {directory}")

The Wizard records commands and output even if the console window is
closed. You do not need to assign a result to keep the recording.

Use the last result
-------------------

Use ``capture()`` after a command to get its result. It returns the last
command result in this script, even if the script uses several consoles.
It does not send the command again or change the display.

.. code-block:: python

   shell = Console("bash")
   shell.run("pwd")
   directory = capture()
   version = shell.run("python --version")
   log(f"{directory} uses {version}")

Read lines and extract text
---------------------------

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

For example, this command prints two lines. The first line is
``version=3``. The script extracts ``3`` and uses it in a second command.

.. code-block:: python

   shell = Console("bash")
   result = shell.run("printf 'version=3\\nready\\n'")
   version = extract("version=([0-9]+)", result[0])
   shell.run(f"echo Version {version}")

``extract(pattern, text)``
   Return the first capture group of the first Python regular expression
   match in the text. Require one group. Raise ``WizardError`` if the
   pattern is invalid or no value matches.

Check the status
----------------

A command can succeed without output. By default, a nonzero code raises
``WizardError``. Use ``check=False`` to read the result of a failed command.

.. code-block:: python

   shell = Console("bash")
   result = shell.run("test -f ready.txt", check=False)
   log(f"File check returned {result.return_code}")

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

If the console supplies no code, the Wizard checks the response for
errors. It sets the code to 1 if it finds an error and 0 otherwise.
An inferred zero cannot confirm that a command succeeded silently.

If the response is incomplete, the Wizard stops the run even with
``check=False``. Check the remote state before you repeat the command.
