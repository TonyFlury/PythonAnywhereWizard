import logging
import enum

logging.basicConfig(format='%(name)s - %(levelname)s : %(message)s')

class Verbosity(enum.IntEnum):
    """Define the log level for each wizard verbosity setting."""
    ZERO = logging.WARNING,
    ONE = logging.INFO,
    TWO = logging.INFO-1,
    THREE = logging.INFO-2


# Convert each command-line value to a log level.
logging_levels = {0 : Verbosity.ZERO,
                  1 : Verbosity.ONE,
                  2 : Verbosity.TWO,
                  3 : Verbosity.THREE}


logging.addLevelName(Verbosity.TWO, 'INFO+')
logging.addLevelName(Verbosity.THREE, 'INFO++')


class WizardLogger( logging.getLoggerClass()):
    """Add three methods to the logger for wizard progress messages."""
    def __init__(self, name:str):
        """Initialize the logger with the specified name."""
        super().__init__(name)

    def info_v1(self, *args, **kwargs):
        """Pass the message and all other arguments to the INFO logger."""
        self.info( *args, **kwargs)

    def info_v2(self, *args, **kwargs):
        """Write a message at the INFO+ level.

        Use the msg keyword for the message. The method passes the other
        arguments to log(). A positional argument also supplies the level
        and causes a TypeError.
        """
        self.log( level = Verbosity.TWO, *args, **kwargs)

    def info_v3(self, *args, **kwargs):
        """Write a message at the INFO++ level.

        Use the msg keyword for the message. The method passes the other
        arguments to log(). A positional argument also supplies the level
        and causes a TypeError.
        """
        self.log( level = Verbosity.THREE, *args, **kwargs)


logging.setLoggerClass(WizardLogger)

logger = logging.getLogger('PythonAnywhereWizard')
logger.setLevel(logging.DEBUG)
