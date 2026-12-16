Desktop user guide
==================

The screenshots show the Qt desktop with sample accounts. The desktop
can read server information, send console commands and display audit
records. You can also run saved scripts. See :doc:`GettingStarted` for the launch command.

Current desktop
-----------------------------------

Most buttons show only an icon. Move the pointer over a button to see
its title. This guide uses that title in the instructions. To get more
help, move the focus to the button and press **F1**. For a disabled
button, select **What's this?** on the toolbar and then select the button.
Dialog choices and session history headings keep their labels.

.. figure:: images/setup.png
   :alt: Select the two storage folders at first start.

   Select the two storage folders at first start.

.. figure:: images/recovery.png
   :alt: Locate an existing database after a storage error.

   Locate an existing database after a storage error.

.. figure:: images/workspace.png
   :alt: Use the installation tree and the toolbar to open windows.

   Use the installation tree and the toolbar to open windows.

Use the vertical toolbar at the left edge to select **Installations**
or **Scripts**. The selected icon shows which view is open.
**Installations** shows the installation and app tree. Right-click an
installation or app to see its actions.

.. figure:: images/app-menu.png
   :alt: App context menu with script, audit and console actions.

   Right-click an app to see the available actions.

File menu
~~~~~~~~~

.. figure:: images/file-menu.png
   :alt: The File menu with Add installation, Add app and Settings.

   Select an account action or change the Wizard settings.

Select **File** > **Add installation** to save a new account and its
apps. To add an app to an existing installation, select **File** >
**Add app**. The initial selection follows the installation tree.
Check the installation and enter a unique app name or domain.
Select **Add app**. If the name already exists, check the installation
or enter a different name. **Cancel** closes the dialog without changes.

.. figure:: images/add-app.png
   :alt: Add the Orders app to Production.

   Register an app on this computer.

The Wizard saves the app in ``profiles.json`` in the configuration
folder. It does not create a web app on PythonAnywhere. To set the
working directory or virtual environment, right-click the new app
and select **App settings**.

Settings
~~~~~~~~

Select **File** > **Settings**. The dialog shows the saved choices.
Select **Save** to apply the changes. **Cancel** and the window close
button discard the changes.

.. figure:: images/browser-settings.png
   :alt: Settings with colours, browser permission and two local folders.

   Select Reset browser permission to clear a saved answer when you save.

* **UI colours** changes the colours of the windows and controls.
  Select Teal (the default), Blue, Plum, Forest or Slate.
* **Console browser** shows the current choice. Select **Reset browser
  permission** to clear the saved answer for all installations.
  If the Wizard already asks each time, the checkbox is disabled.
* **Configuration files** specifies the private folder for installation
  files, app profiles and the script library.
* **SQLite databases** specifies the private folder that contains the
  existing ``audit.sqlite`` file.

Colours and browser permission change when you save. To change either
folder, enter an absolute path or select **Browse**. Use existing
folders on a local disk. If a check fails, correct the path or check
access to the folder and the database. The Wizard does not move files
or create a replacement database. Restart the Wizard to use new paths.
Until then, it continues to use the previous folders.

Scripts menu
~~~~~~~~~~~~

.. figure:: images/scripts-menu.png
   :alt: The Scripts menu with Create script, Import, Export and New folder.

   Create a script, import a script or export a copy.

Select **Scripts** > **Create script** to open a blank editor.
Enter a file name with the ``.paw`` extension. Enter the script and
select **Save script** to check the syntax and save it in the library.
Each new editor keeps its own changes. The Wizard creates no file
until you save the script.

Select **Scripts** > **Import**. Select a UTF-8 ``.paw`` file.
**Cancel** leaves the workspace unchanged. If the editor shows a read
error, check the file and its encoding. Review the script and select
**Save script** to add it to the library. The import does not run it.

Select **Scripts** > **Export**. Select **Library** for a saved file
or **Editor** for the current text, including unsaved changes.
If the list is empty, open an editor or import a script first.

.. figure:: images/export-script.png
   :alt: Select the editor copy of Deploy/Checks/verify.paw for export.

   Check the source before you select a destination.

Select **Choose destination**. Save the copy as a UTF-8 ``.paw`` file.
Use a new name to keep an existing destination file. **Cancel** in
either dialog stops the export. If the write fails, check the folder
permissions or select a different destination. The editor keeps its
unsaved changes. Export does not run the script.

Help menu
~~~~~~~~~

.. figure:: images/help-menu.png
   :alt: The Help menu with Full Help, What's this and About.

   Select the guide, help for a control or application information.

