# Application entry point

`pyAnyWizard/pyAnyWizard.py` is the main entry point for the application.
It must read a configuration file and connect to the remote service.

The current design assumes one configuration file for each remote service.
This assumption can change.

# Application settings

Keep application settings separate from installation and app settings.
Follow the [storage proposal](source/ApplicationSettings.rst). At first
start, prompt each user for the configuration and SQLite directories.
Offer private local defaults for each platform. Let the user change
each directory independently. Save the paths in private user settings. Keep credentials and
workspace layouts private.

Check access before opening the audit database. Run without elevated
privileges. If a directory is unavailable, let the user choose another
location. Do not silently create a replacement audit trail.

# Installations

The main window must let users create, save and select multiple
PythonAnywhere installations. Give each installation a name, connection
settings and a link to its GitHub repository. Let users select a web app
within the installation. Show the installation and app in each view.
If the user changes the selection, keep active runs and console sessions
connected to their original targets.

## GitHub releases

Use the GitHub repository of the selected installation as the source
of releases for deployment scripts. When a script requests a release,
list the releases by name and tag. Let the operator select one.

Resolve the tag to a commit. Show the repository, tag and commit ID
in the confirmation dialog and record them in the audit trail. Use
the same selection for commands and subscripts throughout the run.
If selection fails or the operator cancels, do not deploy.

# App configuration

Provide **App settings** for each app in an installation. Let users save
named profiles for alternative local project directories and remote
virtual environments. Each profile can specify a local project directory,
a remote working directory, a remote virtual environment and other
app settings, such as the Django settings module. Let users select a
default profile for each app. Keep local paths on the user's computer.

Use the selected app and profile for every console entry point, including
script execution. Show the active profile in the console window. For a new
Bash session, use the remote working directory and activate the specified
environment. Start Python and Django with the interpreter from that
environment. Apply the Django settings before the shell starts. Apply only
settings that the console type supports.

When the user opens a console for an app, change to the remote app
directory before enabling input. Use the profile directory first, then
the working directory or source directory from the server app record.
Check the prompt and environment before changing an existing session.
When the user opens an idle Bash console for an app, activate its virtual
environment even if the profile has no remote directory. Use the profile
path first, then the virtual environment path from the server app record.
Reuse a matching active environment. Do not interrupt a program, replace
a different active environment or change another app’s console. If verification fails, warn the user and offer a new
console with the requested profile. If setup fails, identify the failed setting and
stop before sending app commands. Restoring a window must not repeat setup.

# Web apps and consoles

The Wizard must support multiple web apps and multiple consoles on the
same server. Console types include Bash and PostgreSQL.

# Desktop application

`pyAnyWizard/pyAnyWizard.py` must start a desktop application that uses Qt.
Show a tree of installations in the left panel. Show the web apps as
children of each installation. Start with an empty main workspace only
if no saved workspace exists.
Selecting a tree item must not open a window.

## Desktop documentation

Keep the [desktop user guide](source/DesktopGuide.rst) up to date with
each UI change. Use ASD-STE100 Simplified Technical English. Cover all
startup windows, the main window, the installation tree, toolbars,
context menus, dialogs and dockable windows. Include the steps to
arrange, close and restore windows.

For each window, describe how to open it, its purpose, controls,
required inputs, defaults, results and recovery from errors. Explain
what happens when the user cancels or closes it. Link context-sensitive
help to the relevant topic. Check the guide against the implemented UI
before release.

Include screenshots from a running build of the Wizard version that
the guide describes. Show each startup window, the main window, menus,
dialogs and each dockable window. Show examples of side-by-side and
floating windows. Do not substitute text drawings, mockups or generated
images for screenshots.

Use sample data that contains no credentials or personal information.
Put each screenshot beside the relevant instructions. Include a caption
and alternative text. Replace screenshots when the UI changes. Before
release, check all screenshots against the running build.

## Context-sensitive help

Use icons with colour, highlights and shadows to show depth.
Show only the icon on an action button by default. Use the action title
for the tooltip and the accessible name. Keep the full instructions in
context-sensitive help. Keep labels on dialog choices and history headings.

Provide context-sensitive help for every UI element in the first release.
Show a short description on hover. Pressing F1 must open help for the
focused element. Provide a **What's this?** action so users can select
an element that cannot receive focus, including a disabled control.

