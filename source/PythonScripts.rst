Open a console and send commands
================================

Use ``Console()`` to select a console. Use ``run()`` to send a command.
This script shows the working directory and the Python version.

.. code-block:: python

   shell = Console("bash")
   shell.run("pwd")
   shell.run("python --version")

Both commands use the same Bash session. The Wizard waits for each
command to finish. You can keep the console window closed.

Run your first script
---------------------

#. Select **Scripts** > **Create script**. Enter a name such as ``check.paw``.
#. Copy the example into the editor. Select **Check syntax**. Correct
   any errors. Select **Save script**.
#. Select **Execute script** in the app menu. Select the saved script.
   Check the target, enter a reason and confirm the run.
#. Select a console if the Wizard asks. Open **Audit trail** for the app
   to see the commands and their output.

Only run scripts from trusted sources. Commands use the permissions of
the remote account.

Use ``shell.run(command, check=True)`` to send one command as a string.
The next page explains how to check the result.

Choose a console type
---------------------

``Console(kind, *, id=None)``
   Return a handle for ``"bash"``, ``"python"``, ``"django"`` or
   ``"postgresql"``. Use the confirmed installation, app and profile.
   An explicit ID selects an existing compatible console. Otherwise,
   select a session when the Wizard asks. You can create a Bash,
   Python or Django console during selection. Use an existing signed-in
   PostgreSQL console. The Wizard checks the profile and reuses the
   selected session. A failed check stops the command.

For example, use a Python console to run Python code. Put the command
inside the parentheses after ``run``.

.. code-block:: python

   python = Console("python")
   python.run("print(2 + 3)")

Send a multiline command
------------------------

Use three quotation marks at each end. Keep the indentation that the
remote interpreter requires. The Wizard sends the block as one command.

.. code-block:: python

   python = Console("python")
   python.run("""for number in range(3):
       print(number)
   """)

The Python console prints 0, 1 and 2 on separate lines. The next page
shows how to use output in your script.