Select **Help** > **Full Help** to request a new tab in your default
browser. The guide and its screenshots are local files. You can read
them offline. If the guide does not open, check the default browser
and the file path in the message.

Select **Help** > **What's this?** and then select a control. Press
**Esc** to cancel. Select **Help** > **About** to check the version
and connection mode. Select **Close** to return to the workspace.

.. figure:: images/about.png
   :alt: About PythonAnywhere Wizard with the version and connection mode.

   Check the current version and mode.

Organise the script library
~~~~~~~~~~~~~~~~~~~~~~~~~~~

Select **Scripts** on the left. The tree shows folders and ``.paw``
files in the local script library. Existing files stay in the root
folder. Expand a folder to see its contents. The Wizard saves the
state of each folder when you close the application.

Double-click a script or select it and press **Enter** to edit it.
Opening a script does not run it. The editor, script selection dialog
and export dialog show the path from the library root. Check this
path when two folders contain a file with the same name.

.. figure:: images/scripts-nav.png
   :alt: The editor shows verify.paw from Deploy/Checks. Maintenance has a second verify.paw.

   Check the folder path in the editor title.

Right-click a folder to add an item to it. Right-click a script to
add an item to the same folder. Right-click an empty area of the tree
to add an item at the root.

.. figure:: images/script-menu.png
   :alt: Script menu with New folder, Create script, Import and Move or rename.

   Select an action for the current location.

To make a folder, select **New folder**. You can also use **Scripts**
> **New folder** on the menu bar. Check the initial path. Enter the
folder name and select **Create folder**. To create more than one level,
use a slash between names, for example ``Deploy/Checks/Database``.

.. figure:: images/script-folder.png
   :alt: Create the Database folder below Deploy and Checks.

   Enter the path from the library root.

Use **Create script** or **Import** to open a new editor for the
selected folder. Check the path before you select **Save script**.
You can enter a path such as ``Deploy/Checks/verify.paw`` directly.
The Wizard creates missing folders when you save. An import copies
one file. It does not import the subscripts that the file uses.

To move or rename an item, right-click it and select **Move or rename**.
Enter the new path. The destination folder must exist. Keep the
``.paw`` extension for a script. Select **Move or rename** to apply
the change. Moving a folder moves all its contents. The Wizard updates
open window paths and keeps unsaved edits. Check subscript references
after the move. The Wizard does not change the script text.

.. figure:: images/script-move.png
   :alt: Rename verify.paw to verify-app.paw in Deploy/Checks.

   Check the destination before you move the item.

**Cancel** closes either path dialog without changes. If the destination
exists, enter a different path. Use a relative path without symbolic
links or parent directory references. If a file is unavailable, check
the library folder and reopen the Scripts view.

Default Django deployment script
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Select **Scripts** on the left. Expand **Django** and open
``deploy.paw``. The Wizard adds the template once to each local
library. It keeps an existing file at that path. If you move or
remove the template, the Wizard does not add it again at startup.

.. figure:: images/django-deploy.png
   :alt: The editor shows Django/deploy.paw with the Git and Django commands and the reload step.

   Review the deployment sequence in the script editor.

Select **Execute script** from the app menu to review the template.
Before you run it, check that the app profile selects the
virtual environment and the directory that contains ``manage.py``.
The current Git branch must be a clean checkout of ``master``.

The template uses one Bash console. It requests a fast-forward pull
from ``origin/master``. It then requests database migration and static
file collection without prompts. The last step requests a reload of
the selected web app. A command failure stops the sequence. The script
does not reverse completed steps.

Browse remote files
~~~~~~~~~~~~~~~~~~~

Right-click an installation or app and select **File explorer**.
Each explorer opens in a separate dock. Check the target in the title.
The explorer reads files and folders. It does not change them on the server.

.. figure:: images/file-explorer.png
   :alt: File explorer for the Portal app with folders, files and a README preview.

   Select a file to preview its text or download a local copy.

An installation starts in the account home directory. An app uses
**Remote directory** from the default profile. If the field is empty,
the Wizard uses the working directory or source directory from the
server app record. If neither is available, set **Remote directory**
in **App settings** and reopen the explorer.

* Double-click a folder or select it and press **Enter**. Select **Up**
  to go to the parent folder. **Root** returns to the starting folder.
* Enter an absolute folder path within the starting folder. Press
  **Enter** or select **Refresh** to read it. If the request fails,
  check the path, account permissions and connection.
* Type part of a name in **Filter files and folders**. The filter applies
  to the current folder. Clear the field to show all available names.
