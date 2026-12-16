Use conditions and loops
========================

Choose an action
----------------

Use ``if`` to test a condition. Use ``elif`` for another test and ``else``
for the remaining cases. Indent the steps for each case.

.. code-block:: python

   shell = Console("bash")
   result = shell.run("test -f ready.txt", check=False)

   # The file test can fail without output. Check the source of the code first.
   if result.code_source != "console":
       log("The file status is unknown.")

   # Bash returns zero when the file exists.
   elif result.return_code == 0:
       log("The file exists.")

   # A nonzero code cannot confirm that the file exists.
   else:
       log("Check the file and its permissions.")

Use ``==`` to compare values and ``=`` to store a value. Combine tests
with ``and``, ``or`` and ``not``. Use ``in`` to test for membership.

Match a regular expression
--------------------------

Put the value on the left and the regular expression string on the
right. Use ``~`` in the operator to search for a pattern anywhere in
the text. Use ``@`` in the operator to check the complete text.

.. list-table::
   :header-rows: 1

   * - Expression
     - The result is ``True`` when
   * - ``item ~== pattern``
     - The pattern matches any part of the text.
   * - ``item !~= pattern``
     - The search finds no match.
   * - ``item @== pattern``
     - The pattern matches the entire text.
   * - ``item !@= pattern``
     - The pattern does not match the entire text.

For example, ``"app42" ~== r"\d+"`` gives ``True`` because the search
finds ``42``. The test ``"app42" @== r"\d+"`` gives ``False`` because
the text also contains letters. Use ``"app42" @== r"app\d+"`` to check
the complete name.

.. code-block:: python

   shell = Console("bash")
   version = shell.run("python --version")
   pattern = r"^Python 3\.\d+"

   # Stop the script if the command does not report Python 3.
   if version !~= pattern:
       abort("Python 3 is required.")

Use a raw string such as ``r"\d+"`` to keep the backslash in the pattern.
All four tests are case-sensitive by default.

The Wizard searches the complete command result. To check the start of
each line, use a pattern such as ``r"(?m)^ERROR:"``. Use ``(?i)`` to ignore
case. An invalid pattern raises ``WizardError`` when the script evaluates
the test. Use ``extract()`` to get the matching text from a capture group.

Read one line at a time
-----------------------

The Wizard runs this loop once for each line of output. It sends
only one command to the console.

.. code-block:: python

   shell = Console("bash")
   files = shell.run("ls -1")

   # Record each file on a separate line in the audit trail.
   for filename in files:
       log(filename)

Repeat a command
----------------

Use a list to supply the values for a loop. This example uses the
same Bash console for both commands.

.. code-block:: python

   shell = Console("bash")

   # Check both tools so the audit trail contains both versions.
   for tool in ["python", "git"]:
       version = shell.run(f"{tool} --version")
       log(version)

Use ``range(3)`` for the values 0, 1 and 2. A loop over a dictionary
gives its keys. A loop over a string gives individual characters.
Use ``continue`` to skip the remaining steps for one item. Use
``break`` to leave the loop. Wizard scripts do not support ``while``.
