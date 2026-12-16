Call a subscript
================

Save these two files in the same library folder. Run ``check.paw``.
The main script waits for the subscript to finish before it continues.

**check.paw**

.. code-block:: python

   shell = Console("bash")
   shell.run("pwd")
   call("version.paw", console=shell, parameters={"label": "Before update"})
   log("Version check complete")

**version.paw**

.. code-block:: python

   label = input("Report label", name="label")
   shell = Console("bash")
   version = shell.run("python --version")
   log(f"{label} uses {version}")

The subscript gets the value ``Before update`` from the caller. The Wizard
does not ask for it again. The two commands use the same Bash console.
The audit trail shows the subscript under the main script.

Use a quoted path relative to the calling file, for example
``call("checks/version.paw")``. The Wizard checks the files before the run.
A script cannot call itself directly or through another script.

Select a console for one call
-----------------------------

By default, the subscript uses the console selections of the caller.
To use a different Bash console for one call, replace ``12345`` with its ID.

.. code-block:: python

   other = Console("bash", id=12345)
   call("version.paw", console=other, parameters={"label": "Second console"})

This selection applies to the subscript and its nested calls. It does
not change the default console of the caller. Changes to the remote
session, such as a new working directory, stay in that session.

Each script has its own variables. Use a dictionary of string values
for ``parameters``. A successful call returns ``None``. A failed call can
raise ``WizardError``.