* Select **Preview** or double-click a file to read the first 64 KiB
  as UTF-8 text. Use **Download…** for binary files or the complete file.
* Select **Download…** and choose a local file. Confirm replacement
  only if you can discard the old local copy. **Cancel** stops the
  request before the transfer starts. Check free space and write
  permissions if a download fails.

The server returns up to 1,000 paths per request, including subfolders.
If the list is incomplete, open a subfolder or enter its path directly.

Close the dock to remove the explorer. A download that has started can
finish after you close the dock. The Wizard restores the folder and name
filter of each open explorer at startup. It does not reopen a preview
or repeat a download. Restart online to use the explorer in a saved
offline workspace.

.. figure:: images/installation.png
   :alt: Enter a new account in the installation dialog.

   Enter a new account in the installation dialog.

.. figure:: images/installation-view.png
   :alt: Review an account and its repository.

   Review an account and its repository.

.. figure:: images/app-settings-view.png
   :alt: Set the local and remote paths for an app profile.

   Set the local and remote paths for an app profile.

.. figure:: images/scripts-picker.png
   :alt: Select a script to review.

   Select a script to review.

.. figure:: images/console-picker.png
   :alt: Select an existing console.

   Select an existing console.

.. figure:: images/audit-trail-picker.png
   :alt: Select the scope of the audit trail.

   Select the scope of the audit trail.

Review the audit trail
~~~~~~~~~~~~~~~~~~~~~~

Select **Audit trail** on the toolbar. Select an installation and
**All applications** to see each app. To compare installations,
select **All installations**. This option is available if you have
more than one installation. Select **Open window**. To leave the
workspace unchanged, select **Cancel**.

You can also right-click an installation or an app and select
**Audit trail**. The tree omits the installation level if the view
contains only one installation. It omits the app level if only one
app applies. An app with no records has no child entries.

.. figure:: images/audit-apps.png
   :alt: Portal and Reports in one installation. Portal shows script runs and Bash sessions.

   Review the script runs and console sessions for each app.

Expand **Scripts** to see the latest run first. Expand a run to see
its commands and subscripts in execution order. Expand a console type
to see the sessions in order of start time, with the latest first.
Select a record to read its details and output. The Wizard saves the
expanded branches separately for each window.

The **Create console** entry shows the request and its result together.
Select the entry to see who made the request and when the Wizard sent
it and received confirmation. This view also applies to saved records.
If the status is **Unconfirmed**, check the server console list before
you try again. The server can create a console even if the Wizard does
not receive the response.

.. figure:: images/audit-creation.png
   :alt: One Create console entry with the request and confirmation times below it.

   Review the creation of console 42.

Each **Terminate console** entry shows one request and its result.
Select it to see the operator and both times. **Terminated** means
the console is closed. **Failed** means the console was still active
when the Wizard checked it. If the status is **Uncertain** or
**Unconfirmed**, check the server before you try again.

.. figure:: images/audit-termination.png
   :alt: A single termination entry with the request and confirmation times for console 42.

   Review a termination request and its result.

For older sessions, the start time can be the time of the first
recorded command. **Unknown** identifies sessions for which the
Wizard cannot find the console type. Close the window and open it
again to include new records.

Arrange the workspace
~~~~~~~~~~~~~~~~~~~~~

Select the active icon again or select the left arrow to collapse
the panel. The vertical toolbar stays visible. Select either icon to
open that view. Select the right arrow to restore the last view.
You can also select **Layout** > **Show left panel**.

The panel extends from the main toolbar to the status bar. Windows at
the top and bottom stay to its right. The Wizard saves the selected
view, panel width, visibility and tree expansion when you exit.

.. figure:: images/navigation-anchor.png
   :alt: The installation tree extends from the toolbar to the status bar.

   The top and bottom windows share the space to the right of the tree.

.. figure:: images/collapsed.png
   :alt: The collapsed panel shows the two navigation icons and a right arrow.

   Select an icon to open the panel.

Select **Layout** on the toolbar to arrange the open windows. Close
the menu without a selection to keep the current arrangement. A layout
changes the position and size of windows. It keeps the same consoles,
targets, editor contents and audit records.

.. figure:: images/layout-menu.png
   :alt: Layout menu with four window arrangements and Show left panel.

   Open the required windows to enable an arrangement.

**Tiled** puts all open windows in a grid. Use it to compare windows
side by side. This also separates windows that shared a tab group.

.. figure:: images/tiled.png
   :alt: A script editor, an audit trail and two consoles in a grid.

   Each window has its own area.

