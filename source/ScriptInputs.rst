Ask for input
=============

Use ``input()`` to get text from the operator. Put requests for initial
values at the start of the script. Check the values before you send commands.

.. code-block:: python

   expected = input("Expected app name", name="target", default=app)
   require(expected == app, "Select the correct app.")
   log(f"Confirmed {app}")

If the operator selects **Cancel**, the run stops. If the names differ,
the Wizard reports the message and stops this script before the log entry.

``input(prompt, *, name=None, default=None, secret=False)``
   Return a nonempty string. If a named parameter has a nonempty value,
   return that value. Otherwise, open a modal dialog for this run. Show
   the target and prompt. Use the default as editable text. Save the
   answer under the supplied name for later calls in this invocation.
   Without a name, always prompt. Mask secret input and omit the value
   from audit records. Cancel stops the entire run. If a prompt is
   necessary and no UI is available, fail the run.

Use ``secret=True`` to mask the answer. Do not put secrets in commands
or log messages. A formatted string does not quote text for Bash, Python
or SQL. Do not put untrusted input directly in a command.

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

The Wizard lists up to 100 releases from the configured public repository.
The operator selects a release by name and tag. The Wizard shows the repository, tag
and commit ID before confirmation. It records these values in the audit trail. Use the confirmed commit even if the tag changes later.

Put ``select_release()`` at the start of the main script. The function returns a read-only object
with three string attributes, ``repository``, ``tag`` and ``commit``.
The commit must be a verified full hexadecimal commit ID. Later calls
in this run, including calls from subscripts, return the same selection
without another prompt.

If the repository is missing, no releases are available or the Wizard
cannot resolve the tag, report the cause and stop. Cancellation stops
the run. Never select another release automatically.
