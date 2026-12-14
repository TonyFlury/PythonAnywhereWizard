Scripting
=========

This proposal defines version 1 of the Wizard scripting language.
The application does not yet include the engine.

Example
-------

Save both files in the same directory. Run ``check.paw`` to check the app,
the Python version and the database. If the database check fails, the
Wizard records the server time in the audit trail.

**check.paw**

.. code-block:: text

   ask app Enter the expected web app name.
   require app {{app}}
   require console bash
   require console python

   bash pwd
   python import sys
   python print(sys.version)

   call database.paw
   on error
       bash date -u
   end

**database.paw**

.. code-block:: text

   require console postgresql

   postgresql SELECT current_database();

Start a script from the main window
-----------------------------------

Select the installation, web app and script. Review the target and
the parameter values. Enter the reason for the run.

In the confirmation dialog, check the script, installation, app,
parameters and reason. Select **Run script** to confirm this run.
The Wizard must save the audit record before the script starts.
If you select **Cancel** or close the dialog, the script does not start.
Confirm each repeat run separately.

View a script run
-----------------

You can start a script with the console window closed. You can also
close the window while the script runs. The engine continues to read
and save command output from each remote console. You only need
``capture`` if the script must use a value from the output.

Open the console window and select a run to see its history from the
start. Show commands, output, log messages and errors in time order.
Include subscripts and error handlers. Identify the source console for
each command and its output.

For an active run, show new output after the saved history. Do not
repeat commands or display the same output twice. For a completed run,
use the saved history. If the API omitted output between requests,
mark the gap in the history.

Script format
-------------

Save the script as a UTF-8 text file with the extension ``.paw``.
Start each instruction on a separate line. Use lowercase letters for Wizard
keywords. Use blank lines and indentation to make the script easy to read.
Outside multiline commands, the engine ignores indentation, blank lines
and lines that start with ``#`` after any initial spaces.

Put the optional ``ask`` and ``require`` instructions before the first step.
Include at least one command or subscript call. Before execution, check
the syntax. Report the file name and line number for each syntax error.

Inputs and entry criteria
-------------------------

``ask app Enter the expected web app name.``
   Use ``app`` as the input name. The rest of the line is the prompt.
   If the input already has a value, use it without a prompt.
   Otherwise, ask the user for a nonempty value. If the user cancels,
   stop the entire run.

``require app {{app}}``
   Compare the input value with the name of the selected web app.
   The names must match exactly. You can also specify a fixed name,
   for example, ``require app example.pythonanywhere.com``.

``require console bash``
   Check that a Bash console is available on the selected server.
   Use a separate line for each necessary console type. Use the current
   selection if available. Otherwise, let the user select a console
   if more than one console has the same type.

Keep the same server and app throughout the run. Get all input values
before you check the entry criteria. Check every criterion each time
a script starts. If a check fails, report the cause and run no steps
in that script. A failed check in a subscript causes the call to fail.

Use ``{{name}}`` for an input, a captured value or a loop variable.
Reject unknown names. In commands, put the reference outside quotation marks.
The engine supplies the quotation marks for the target language.
For example, ``python print({{app}})`` prints the app name.

Commands and subscripts
-----------------------

Start each command with the console type. For a single line, put the
command after the type. Use the syntax of the target console. Do not put quotation
marks around the entire command.

* ``bash pwd`` shows the current directory.
* ``python print(2 + 3)`` prints the result of the calculation.
* ``postgresql SELECT current_database();`` shows the database name.

Run the steps in order. Wait for each command to finish before the next
step. Do not open a new console for each command. Reuse the selected
session for each console type, even after a command of another type.

For example, both Bash commands use the same session. The last command
shows the home directory because the first command changed the directory.

.. code-block:: text

   bash cd ~
   python print(2 + 3)
   bash pwd

Multiline console commands
~~~~~~~~~~~~~~~~~~~~~~~~~~

Use a block to send several lines as one command. Put ``<<`` and a marker
after the console type. Repeat the marker alone on a line to end the block.
Use this format with ``python``, ``django``, ``bash`` or ``postgresql``.

In this example, the Python console runs the loop. The Wizard waits for
the entire block to finish. It then saves both output lines in ``names``.

.. code-block:: text

   python <<PY
   for name in ["portal", "reports"]:
       if name:
           print(name.upper())
   PY
   capture names
   log Checked {{names}}

You can put a console block inside a Wizard loop. Here the Wizard selects
each app. Bash runs the inner loop for that app.