**Cascade** floats the windows over the workspace. Each window starts
to the left of and below the previous window. Select a visible part
of a window to bring it to the front. Select **Tiled** to dock all
windows again.

.. figure:: images/cascade-screen.png
   :alt: Four floating windows in a stack from the upper right to the lower left.

   Use the exposed edges to select a window.

**Audit on right** puts audit trails in the right column and all other
windows in the left column. Open an audit trail and at least one other
type of window to use this layout.

.. figure:: images/audit-right.png
   :alt: An audit trail beside the editor and two console windows.

   Keep the audit trail visible while you work.

**Consoles below** puts consoles side by side below the other windows.
Open a console and at least one other type of window to use this layout.

.. figure:: images/consoles-below.png
   :alt: Two consoles below a script editor and an audit trail.

   Monitor the consoles while you review the script and audit trail.

.. figure:: images/docks.png
   :alt: View an audit record and a script side by side.

   View an audit record and a script side by side.

.. figure:: images/editor.png
   :alt: Floating script editor with a question mark beside Save script.

   Select the question mark to open the scripting language guide.

.. figure:: images/embedded-console.png
   :alt: A public Python shell in a console dock with a command field below it.

   This example uses the public Python shell. Enter a command in the lower field.

Create a console
~~~~~~~~~~~~~~~~

Right-click an app. Select **Open console** and **New console…**.
You can also select **Console** on the toolbar. Select the installation,
app and **New console…**. Select **Open window**. You need an online
connection. You can create a console when the list is empty.

.. figure:: images/new-console.png
   :alt: New console dialog for the Portal app with Bash selected.

   Check the installation, app and default profile before creation.

To change the profile, select **Cancel** and open **App settings**.
Select a console type. Enter an optional **Friendly name** to identify
the console in the Wizard. The Wizard saves this name locally.

* **Bash** is the default. The Wizard activates the virtual environment
  from the profile if you specified one.
* **Python 3** starts the Python interpreter.
* **Django shell** starts the Python shell for the project. Set the
  remote directory to the folder that contains manage.py.
* **PostgreSQL** requires database access on the account. Use the host,
  port, database name and user from the server database settings.

.. figure:: images/new-postgres.png
   :alt: PostgreSQL connection fields in the New console dialog.

   Enter the database connection details. Keep passwords out of the Wizard.

Select **Create console** to confirm. **Cancel** closes the dialog
without a request. The Wizard records the request in the audit trail,
updates the list and opens a dock for the new ID. If creation fails,
check the account limits and the list on the website before you try again.

Give permission to open the browser
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

PythonAnywhere creates the console before it starts the process.
To start the process, connect to the console in a browser. The Wizard
asks for permission to open the embedded browser.

.. figure:: images/browser-consent.png
   :alt: Browser permission dialog with Yes, No and a checkbox to save the answer.

   Check the installation, app, console ID and website before you answer.

* Select **Yes** to open the console in the embedded browser.
* Select **No** to keep the browser closed. The console waits for a
  connection. To try again, select **Open PythonAnywhere** in the pane.
* Select **Don’t show this again** before you select **Yes** or **No**
  to save your answer. The Wizard uses this answer for new and
  replacement consoles on all installations, including after a restart.

The checkbox is clear by default. If you close the dialog or press
**Esc**, the browser stays closed. The Wizard does not save an answer.

To change a saved answer, select **File** > **Settings**. Select
**Reset browser permission** and then **Save**. To start a waiting
console after a saved **No**, select **Open PythonAnywhere** and then **Yes**.

Sign in to the selected account in the embedded browser. The API token
does not sign you in to the website. Each installation has a private
browser session. Sign in again after you restart the Wizard. If a
database needs a password, complete that step on the PythonAnywhere
website. Do not put a password in the command field.

The Wizard checks the session after five seconds. If the browser does
not open, select **Open PythonAnywhere** or open the address in the pane.
The Wizard checks the browser connection and setup response automatically
for up to one minute. The pane changes to **Interactive** when the
check succeeds. You can then type a command.

If the automatic checks stop before you sign in, select **Read latest
output** to resume them. The Wizard checks for a delayed response
without sending the setup command again.

The browser shows the actual terminal. You can see setup commands and
a verification code that starts with **PAW:**. These commands check
the directory and the virtual environment. Do not copy or repeat them.

If setup fails, check the message above the terminal. The audit trail
keeps the full setup command and response.

If the Bash check reports a profile error, correct the setting in
**App settings** and create a new console.