Explain the purpose of the element and how to use it. Describe required
input, the affected target and the result of an action where applicable.
For a disabled action, explain why it is unavailable and how to enable it.
For a destructive action, explain what the user can lose.

Apply these rules to built-in and extension features. Check help coverage
for keyboard and pointer users, including controls created at runtime.

## Menu bar

Provide **File**, **Scripts** and **Help** menus. Use **File** to add
installations and local apps and to open **Settings**. Let users reset
browser permission, select UI colours and change the configuration and
SQLite folders. Verify both folders before saving. Apply new paths at
the next start. Keep the current audit trail open until exit.

Use **Scripts** to create a script, import a script or export a copy
from an open editor or the script library. Open each new or imported
script in a separate editor. Use **Help**
to open the local guide in a browser tab, select **What's this?** or
open **About**. After a documentation change, use the documentation
environment to run `python source/build_help.py`. Include the updated
`source/WizardHelp.html` and the screenshots with the application.

## Navigation

Keep a fixed vertical toolbar to the left of the navigation panel.
Provide two icon buttons, **Installations** and **Scripts**. Show the
installation and app tree or the local script library in the same dock.
Keep the toolbar visible when the panel is collapsed. Restore the
selected view at startup. Opening a script from this list must open
an editor without running the script.

Provide context menus on installations and apps. Include Execute script,
Audit trail and Open console. Use the target of the menu. For an
installation, allow audit review across its apps. Ask for an app when
the action requires one.

In each app's context menu, provide an **Open console** submenu. List
the existing consoles for that app by name, type and ID. When the user
selects a console, open its existing session in a dockable window.

Put **New console…** at the end of the submenu. Keep this option available
when the app has no consoles. Ask the user to select a console type from
the types that the server supports. Let the user enter an optional
friendly name. After confirmation, create the console
for the selected app, refresh the list and open the new session in a
dockable window. Before opening the embedded browser for a new or
replacement console, explain that a browser connection starts the
process. Ask for permission with **Yes** and **No** buttons. Open the
browser once only if the user selects **Yes**. If the user selects
**Don’t show this again**, save the explicit answer in private user
settings and use it for future requests. Closing the dialog must not
open the browser or save an answer. Provide **Reset browser permission**
in the **Settings** dialog. Keep the browser link available for another
attempt. Do not open a browser on workspace restore.
If the user cancels, do not create a console.

Provide a **Rename console…** action for existing consoles. Save the
friendly name with the Wizard console identifier across sessions.
Show it in console lists, menus and window titles. If the user clears
the friendly name, show the server name. Keep the console type and ID
visible so users can distinguish consoles with the same name.
Renaming a console must not interrupt its session or change its audit
history.

Closing a console window must leave the remote console running.
Provide a separate **Terminate console…** action. Before sending the
termination request, ask the user to confirm. Show the installation,
app, console name, type and ID. Warn that termination can interrupt
running commands. Offer **Cancel** and **Terminate console**.
If the user cancels or dismisses the prompt, leave the session unchanged.

After the server confirms termination, refresh the console list and
mark all open views of that session as closed for input. Keep the
recorded output and audit history available. If the request fails,
report the error and check the session status.

Provide Scripts, Audit trail and Console actions on the toolbar.
Ask the user to select the installation and app for each action.
For Scripts, also ask for the script. For Console, list the available
consoles for that target and ask the user to select one.

Open each action in a separate dockable window in the main workspace.
Keep the target visible in its title. Let users move, resize, float,
redock and close windows independently. A change to the tree selection
must not change an open window. Keep script execution and audit review
as the primary workflows. Both must work with all console windows closed.

## File explorer

Provide a dockable **File explorer** on installation and app menus.
Start at the account home for an installation. For an app, use the
profile remote directory, then the server working or source directory.
Keep each explorer within its selected root. Support folder navigation,
a name filter, a read-only text preview and download to a local file.
Report incomplete listings, preview limits and transfer errors.
Keep remote files unchanged. Restore the folder and filter without
opening file contents or repeating a download.

## Workspace layouts

Keep the installation tree on the left for the full height of the workspace.
Let users collapse it to a narrow strip and restore its previous width.
Save this state with the workspace.

Provide a **Layout** button on the toolbar. **Tiled** arranges all open
windows in a grid. **Cascade** stacks floating windows. Each window starts
to the left of and below the previous one. Offer **Audit on right** and
**Consoles below** when the required windows are open. Keep the current
contents and targets when you move windows.