.. code-block:: text

   for app in ["portal", "reports"]
       bash <<SHELL
       for check in files settings; do
           echo {{app}} "$check"
       done
       SHELL
   end

Use a marker that starts with a letter and contains only letters, digits
or underscores. Choose a marker that does not occur alone in the command.
Match the case and indentation of the opening instruction on the closing
line. Reject an empty block or a missing end marker before execution.

Remove the opening instruction's indentation from each nonblank line.
Reject a nonblank line that lacks this prefix. Keep all remaining spaces,
tabs, blank lines and comments. Apply the usual input substitutions.
Treat all other text, including ``end``, as console input. Do not send
the opening instruction or the closing marker.

Run the block in the current console session. Use the input format that
the console requires to complete the command. For example, a Python
interactive loop can require a final blank line. Preserve the session's
variables for later commands. Record the whole command and its response
as one audit step. Apply ``capture`` or ``on error`` to that step.

File upload and app reload
--------------------------

Use ``upload`` to copy one local file to the selected server. Use
``reload`` to reload the selected web app. These steps use the
`PythonAnywhere API <https://help.pythonanywhere.com/pages/API>`_.
They do not require a console.

.. code-block:: text

   require app example.pythonanywhere.com

   upload "src/views.py" to "/home/example/mysite/views.py"
   reload

Put both paths in double quotation marks. The first path identifies
the local file. Resolve a relative path from the directory of the
script that contains the instruction. The second path must be an
absolute server path that includes the file name.

.. warning::

   The upload replaces any existing file at the destination.
   The server creates missing directories.

Wait for the upload to finish before the next step. If the upload fails,
apply the usual error rules. In this example, the script stops before
``reload`` if the upload fails.

Use ``reload`` without arguments. If no app is selected, fail the step.
Wait for the server response before continuing. An upload alone does
not trigger a reload.

Record each operation and its result in the audit trail and run history.
For an upload, record both paths. Omit the file contents. For a reload,
record the app domain. Neither operation produces console output for
``capture``.

Subscript console selection
~~~~~~~~~~~~~~~~~~~~~~~~~~~

Use ``call database.paw`` to run a subscript. Find the file relative to
the directory of the calling script. Pass input values by name.
Reject a call to a script that is already active. When the subscript
succeeds, continue with the next step in the calling script.

By default, a subscript uses the same console sessions as its caller.
To select a specific session, add ``on``, the console type and the server
console ID to the call. For example, if the server lists PostgreSQL
console 42, use this instruction to run the database check there.

.. code-block:: text

   call database.paw on postgresql 42

Before the subscript starts, check that console 42 is available on the
selected server and has the specified type. If either check fails, fail
the call. Do not open a new console or select a different one.

All PostgreSQL commands in this call use console 42. Other console types
keep their current selections. Nested calls inherit these selections
unless they specify another console. When the call ends, restore the
caller's selections, even after an error. Changes to the session itself
remain in effect.

Django shell
------------

Use ``django`` to run Python code in the Django shell for the selected
web app. Use ``require console django`` to check that the shell is ready
and uses the settings for that app. If the check fails, stop the script.

This example shows the labels of the installed Django apps.

.. code-block:: text

   require console django

   django from django.apps import apps
   django print([app.label for app in apps.get_app_configs()])

Use the same shell for both commands so that the import stays available.
Record each command and its response in the audit trail.

Audit messages
--------------

Use ``log`` to add a message to the audit trail. Put ``capture`` immediately
after a console command to copy its response into a script variable.
Use the variable in later commands or log messages, even after you
switch consoles. The Wizard
processes both instructions locally. It sends neither instruction to the
server.

The engine always collects output for the console display and the audit
trail. The ``capture`` instruction only reads the preceding response.
It does not remove, change or hide any output. Any text extraction
applies only to the variable.

This example uses the same value in a Python command and a log message.

.. code-block:: text

   require console bash
   require console python

   bash pwd
   capture directory
   python print({{directory}})
   log Bash directory {{directory}}

This example records the working directory and the Python version in
one message.

.. code-block:: text

   require console bash
   require console python

   log Start the environment check.
   bash pwd
   capture directory
   python import platform
   python print("Version", platform.python_version())
   capture version matching ^Version ([0-9.]+)$
   log Directory {{directory}}, Python {{version}}

``capture directory``
   Save the response to the preceding command as ``directory``.
   Use only the response for that command and console. Exclude the
   command echo, the console prompt and any overlap with earlier output.
   Remove initial and final whitespace. Keep the original audit record.

