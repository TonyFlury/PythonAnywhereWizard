#!/usr/bin/env python3
# coding=utf-8
"""Read the wizard configuration and access PythonAnywhere."""
import os

import click
from os.path import basename
from pathlib import Path
from io import TextIOWrapper

from configparser import ConfigParser

from wizard_logging import logging, logging_levels,WizardLogger
from remote import PyAnyWhere
from pprint import pprint

CONFIG_FILE = 'pyAnyWizard.cfg'

logger:WizardLogger = logging.getLogger('PythonAnywhereWizard')


def _default_config():
    """Open the default configuration file for reading.

    Return the file or None if the path does not exist.
    An OSError can occur if the file does not open.
    """

    # Return None for a missing path so the wizard can report the error.
    return open(CONFIG_FILE, 'r') if Path(CONFIG_FILE).exists() else None


@click.command()
@click.option('--config', '-c', type=click.File('r'), help='Config file with credentials',
              default=_default_config,
              show_default = f'{CONFIG_FILE}')
@click.option('--verbose', '-v', type=click.IntRange(0,3), default=0,
              help = 'Verbosity level - 0 to 3 - 0 : Errors only, '
                     '1: High level progress, '
                     '2: lower level progress, '
                     '3 all details')
def main( config: TextIOWrapper = None, verbose=0):
    """Check the configuration and run commands on PythonAnywhere.

    Use verbose (0 to 3) to set the log level. Read the config file.
    Print the web apps and console IDs for the specified apps.
    Send pwd and ls to LiveTest and print the output.

    A missing file or section causes SystemExit. The same applies to
    AttributeError or ValueError during client setup. File, parser,
    and subsequent API errors can pass to the caller.
    """
    logger.setLevel(logging_levels[verbose])

    # Use a placeholder when there is no file name to read.
    logger.info_v2(msg=f'Config file : {basename(config.name) if config else "None"}, Verbosity {verbose}')

    # Stop before the parser tries to read a missing file.
    if config is None:
        click.secho('pyAnyWizard : Error - No Config file available. Wizard unable to continue - Aborting', fg='red')
        logger.critical('No Config file - execution aborted')
        exit()

    cfg = ConfigParser()
    cfg.read_file(config)
    missing_sections = {'PythonAnywhere', 'GitHub'}.difference(set(cfg.sections()))

    # Stop if either required section is absent. Show all missing sections.
    if missing_sections:
        missing = ','.join(f'[{x}]' for x in missing_sections)
        logger.critical( f'Incorrect Config file format - missing sections : {missing} - Execution Aborted')
        click.secho(f'PythonAnywhereWizard : Error - Config file does not contain the expected sections - missing {missing} - Aborting', fg='red')
        exit()

    e: Exception
    try:
        py_anywhere_access = PyAnyWhere(**cfg['PythonAnywhere'])

    # Stop because the wizard could not create the client.
    except (AttributeError, ValueError) as e :
        logger.critical(f'Error with pythonAnywhere config : {str(e)} - Aborting')
        click.secho(f'PythonAnywhereWizard : {str(e)} - wizard unable to continue - aborting', fg='red')
        exit()

    try:
        py_anywhere_access.verify()

    # Report the failed check. The wizard still tries the other requests.
    except ConnectionRefusedError as e:
        logger.critical(f'Unable to verify connection to PythonAnywhere : {str(e)} - Aborting')
        click.secho(f'PythonAnywhereWizard : {str(e)} - wizard unable to continue - aborting', fg='red')

    print(list(py_anywhere_access.apps()))

    print(dict(list(x for x in py_anywhere_access.consoles_for_apps())))

    for out in py_anywhere_access.send_to_console(console_name='LiveTest', commands=['pwd','ls']):
        print(out)

# Start the command only when you run this module as a script.
if __name__ == '__main__':
    main()