## Workspace restoration

Save the workspace automatically. At startup, reopen the windows that
were open at the end of the previous session. Restore the main window
size and position. Restore each window's size, position, docking area,
split layout, tab group and floating state. Restore the active tab in
each group.

Restore the target and view settings of each window separately. Use
stable identifiers to distinguish windows, even when two windows show
the same app. Restore the expanded or collapsed state of each node in
every tree, including the installation tree and each audit trail tree.
Apply the saved state when the corresponding nodes become available.

Restoring a window must never start a script or send a console command.
If a saved target is unavailable, identify it in the affected window
and restore the other windows. Do not select a different target.

## Console workspace

Provide consoles as a secondary workspace. Let users select an installation
and app for each pane and list the available consoles on that server.
Show multiple consoles side by side. Support consoles for the same app,
different apps on one installation and apps on different installations.
Tabs are optional. Users must be able to see the panes simultaneously.

When a console opens, restore its saved display and request the latest
output automatically. Save each successful read for that account and
console ID. Keep the previous display if a request fails. In offline
mode, identify the saved output and do not contact the server.

Show the installation, app, console type and console ID in each pane.
Keep each pane connected to its own target when the user changes the
script target, audit selection or another pane. Keep each session's
output and command history separate.

The mock console must interpret VT200 escape sequences in the output from
the remote console. It must update the display as each sequence specifies.

Provide an interactive mode in each live console. When a user
submits a command, send it only to the console identified in that pane.
Show live output in the embedded browser. Use a separate
command field. Keep edits local until the user presses Enter.
Save the command before submission. Do not record browser login data.

## Make a script from interactive commands

Provide a **Make script…** action in each interactive console. List the
commands that the user submitted in the current session, in submission
order. Use the recorded command entries. Exclude prompts, output,
previous sessions, automatic setup and commands from scripts.

Let the user select commands and edit the script preview. Keep repeated
commands and preserve multiline commands as single steps. Show failed
commands and their status so the user can omit them. Exclude secret
input. Flag redacted values for replacement before execution.

Generate one console handle for the source console type. Reuse it for
each selected command. Do not bind the script to a remote console ID.
Validate the script before saving it to the script library. Saving must
not execute commands or change the audit records. Apply the usual reason
and confirmation requirements when the user runs the script.

## Recovery after an idle console closes

Give each Wizard console a stable identifier. Keep its installation,
app, profile, friendly name, console type and recording history together.
Record each remote console ID separately with its start and end times.

Check the remote session when a live pane reconnects and before the
Wizard resumes input after an idle period. Use the console list and
console details to check availability. A timeout, a failed request or
unchanged output does not confirm closure. If the cause is uncertain,
show the connection status and let the user request a replacement.
Always require confirmation before replacement if the cause is unknown.
An idle interval and a missing ID do not confirm idle expiry.
Never replace a console that the user terminated deliberately.

When the Wizard confirms an idle closure, automatically create one
replacement for the affected console. Use the same app profile, working
directory, executable, arguments and virtual environment. Reuse this
replacement for all views of the same console.

The PythonAnywhere API creates a console object. A browser connection
starts the process. Offer a link to the replacement console and show
**Waiting for browser connection** until the process starts. Verify the
configured environment before enabling input. Report setup failures.

Keep the same pane and scrollback. If the pane needs reconstruction,
replay the saved terminal stream locally through the VT200 emulator.
Do not send recorded input or output to the server. Mark the start of
the new session with the time and new console ID. Reset the terminal
state for the new session. Variables, running processes and database
transactions from the previous session do not carry over.

Show each previous session in a separate section with a muted background.
Keep the heading **History — Read only**, the remote console ID and the
session times visible even when the section is collapsed. Let users
expand or collapse each section independently. Save and restore each
section's state with the workspace. Let users search, select and copy
historical output.

Keep a visible separator between sessions. Label the current session
**Live** when it is ready for input. After recovery, tell the user that
the new session uses the configured settings and that the previous
runtime state was lost. Only the live session can accept commands.
Exclude historical output from response detection and `capture`.

Record the closure and replacement in the audit trail. Preserve the
original console ID on earlier commands. If a command was in progress,
mark its result as unknown and stop the affected script. Do not resend
the command or restart the script. Opening saved history or restoring
the workspace alone must not create a remote console.

