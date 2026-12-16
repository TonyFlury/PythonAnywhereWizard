Stop a script and use other commands
====================================

Stop a script
-------------

Use ``abort()`` to stop the entire run. Use ``abort(message)`` to give a
reason. The Wizard shows the reason and records it in the audit trail.
It marks the active script and each calling script as ``aborted``.

.. code-block:: python

   shell = Console("bash")
   result = shell.run("python manage.py check", check=False)

   # Keep the current app active if the Django check fails.
   if result.error_status:
       abort("The Django check failed. Review the command output.")
   reload()

After an abort, the Wizard skips all remaining steps. This includes
``except WizardError`` and ``finally`` blocks in the script and its callers.
An abort does not undo completed commands or file transfers.

Check a condition before the first command
------------------------------------------

Use ``require()`` to stop a script before its first operation. For example,
this script can reload only the app named ``Portal``.

.. code-block:: python

   require(app == "Portal", "Select Portal before you reload.")
   reload()

``require(condition, message)``
   Check a Boolean condition. If it is false, stop this invocation before
   its first command and report the message. Use a string for the message.
   Put entry checks at the start of the script, after any necessary inputs.
   Only inputs, local calculations and other entry checks can precede them.
   Check the same rules for each subscript. A failed entry check cannot
   be caught inside the rejected script.

To stop after a command failure, keep the default ``check=True``.
If you handle the failure, use ``raise``
in the handler to report it again. An unhandled failure stops the run.

.. code-block:: python

   shell = Console("bash")
   try:
       shell.run("python manage.py check")

   # Stop before the reload if the Django check fails.
   except WizardError as error:
       log(f"Check failed for {app}. {error}")
       raise
   reload()

Write a message, upload a file or reload the app
------------------------------------------------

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

For example, put ``banner.txt`` beside the script. Change the destination
to the correct path for your account. Check the path before you run
the script. The upload can replace a file.

.. code-block:: python

   upload("banner.txt", "/home/example/portal/banner.txt")
   log(f"Uploaded the banner for {app}")
   reload()

Download a file
---------------

Use ``download(remote_path, local_path)`` to copy a file from the server.
Give the absolute server path first. A relative local path starts in
the folder of the script that calls ``download()``. The local folder
must exist.

.. code-block:: python

   download("/home/example/portal/banner.txt", "backup.txt")

By default, the download fails if the local file exists. To replace
the file after a complete download, use ``overwrite=True``.

.. code-block:: python

   download("/home/example/portal/banner.txt", "backup.txt", overwrite=True)

If the transfer fails, the previous local file stays unchanged.
The server file stays unchanged. The function returns ``None`` on success.
Use ``except WizardError`` to handle a failed download. The audit trail
records both paths and the result. It does not store the file contents.

Handle errors
-------------

By default, a known command, API or subscript failure raises ``WizardError``.
A handler can recover or report the failure again. An unhandled failure
stops the script. Run ``finally`` after normal completion or a known
failure. Cancellation and unknown results stop all subsequent script
actions, including cleanup commands.