Select the app directory
~~~~~~~~~~~~~~~~~~~~~~~~

When you open a console for an app, the Wizard changes to the app
directory before it enables input. Set **Remote directory** in the
default profile under **App settings**. Use an absolute server path.
If this field is empty, the Wizard uses the working directory or source
directory from the server app record. If neither is available, the
console keeps its current directory.

For an existing session, leave the console at its normal prompt.
If the Wizard cannot identify the prompt, return to the prompt and
select **Read latest output**. If another app uses the same console,
open a new console. Restoring the workspace or opening a second view
of the same session does not repeat the directory change.

Activate the Bash virtual environment
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

In **App settings**, set **Virtual environment** to the remote
environment directory. For example, enter /home/example/.virtualenvs/portal.
Save the profile as the default. If the field is empty, the Wizard uses
the virtual environment path from the server app record, if available.

When you open a new or existing Bash console for the app, the Wizard
activates the environment before it enables input. You can leave
**Remote directory** empty. The Wizard reuses a matching active
environment. If a different environment is active, open a new console
for the app. If activation fails, check the path and the bin/activate
file on the server. Correct the profile and reopen the console.

View an existing console
~~~~~~~~~~~~~~~~~~~~~~~~

Open a console from the app menu to see the live browser page.
In offline mode, the Wizard shows only the saved output. When the
Wizard restores a window, it does not open a browser. Select
**Read latest output** to connect again when you are online.

If you cannot connect, check the network. If you reached the request
limit, wait one minute. Then select **Read latest output**. A failed
request or unchanged output does not show that the session ended.

Manage a console
~~~~~~~~~~~~~~~~

Open the console and select **Manage** at the bottom of its pane.
Check the installation, app, console type and ID in the title.
The same remote ID can appear in more than one pane.

.. figure:: images/manage-console.png
   :alt: Manage menu with Rename console and Terminate console.

   Choose the action for this console.

**Rename a console**

Select **Rename console…**. Enter a **Friendly name** of up to 80
characters. Select **Save name**. Clear the field and save it to show
the server name again. Select **Cancel** or close the dialog to keep
the previous name.

.. figure:: images/rename-console.png
   :alt: Rename console dialog with the local name Deployment for Bash console 42.

   Check the console ID before you save the name.

The Wizard saves the name on this computer. It updates all open views,
the console selector and the app menu. The name stays with the console
after a restart or an idle replacement. The server session and earlier
audit records stay unchanged.

**Terminate a console**

Close the pane to leave the remote process running. To stop the process,
connect to the installation and select **Manage** > **Terminate console…**.

.. figure:: images/terminate-console.png
   :alt: Confirmation for Bash console 42 with Cancel as the default action.

   Check the installation, app, name, type and ID before you stop the process.

**Warning.** Termination can interrupt running commands and discard
unsaved work in all views, including the browser. Select **Cancel**
or close the dialog to leave the session unchanged.

Select **Terminate console** to confirm. The Wizard records the request,
stops input in all views and checks the server list. After termination,
the panes show **History — Read only**. The saved output and audit
records remain available. The Wizard does not replace this console.

If the request fails, the Wizard checks the list and the console ID.
If the console still exists, select **Read latest output** to reconnect.
If the status is unknown, check the console on PythonAnywhere before
you try again. The Wizard does not repeat a termination request.

Recover a console
~~~~~~~~~~~~~~~~~

The Wizard checks the console list and the console ID after 15 minutes
without activity. It also checks the session before it sends the first
command after this interval. If the check starts when you press **Enter**,
check the prompt again. Press **Enter** again only if you still want
to send the line.

If the server confirms that an idle console expired, the Wizard requests
one replacement for all open views. A saved window can open without a
live console. Restoring the workspace does not create a remote session.

If the server gives no cause for closure, the Wizard always asks for
confirmation before it creates a replacement. The idle interval and
a missing console ID cannot confirm that the console expired.

If the pane shows **History — Read only**, select **Open PythonAnywhere**
to check the account. To request a new process, select **Replace console**.
If the Wizard has no saved executable, select the console type. Check the
installation, app, profile and old ID. Select **Yes** to continue or
**Cancel** to keep the current view. If the server did not confirm
creation, check the account before you try again.

.. figure:: images/missing-console.png
   :alt: Saved output for console 42 with the replacement and browser controls.

   Check the account before you request a replacement.