# Script editor and change control

Add the bundled `Django/deploy.paw` template once per script library.
Keep existing files and local changes. Do not restore a template that
the user moved or removed. Never run a deployment at startup.

Use a folder tree for the local script library. Keep existing scripts
at the root. Let users create nested folders and move or rename files
and folders. Do not replace existing items during a move. Keep open
editors and review windows connected to the moved files. Preserve
unsaved changes. Use relative paths for script selection, editing,
import, export and workspace restoration. Keep the expanded state of
each folder. Do not follow links or accept paths outside the library.

Give each script editor a **Script language help** button that opens
the scripting language section of the local guide in a browser tab.

Provide a dockable script editor in the Wizard. Let users create and
edit library scripts. Open the preview from **Make script…** in this
editor. Show line numbers and highlight keywords, Wizard functions,
strings and comments for the selected language. Preserve indentation.
Let users check syntax and go to the line and column of each error.

Provide **Import…** and **Export…** in the script library. Use plain
UTF-8 `.paw` files so users can review changes in version control.
Preserve comments, whitespace and relative paths to subscripts.
An unchanged round trip must preserve the source bytes. Keep audit
records, credentials and local settings out of the export.

Show the differences before replacing an existing file. Let the user
cancel, choose another name or confirm replacement. Flag missing
subscripts. Do not execute scripts during editing, import or export.

## Future editor feature

Add code completion to the script editor in a future release. Use the
selected language and the cursor position to suggest valid names.
Examples include Wizard functions, script variables and console methods.

# Extension points (first release)

Build the [extension points](source/Plugins.rst) into the first release.
Use internal interfaces to register built-in features in four areas.

* Extend the script language with new keywords and constructs.
* Add methods and properties to built-in classes such as `Console`.
* Add editor features such as code completion and console syntax checks.
* Add features to the sidebar and actions to context menus.

Keep registration separate from discovery. Register built-in features
at startup. Verify each interface with a test extension. Adding a test
extension must not require changes to the core application. Defer external
plug-in discovery, loading and management to a future release.

# Run a script

Let users select an installation, a web app and a script in the UI.
Show the target and the supplied parameters. Before each manual run,
ask the user for a reason. Save the reason in the audit trail before
the script starts. If the reason is blank or the save fails, do not
start the script.

Require explicit confirmation for each manual run, including repeat runs.
After the user supplies the reason, show the script name, installation,
app, parameters and reason in a confirmation dialog. Mask secret values.
Offer **Cancel** and **Run script**. Make **Cancel** the default.
Start only the confirmed run and only after the audit record is saved.
If the user dismisses the dialog, do not run the script.
If any run details change, ask for confirmation again.

# Statistics and management

Add a **Statistics and management** section to the main window. Use the
remote service API to get data for the selected server and web app.
Show the app domain and identify values that apply to the entire account.

Show daily CPU usage, the daily CPU limit and the next reset time for
the account. Show disk usage and the disk quota when available. If the
API does not supply a value, show "Unavailable". Refresh the data when
the user selects a different server or app.

List all scheduled tasks for the connected account. Show the ID, description,
command, schedule and enabled status of each task. Let users inspect,
edit, enable, disable and delete existing tasks through the API.
Show the task ID and command before the user confirms deletion.
Refresh the list after each change. Report any API errors.

# Application logs

Provide a log analyser for the selected installation and app. Show a
summary of errors, exceptions, warnings and repeated failures. Let users
filter by time, severity and log file. Let them select a finding to see
the original entry and the full traceback when available.

Let users download the access, error and server logs for the selected
web app through the remote service API. Save the original files in a
local directory that the user selects. Keep the remote files unchanged.

Parse the downloaded files to identify errors. Group each Python
traceback and its exception message into one error record. Identify
HTTP client errors (4xx) and server errors (5xx) in the access log.

Show the source file and line number for each error. Include the time
and error message when available. Let users inspect the original entry.
Report download failures and entries that the parser cannot read.
If the analysis is incomplete, show this status with the results.

# Scripting engine

The application must include a scripting engine. Users must be able to
run the same script again to repeat an installation or upgrade.

The engine must detect errors during script execution and automatically
perform the actions that the script specifies for each error.