``capture version matching ^Version ([0-9.]+)$``
   Use a Python regular expression with one capture group. Search each
   response line in order. Save the text in the group from the first
   match. For example, save ``3.12.4`` from ``Version 3.12.4``.

If the response is incomplete or the pattern has no match, the capture
step fails. The same applies if the command failed or the value is empty.
Use an ``on error`` block after ``capture`` to handle a capture failure.
The Wizard does not prompt for a missing capture value.

The saved value stays available in the current script when the console
changes. A subscript can read the caller's values. A capture in a
subscript changes only the local value.

``log Directory {{directory}}, Python {{version}}``
   Replace each reference with its text value. Do not add the quotation
   marks that console commands require. Write one message record with
   the script file, line number, server and app. Include the source
   console ID and command record for each captured value. If a value
   is unavailable, fail the step before writing the message.

Conditions and loops (proposal)
-------------------------------

Use ``if`` to select steps. Use ``repeat`` to set the maximum number of
iterations. This example checks for a file in the current Bash directory.
It stops the checks when the file exists. Otherwise, it waits two seconds
between checks and records the result after the third check.

.. code-block:: text

   require console bash

   repeat 3
       bash if test -f ready.txt; then echo ready; else echo waiting; fi
       capture status
       if {{status}} == "ready"
           break
       end
       if {{attempt}} != "3"
           bash sleep 2
       end
   end

   if {{status}} == "ready"
       log File found on check {{attempt}}.
   else
       log File absent after three checks.
   end

Conditions
~~~~~~~~~~

Use ``==`` for equal text and ``!=`` for unequal text. Compare two
references or a reference and a string in double quotation marks.
The comparison is case-sensitive. An undefined reference causes a step
failure. The Wizard evaluates the condition locally.

If the condition is true, run the steps after ``if``. Otherwise, run the
steps after ``else``, if present. Close each block with ``end``.

Loops
~~~~~

Put a positive integer after ``repeat``. Close the loop with ``end``.
The read-only value ``{{attempt}}`` gives the current iteration number
as text, starting at ``1``. After the loop, it retains the last number
until the next loop starts. Use one loop at a time in each script.

Use ``break`` only inside a ``repeat`` or ``for`` loop.
It transfers control to the first step
after the loop. A new capture replaces the previous value of the same
name. The last value remains available after the loop.

Reuse the same console sessions across iterations. Record each command
and response separately. A failed step follows the usual error rules.
The loop does not automatically retry a failed step.

For loops
~~~~~~~~~

Use ``for`` to run steps once for each item in a collection. For example,
check each package in a list. Use the variable name after ``for`` and
put the name in double braces when you use its value.

.. code-block:: text

   require console bash

   for package in ["Django", "requests", "click"]
       log Check package {{package}}.
       bash python -m pip show {{package}}
   end

Use square brackets for a list. Put each text item in double quotation
marks. Separate items with commas. Use ``[]`` for an empty list.

To process a console response, use ``lines(name)`` with the name of a
captured value. This example records each command path separately.

.. code-block:: text

   require console bash

   bash command -v python3 pip
   capture paths
   for path in lines(paths)
       log Command path {{path}}
   end

The Wizard reads the collection once before the loop starts.
``lines(paths)`` splits the saved text at line breaks and skips
blank lines. It does not send another command. The usual capture rules
apply if the response is empty or incomplete.

Process the items in order. Process duplicate items separately.
If the collection is empty, skip the loop. The loop variable is available
only inside the loop. When the loop ends, restore any previous value
with the same name. Use ``break`` to stop before the last item.

Errors and audit records
------------------------

A missing console, a command error or an unknown result causes a step
to fail. To specify automatic actions for a failure, put ``on error``
immediately after the step. Write the recovery steps below
it. Put ``end`` on a separate line after the last recovery step.

If the step succeeds, skip the error block. If the step fails, run the
recovery steps in order. Stop at the first recovery failure. Report the
original failure and stop the current script, even if recovery succeeds.
Without an error block, report the failure and stop the script immediately.

Assign a unique ID to each run. Use that ID for all records in the run.
Save each new portion of output as it arrives, before the command ends.
Record every command in the audit trail before transmission. Include
commands from subscripts and error handlers. Record the file name, line
number, server and app. Include the console ID for console commands.
Add the response and result to the same record. Identify incomplete
responses and unknown results.

In the audit trail, select the installation and app. Expand a run to
see each subscript call, command and log message. Select a command to
see its response. Open the console to review the recorded output.

Show the username, reason and supplied parameters for the run. Mask
secret values before storage. Show the start time, duration and result
for the run, each subscript call and each command.
