Use global values
=================

The Wizard supplies five read-only values. Each subscript uses the same values.

* ``installation`` is the name of the selected installation.
* ``app`` is the name of the selected web app.
* ``profile`` is the selected app profile.
* ``today`` gives the local date and time at the start of the run.
* ``utc`` gives the same instant in UTC.

.. code-block:: python

   log(f"Check {installation}/{app} with profile {profile}")
   log(f"Local date {today.date.locale}")
   log(f"Start time {utc.datetime.iso}")

A change to the selection in the main window does not change these values.

Local time and UTC
------------------

The Wizard reads the clock once when you start a run. **today** gives
the local date and time on the computer that runs the Wizard. **utc**
gives the same instant in UTC. Both values are read-only. Each subscript
uses the same instant, even if the date changes during the run.

Each clock has three components. Use **date** for the calendar date,
**time** for the time of day or **datetime** for both. Select **iso**,
**locale** or **abbrev** to get a string.

The table shows a UK English example for 15 December 2026. The local
offset on that date in London is zero.

.. list-table::
   :header-rows: 1

   * - Expression
     - Result
   * - ``today.date.iso``
     - 2026-12-15
   * - ``today.date.locale``
     - Tuesday, 15th December 2026
   * - ``today.date.abbrev``
     - Tue, 15th Dec 2026
   * - ``today.time.iso``
     - 14:05:09.123456+00:00
   * - ``today.time.locale``
     - 14:05:09.123456
   * - ``today.time.abbrev``
     - 14:05:09
   * - ``utc.datetime.iso``
     - 2026-12-15T14:05:09.123456+00:00
   * - ``utc.datetime.locale``
     - Tuesday, 15th December 2026 14:05:09.123456
   * - ``utc.datetime.abbrev``
     - Tue, 15th Dec 2026 14:05:09

ISO times include the offset. They omit a zero fraction. The full
local format includes six fractional digits. The abbreviated format
uses whole seconds. The computer's regional settings determine the
language and date order for both clocks.