Use the console's exit code when available. Otherwise, interpret the
complete command response with rules for the console type. Generate
code 1 for a detected failure and 0 if the rules detect no failure.
Record the code, its source and the diagnostic evidence in the audit
trail. Never treat an incomplete response as a successful command.

Use the [Python-style scripting language](source/PythonScripts.rst).
Use a restricted interpreter. Preserve indentation, comments and blank
lines in multiline commands. Record each block as one command.
Use read-only globals `today` and `utc` for one instant per run.
Keep the same instant in subscripts. Expose `date`, `time` and `datetime`
with `iso`, `locale` and `abbrev` text formats. Use fractional seconds
in full local time and whole seconds in abbreviated time.

The engine must run Bash, Python, Django shell and PostgreSQL commands.
Use the selected app's Django settings for Django shell commands.
Use the remote service interface for `upload` and `reload`. Upload a local
file to the specified server path. Reload only the selected web app when
the script requests a reload. Record both operations and their results.

Reuse the selected console for each command of the same type throughout
the run. Do not open a new console for each command.

Subscripts inherit the caller's console selections. The caller can specify
an existing console by type and ID for a subscript. This selection applies
only to that call and its nested calls. Check the entry criteria for
each script. Ask the user for missing input values before the script starts.

Scripts must run without an open console window. Closing the window must
not stop a script or interrupt output collection. The engine must save
all command output, even when the script has no `capture` instruction.

The `capture` instruction copies the last response from the preceding
console command into a variable for use in later commands or log messages.
It must not change output collection, console display or audit records.

When the user opens the console window during or after a run, show the
full execution history for that run. Identify the source console for
each command. Show new output as it arrives. Mark any gaps in the output.

Record every script command and its response in the command audit trail.
Include commands from subscripts and error handlers.
Scripts must be able to extract values from console responses and use
values from different consoles in one audit message. Write the message
directly to the audit trail. Do not send it to a console.

# Command audit trail

The application must record every command that a user enters in the mock
console in a dedicated SQLite audit trail. Use the
[audit trail interface proposal](source/AuditTrail.rst) for the design.
The first release supports one user on one computer. Keep the SQLite
database private and local. Do not offer shared access on the same
computer or across a network. Defer the cross-platform audit service and the
choice of its host to a future release.

Keep SQL and connection management inside the audit class. Provide
methods to add entries, enumerate the tree and read each entry's log.

Check the database format at startup before restoring the workspace.
Back up known older databases and upgrade them in version order.
Roll back the upgrade if any step fails. Do not overwrite an unknown
or newer database. Keep remote actions disabled until the audit trail
is ready.

# Audit review

Group audit records by installation and then by app. Omit a level
when only one target applies at that level. Include each configured
app in the selected scope, even if it has no records.

Show **Scripts** and each console type under the app. Show the latest
script run first. Keep each subscript under its caller. For each console
type, show the most recent session first. Use the session start time.

For each script and subscript invocation, calculate SHA-256 from the
exact source bytes that the engine will execute. Save the digest on
that invocation's audit entry before its first step. Execute the same
source snapshot. Stop the invocation if the audit write fails. Show
the saved digest in the audit details. Never calculate a missing
historical digest from the current file.

Let users filter the audit trail by installation and app. Show each
script run as a tree. Let users expand each script and each subscript
call to see its commands, responses and log messages in execution order.
Show repeated calls separately. Include commands from error handlers.
Show interactive commands under their console session.

Record the username of the person who started the run, the installation,
the app, the script, the reason and the supplied parameters. Mask secret
parameter values before storage. Record the start time, duration and
result for each run, subscript call and command. Link each log message
to the step that produced it. Keep the original reason with the run.

# Console recording

Keep one private browser profile for each installation and account.
Read the console stream while a script runs, even with the dock closed.
Keep the connection when the user opens the dock again. Use command
markers to identify script output. On a gap, save the available output
and stop the script. Do not send the command again.

The `get_latest_output` endpoint returns approximately the last 500
characters. When you use this endpoint, compare the output with previous
output and the commands in the same console. Identify the
response to the last command. Exclude the command echo and any overlap
with the previous API result. Record the response with the command in
the audit trail.

# PythonAnywhere API

Use classes in `pyAnyWizard/remote.py` to provide an interface to the
PythonAnywhere API. The interface must conform to the
[PythonAnywhere API specification](https://help.pythonanywhere.com/pages/API).