The Wizard uses the saved executable, arguments and remote directory.
It applies the saved virtual environment and Django settings where
applicable. The new console has a different ID. The Wizard asks for
browser permission or uses your saved answer. If you give permission,
one browser page starts the session for all panes. Sign in to the correct account.
Select **Open PythonAnywhere** to open the page again.
The Wizard starts automatic checks after five seconds. If the checks
stop after one minute, select **Read latest output** to resume them.

.. figure:: images/replacement.png
   :alt: The replacement console waits for a browser connection.

   Wait for the browser connection before you use the terminal.

Input stays locked until the setup check succeeds. If the check fails,
check the remote directory, environment and console prompt in the browser.
Correct the cause before you repeat the check. The audit trail records
the old and new IDs and the setup command.

When **Live** appears, check the new ID and profile. The new process
does not retain variables, running programs or database transactions.
Check the result of an interrupted command before you repeat it.
The Wizard does not send old commands or saved output to the new session.

.. figure:: images/session-history.png
   :alt: A live prompt below a separate read-only section for console 42.

   Select a history heading to show or hide that session.

Each history heading shows the console ID and the session times in UTC.
If the server did not supply a start time, the Wizard uses the time
when it first opened the pane. Enter text in **Find in history** and
select **Find next**. Select and copy text from the saved display.
The Wizard saves each section's open or closed state with the window.

Enter a command
~~~~~~~~~~~~~~~

When the pane shows **Interactive**, check the console name and ID.
Select the field below the browser. Type one command. Use **Up** and
**Down** to recall commands. Press **Enter** to submit the line.
The Wizard saves the line in the audit trail before it sends the line
to the server. It does not add a recording command to your line.

Do not enter secrets. The audit trail includes the command and the
response. Use commands that return to a prompt without further input.
The Wizard uses the prompt to estimate when the response ends.
Text that looks like a prompt can end the recording too soon.
If the connection fails or the prompt does not return within two
minutes, check the console before you try again. The command can
continue on the server.

The Wizard saves up to 65,536 characters per console in the
``console-cache`` folder beside the audit database. The files contain
terminal output in plain text, including any sensitive data that the
console displayed. Keep this folder private.

Use the scroll bar or mouse wheel to read earlier lines. Resize the
dock to change the display area. For saved output, the Wizard keeps
up to 1,000 earlier lines. It interprets cursor movement,
colour changes and erase commands. If two snapshots have no overlap,
the Wizard resets the screen and reports a gap. Earlier output can be
missing from the first snapshot.

.. figure:: images/statistics-view.png
   :alt: Check the account usage. This example is offline.

   Check the account usage. This example is offline.

.. figure:: images/scheduled-tasks-view.png
   :alt: Review scheduled tasks. This example is offline.

   Review scheduled tasks. This example is offline.

.. figure:: images/log-analyser-view.png
   :alt: Select local log files to check for errors.

   Select local log files to check for errors.

Startup windows (planned workflows)
-----------------------------------

First start
~~~~~~~~~~~

The storage dialog shows two paths. **Configuration files** contains
the installation and app settings. **SQLite databases** contains the
audit trail. Check both paths. Select **Browse** to change a path.
Save the settings to continue. If you cancel, the Wizard stops setup
without saving the incomplete settings. See :doc:`ApplicationSettings`.

Startup checks and recovery
~~~~~~~~~~~~~~~~~~~~~~~~~~~

The Wizard checks access to both directories before it opens the audit
database. If a location is unavailable, select the original directory
again. Check the path before you create a new database.

The Wizard checks the database format before it restores the workspace.
For a supported older format, it makes a backup before the upgrade.
If the upgrade fails, use the database path, failed step and backup path
in the error message to identify the problem. Keep the original file
and backup. Script execution and console input stay disabled until
the checks succeed. See :doc:`AuditTrail`.

Main window
-----------

Select **Installations** on the left. Expand an installation to see
its web apps. The main workspace is empty on the first start. Selecting
a tree item does not open a window or change the target of an open window.

Use the context menu of an app to work on that app. Use the context
menu of an installation to review all its apps or select an app for
an operation. The toolbar lets you select a target independently.

.. list-table:: Toolbar actions
   :header-rows: 1

   * - Action
     - Selection
     - Window
   * - **Scripts**
     - Select an installation, an app and a script.
     - Review the parameters and start a run.
   * - **Audit trail**
     - Select an installation and one app or all its apps.
     - Review the execution tree.
   * - **Console**
     - Select an installation, an app and an available console.
     - View output or enter commands.

Dockable windows
----------------

Check the installation and app in the window title before you act.
Each window keeps its own target. You can open two views of one app or
compare apps on different installations.

