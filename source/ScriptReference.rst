Script syntax reference
=======================

Use UTF-8 text. Use Python rules for indentation, comments, string
literals, line continuation and source locations. The file extension
``.paw`` identifies a Wizard script. The interpreter limits each run
to 100000 statements and 32 active script levels.

The following grammar defines the permitted statements. Braces indicate
repetition. Square brackets indicate an optional part. The grammar uses
Python tokens. Each simple statement ends with a newline.

.. code-block:: text

   script     = statement { statement }
   statement  = simple NEWLINE | branch | loop | handler
   simple     = NAME "=" expression | call | "break" | "continue"
              | "pass" | "raise"
   suite      = NEWLINE INDENT statement { statement } DEDENT
   branch     = "if" expression ":" suite
                { "elif" expression ":" suite } [ "else" ":" suite ]
   loop       = "for" NAME "in" expression ":" suite
   handler    = "try" ":" suite
                "except" "WizardError" [ "as" NAME ] ":" suite
                [ "finally" ":" suite ]
   call       = function "(" [ arguments ] ")"
   function   = "select_release" | "input" | "Console" | "require" | "call" | "log"
              | "abort" | "upload" | "download" | "reload"
              | "range" | "len" | "extract" | "capture"
              | expression "." method
   method     = "run" | "strip" | "splitlines"

Use Python precedence and evaluation order. Permit only these expressions:

* Strings, integers, booleans, ``None``, variable names and calls.
* Lists, dictionaries with string keys, parentheses and single indexes.
* Use ``~==`` to search and ``@==`` to match the entire text. Use ``!~=``
  and ``!@=`` to reverse the respective results. All four operators have
  the same precedence as ``==``. See :doc:`ScriptControl`.
* Boolean operations, comparisons, membership tests and integer addition
  and subtraction. Use Python truth values and short-circuit evaluation.
* Formatted strings with simple variable names or allowed attributes.
  Omit conversions and format specifications.
* The clock components and formats in :doc:`ScriptGlobals`.
* The release attributes ``repository``, ``tag`` and ``commit``.
* The result attributes ``return_code``, ``error_status``, ``code_source``
  and ``console_id``.

Use the arguments shown in each topic. Do not unpack
arguments. Use ``strip()`` and ``splitlines()`` only on strings. Use
``len(value)`` and ``range(stop)`` with their Python meanings for Python
values. Iterate over lists, strings, dictionary keys, finite ranges or
the lines of a command result. Use ``break`` and
``continue`` only inside a loop. Use a bare ``raise`` only in an exception
handler to report the original failure again.

The Wizard rejects other syntax, including imports, arbitrary attribute access,
function definitions and unbounded loops. It checks the main script and all
literal subscript paths before the first remote action. It reports the file,
line and column of an error.
