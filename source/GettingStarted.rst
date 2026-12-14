Getting Started
===============

Create the configuration file
-----------------------------

The current command-line application reads one INI file. By default,
it looks for ``pyAnyWizard.cfg`` in the directory where you start the
application. To use a different file, specify its path with ``--config``
or ``-c``.

Copy this example into a text file. Replace the example username and
token with your PythonAnywhere account details. Use the section names
exactly as shown. Do not put quotation marks around the values.

.. code-block:: ini

   [PythonAnywhere]
   username = example
   token = REPLACE_WITH_YOUR_API_TOKEN
   host = www.pythonanywhere.com

   [GitHub]

Keep the file private. Do not add a file that contains a real API
token to version control.

Required settings
-----------------

The ``[PythonAnywhere]`` section must contain all three settings.

``username``
   Enter your PythonAnywhere account name.

``token``
   Enter your PythonAnywhere API token. Do not include the word
   ``Token``. The application adds it to the request header.

``host``
   Use ``www.pythonanywhere.com`` for a US account or
   ``eu.pythonanywhere.com`` for an EU account. Omit ``https://``,
   the API path and the final slash. See the
   `PythonAnywhere API guide <https://help.pythonanywhere.com/pages/API>`_.

The ``[GitHub]`` section must be present. Leave it empty. The current
application checks the section name but does not read any GitHub settings.

Optional console selection
--------------------------

To select consoles by app name, add this line to ``[PythonAnywhere]``
before the ``[GitHub]`` section.

.. code-block:: ini

   apps = LiveTest, Staging

Separate names with commas. The application removes spaces around each
name. It looks for each name anywhere in the console name. The search
is case-sensitive. For example, ``LiveTest`` matches ``LiveTest Bash``.
This setting does not filter the list of web apps.

To search console names directly, omit ``apps``. Do not leave the value
empty or add a final comma. An empty name matches every console.

Start the application
---------------------

.. warning::

   The current prototype lists web apps and console matches. It then
   tries to send ``pwd`` and ``ls`` to a console. It can continue after
   a failed connection check.

The prototype uses the fixed search text ``LiveTest``. If you specify
``apps``, the prototype looks for this text in the matched app names.
Otherwise, it looks for this text in the console names. Make sure that
exactly one match identifies the intended Bash console. Multiple matches
cause an error. With no match, the prototype still attempts to send
commands with ``None`` as the console ID.

For example, run this command from the project root to use a file
outside the project directory.

.. code-block:: console

   $ python3 pyAnyWizard/pyAnyWizard.py --config ~/pyAnyWizard.cfg

Test file downloads during writes
---------------------------------

Run the probe on your computer from the project root. Omit ``-c`` to use
``pyAnyWizard.cfg`` in the current directory.

.. code-block:: console

   $ python3 pyAnyWizard/check_file_range.py -c ~/pyAnyWizard.cfg

#. Copy the command that the probe prints into a PythonAnywhere Bash
   console for the configured account. Start the command.
#. Wait for ``Writer ready``. Press Enter in the local probe.
#. Read the result. The probe checks three file sizes and the actual
   bytes in the response.

The remote command creates two temporary files in your home directory.
It closes a 1024-byte control file and adds one line each second to the
other file. Compare the sizes in the Bash console with the download
sizes. The exit code applies to the open file. The command removes both files after
two minutes. To stop it earlier, press Ctrl+C in the remote console
after the probe finishes.

* Exit code 0 means the server returned the requested bytes (HTTP 206).
* Exit code 1 means the server returned the entire file (HTTP 200).
* Exit code 2 means the probe could not verify the result.

GitHub repository for an installation (proposed)
------------------------------------------------

In the configuration file for one installation, use the existing
``[GitHub]`` section to identify its repository. Enter the owner and
repository name separated by a slash.

.. code-block:: ini

   [GitHub]
   repository = acme/customer-portal

All apps in this installation use this repository for release selection.
The operator selects a release for each deployment. See :doc:`PythonScripts`
for an example. The current command-line application ignores this setting.

App profiles (proposed)
-----------------------

The current command-line application does not read app profiles.
This example shows the proposed settings for two apps on one
installation. Each section name identifies the installation, app
and profile, in that order.

.. code-block:: ini

   [app:production:portal:main]
   local_directory = /home/tony/projects/portal
   remote_directory = /home/example/portal
   virtualenv = /home/example/.virtualenvs/portal
   django_settings_module = portal.settings.production

   [app:production:portal:upgrade]
   local_directory = /home/tony/projects/portal-upgrade
   remote_directory = /home/example/portal-upgrade
   virtualenv = /home/example/.virtualenvs/portal-upgrade
   django_settings_module = portal.settings.upgrade

   [app:production:reports:main]
   local_directory = /home/tony/projects/reports
   remote_directory = /home/example/reports
   virtualenv = /home/example/.virtualenvs/reports

Select a default profile in **App settings**. Use the local directory
to select files on your computer. The remote directory and virtual
environment are paths on PythonAnywhere.

For example, select the **upgrade** profile for **portal** to open
a Bash console in ``/home/example/portal-upgrade``. The Wizard activates
the ``portal-upgrade`` environment. A Django shell uses that environment
and the ``portal.settings.upgrade`` module. The selection does not change
the environment of an open console or the deployed web app.