* Drag a title bar to the edge of the workspace to dock a window.
* Drag a window next to another window to see both at the same time.
  Drag the divider to change their relative sizes.
* Group windows in tabs to use the same area. Select a tab to show it.
* Drag a window out of the workspace to float it. Move it to another
  monitor if necessary. Drag it back to a docking area to dock it again.
* Close a window to remove it from the workspace. A running script
  continues. Closing a console window leaves the remote session active.

At the next start, the Wizard restores window positions, sizes, targets,
tab groups and active tabs. It restores expanded and collapsed tree
items and history sections. If a target is unavailable, the affected
window identifies it. Other windows remain available. Restoration
never starts a script or sends a console command.

Installation and app settings
-----------------------------

Use **New installation** to enter a name, connection settings and a
GitHub repository. Save the installation to add it to the tree.
Open **App settings** to select a profile. Check the local directory,
remote working directory, virtual environment and Django settings.
See :doc:`GettingStarted` for example profiles.

Script library and editor
-------------------------

Use **Create script** or **Edit** to open the dockable editor.
Select **Script language help** (the question mark beside **Save script**)
to open the language guide in a browser tab. You can use the guide offline.
Select **Next** or **Previous** to move between pages. Select **Script topics**
to go directly to a topic. Select **Full help** for the main contents.
The editor keeps your unsaved changes. If the guide does not open, check
the default browser and the file path in the message.

Select **Check syntax**. If the Wizard finds an error, it shows the line
and column below the script. The editor scrolls to the error and moves
the cursor to that position. Correct the error and select **Check syntax** again.

The editor shows the error name and message from Python. For example,
``IndentationError`` indicates a problem with indentation. The Wizard also
checks its script rules. A statement can be valid in Python and cause
a ``SyntaxError`` in a Wizard script.

.. figure:: images/editor-error.png
   :alt: The cursor is on line 2. The message shows how to call python.run.

   The editor shows how to correct a console command.

For example, use ``python.run("print(1)")`` to send a command to the Python
console. Use ``result = python.run("print(1)")`` to keep the result.

Use **Import** and **Export** to exchange script files. Compare changes
before you replace a file. Saving a script does not run it.
See :doc:`PythonScripts`.

Script execution and confirmation
---------------------------------

Select **Scripts** on the main toolbar or **Execute script** in the
app menu. Select the installation, app and saved script. Select
**Open window**. Check the full library path and the source. Use
**Edit** to change the file. Save changes before you start the run.

.. figure:: images/script-review.png
   :alt: The clock script in the review window with Edit and Run script controls.

   Check the selected script and target.

Select **Run script**. The Wizard checks the saved file and its
subscripts. If the main file changed, review the new text and select
**Run script** again. If a check fails, correct the file or the
subscript path. Only run scripts that you trust.

.. figure:: images/script-reason.png
   :alt: The reason dialog identifies the installation, app and script.

   Enter the reason for this run and select Continue.

Enter the requested input values. The Wizard collects initial input
assignments before confirmation. A later input request can occur
during the run. If a script requests a release, select the tag from
the installation's public GitHub repository.

.. figure:: images/script-input.png
   :alt: The input dialog requests a report name.

   Supply a value for the script.

Check the target, profile, reason, known inputs and source hash.
For a release, also check the repository, tag and commit ID.
Select **Run script** to confirm. **Cancel** is the default. Closing
this dialog cancels the request. Each repeat run needs a new reason
and confirmation. If the initial audit write fails, no command starts.

.. figure:: images/script-confirm.png
   :alt: The confirmation dialog shows the report name, reason and SHA-256 digest.

   Check the details before you confirm the run.

For remote commands, start the Wizard online. Select an idle console
that matches the app profile. For Bash, Python or Django you can also
select a new console. Allow the browser connection and sign in if
necessary. For PostgreSQL, open the console and sign in before the run.
If the check fails, verify the profile or use a new session.

.. figure:: images/script-choice.png
   :alt: Select an existing Bash console or create a new one.

   Select the console for this run. The script reuses the session.

The Wizard can keep the browser page open in the background. If a
sign-in window opens, sign in to the selected account. Open the console
to see the live session. The command field stays locked during the run.
You can close the console dock without stopping the recording.

The browser shows extra commands that mark the start and end of each
response. The Wizard uses these marks to separate script results.
If the connection fails or the end mark does not arrive within two
minutes, the Wizard stops the script. Check the audit trail and the
server before you start another run. The Wizard does not repeat the command.

