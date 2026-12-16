#!/usr/bin/env python3
"""Start the PythonAnywhere Wizard desktop without sending console commands."""

import argparse
import sys
from pathlib import Path
import logging

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

from dialogs import apply_colours, startup
from workspace import Workspace


def main():
    """Open the personal workspace. Return the Qt exit code or zero on cancellation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-c", "--config", type=Path, help="Additional installation file")
    parser.add_argument("--offline", action="store_true", help="Skip all remote requests")
    parser.add_argument("-v", "--verbose", type=int, choices=range(4), default=0)
    args = parser.parse_args()
    logging.getLogger("PythonAnywhereWizard").setLevel((30, 20, 19, 18)[args.verbose])
    app = QApplication(sys.argv[:1])
    app.setOrganizationName("PyAnyWizard")
    app.setApplicationName("PyAnyWizard")
    app.setStyle("Fusion")
    settings = QSettings()
    apply_colours(settings)
    result = startup(settings)

    # Leave all network connections closed if the user cancels setup.
    if result is None:
        return 0
    config = args.config
    default = Path("pyAnyWizard.cfg")

    # Preserve the original working directory convention for existing users.
    if not config and default.is_file():
        config = default
    try:
        window = Workspace(settings, *result, config=config, online=not args.offline)

    # Display a useful startup error when the script directory is unavailable.
    except OSError as error:
        QMessageBox.critical(None, "Cannot open workspace", str(error))
        return 1
    window.show()
    return app.exec()


# Importing the launcher must not start Qt or contact a remote server.
if __name__ == "__main__":
    sys.exit(main())
