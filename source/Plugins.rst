Plug-in interface
=================

The first release must provide internal interfaces for extensions.
A future release can use these interfaces to load external plug-ins.
One plug-in can extend one or more parts of the Wizard.

First release
-------------

At startup, register the built-in features before the Wizard restores
the workspace. Give each feature a stable identifier. Reject duplicate
identifiers and conflicting names. Pass each component only the
interfaces it needs. Keep file discovery and module loading separate
from registration. The first release must work without external code.

Use the following internal interfaces. The names are proposals.

.. list-table::
   :header-rows: 1

   * - Interface
     - Responsibility
   * - ``LanguageRegistry``
     - Register syntax rules, validation and execution for each construct.
   * - ``MemberRegistry``
     - Register methods and properties by script class and member name.
   * - ``EditorServices``
     - Register syntax highlighting, diagnostics and completion providers.
   * - ``WorkspaceRegistry``
     - Register sidebar items, menu actions and dockable window factories.

The interpreter and editor must use the same definitions for names,
arguments and types. Keep editor queries separate from execution.
Route remote operations through the existing session and audit interfaces.
Keep confirmation and audit checks in the host application.

Each feature that adds UI elements must supply context-sensitive help
for each element. Associate each element with a help topic when the
feature creates it. Include help for disabled actions.

First-release acceptance tests
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Supply test features through the startup interfaces. Change only the
test code and its registration data. Verify all four cases.

#. Register a test keyword with an indented block. Check that the parser
   accepts it and reports the original source position for a syntax error.
   Check that the interpreter executes the block after validation.
#. Add a console method. Verify that the editor can find its signature
   and that the method uses the selected session and records its command.
#. Add a diagnostic for a multiline console command. Verify the line and
   column in the editor. Verify that no command reaches the server.
#. Add a sidebar item and an app menu action that opens a dockable window.
   Restore the window by its identifier and verify its original target.
   Check that F1 and **What's this?** open the correct help topics.

Run the tests again without the test features. The built-in features
must still work. The Wizard must reject the test keyword and method.

Script language
---------------

Let a plug-in define new keywords and language constructs. A construct
can include a block of instructions. The plug-in must specify how the
Wizard recognises, checks and executes the construct. Report syntax
errors with the script name, line and column.

Keep the parser behind an interface that returns instructions and
source positions. Allow syntax rules to recognise new constructs before
the Python parser checks standard syntax. A handler that runs only
after Python parsing cannot add a keyword that Python rejects.

Built-in classes
----------------

Let a plug-in add methods and properties to built-in classes. For
example, a plug-in can add a method to a Django console. A method that
sends commands must use the selected console session and record the
commands and responses in the audit trail.

Script editor
-------------

Let a plug-in supply suggestions that depend on the cursor position,
the script variables and the console type. For example, the editor
can suggest a method that a plug-in adds to a console.

Let a plug-in check the syntax of embedded console commands, including
multiline commands. Show errors at the corresponding positions in the
script. A syntax check must never execute a command.

Desktop application
-------------------

Let a plug-in add items to the sidebar and actions to installation,
app and console context menus. Give each action the target of the menu
that the user opened. For example, an app menu action can open a
dockable report for that app. Keep the report on the original app
when the user selects another item in the tree.

Proposed compatibility rules
----------------------------

Identify each plug-in by name and version. Report conflicts before a
plug-in replaces an existing keyword, method or action. If a script
requires a missing plug-in, identify the dependency before execution.
Include the names and versions of the plug-ins that affect execution
in the audit record for the run.