The lower part of the review window shows progress. You can close the
window during a run. The audit trail continues to collect output.
Wait for the run to finish before you close the Wizard or start another
run. Cancelling an input request stops the remaining steps. It does
not reverse completed steps.

.. figure:: images/script-complete.png
   :alt: The completed clock script shows the local date and UTC timestamp.

   Use the audit ID to find this run again.

You can test local logic, date formatting and audit messages offline.
See :doc:`ScriptGlobals` for the clock example.

Audit trail
-----------

Expand a run to see its subscript calls, commands and log messages.
Select a script or subscript to see its SHA-256 digest. Check the
operator, reason, parameter values, start time, duration and result.
Select a console session to read its commands and responses in order.
The audit tree and transcripts omit automatic console checks. These
checks do not count as commands in an activity. The Wizard keeps the
original records. The audit trail includes commands from the command field.

Select a command to see only that command and its response. The Wizard
uses the same view for earlier records. It shows the submitted command
once. It applies recorded line edits before it checks for a command
echo at the start of the response. It hides a matching echo. The saved data stays
unchanged. If the console type is unknown, the prompt is ``>``.

.. figure:: images/audit-session.png
   :alt: A saved Django session with three commands and their responses.

   Select the session to read the full transcript.

The Wizard groups consecutive commands in the same console session.
It measures the time from the end of one command to the start of
the next. It rounds this interval to the nearest minute. An interval
of more than 15 minutes starts a new activity. A session event or
a missing time also separates commands. A single command stays directly
under the session.

Select **Activity** to read only the commands and responses in that
group. Expand it to select one command. The same rules apply to older
records. The Wizard keeps each command in the audit database.

.. figure:: images/audit-activity.png
   :alt: A selected activity shows two Django commands. A later command is outside the group.

   Read the commands in one activity.

Select **Execution details** to see the operator, time, status, duration
and console ID when available. Clear the check box to hide these details.
The details are closed when you select another entry. For a script command,
check the source of its return code. An inferred zero means that the
Wizard detected no error.

.. figure:: images/audit-command.png
   :alt: A Django command and its response above the open execution details.

   Review the command and its response together.

**Sent** confirms delivery only. If the transcript shows **Incomplete
response**, check the remote state before you repeat the command.

Double-click a script or subscript in the audit tree to open
**Run output**. This read-only window shows the recorded commands,
messages and responses from the start of the selected invocation.

.. figure:: images/script-playback.png
   :alt: A recorded clock script and its output in two adjacent windows.

   Review a script without sending commands.

An active run adds new output to the view. Playback of a
completed run does not send commands. A gap indicates missing output.

Console windows
-----------------------------------

Open and manage a session
~~~~~~~~~~~~~~~~~~~~~~~~~

Open the app's **Open console** submenu. Select an existing session
by name, type and ID. To create a session, select **New console**,
select the type and enter an optional friendly name. Confirm creation.
If the Wizard shows **Waiting for browser connection**, open the
console link in a browser. Wait for the profile check to finish.

Use **Manage** > **Rename console…** to change the friendly name. Clear the name
to show the server name. In interactive mode, check the pane title
before you submit a command. The Wizard sends it to that session only.

Select **Make script** to review the commands from the current session.
Select the commands to keep. Edit the preview and save it to the library.

History and termination
~~~~~~~~~~~~~~~~~~~~~~~

Expand or collapse each **History — Read only** section separately.
You can search, select and copy recorded text. Only the **Live**
session accepts input. After recovery, the new session uses the app
profile. Previous variables, processes and transactions are lost.

To end the remote session, select **Manage** > **Terminate console…**. Check the
target, name, type and ID. Termination can interrupt a command.
Select **Cancel** to leave the session active. If you confirm termination,
the recorded output remains available.

Statistics, tasks and logs
--------------------------

**Statistics and management**
   Check account CPU usage, the daily limit and the next reset time.
   Check disk usage and quota when available. **Unavailable** means
   the API did not supply a value.

**Scheduled tasks**
   Review the command, schedule and status of each task. Edit, enable
   or disable a task. Before you confirm deletion, check the task ID
   and command. The Wizard refreshes the list after a change.

**Log analyser**
   Select the app and a local directory for the downloaded logs.
   Filter the findings by severity, time or file. Select a finding
   to see the source line and traceback. If analysis is incomplete,
   check the download and parsing errors before you assess the results.

Context-sensitive help
----------------------

Point to a control for a short description. Press **F1** for help
with the focused control. Use **What's this?** to select a control
that cannot receive focus. Help for a disabled action explains how
to enable it.
