# pyAnyWizard
## Desktop development build

Use Python 3.11 or later in a virtual environment. On Ubuntu with X11,
Qt needs the `libxcb-cursor0` package.

```sh
python -m pip install -r requirements.txt
python pyAnyWizard/pyAnyWizard.py --offline
```

Select private configuration and data folders on the first start.
Use **New installation** to add an account. The Wizard saves the API
token in a local INI file. Keep this file out of version control.

Omit `--offline` to read account data from PythonAnywhere. The Wizard
also reads `pyAnyWizard.cfg` in the working directory, or a file that you
specify with `-c`. Sign in to the embedded browser for each installation.
Enter commands in the field below the console. Press Enter to send
a command. The Wizard saves the command and its response locally.
Do not enter secrets. Use **Scripts** on the main toolbar to review
a saved script. Enter a reason and confirm each run. Local time and log
operations also work offline. See the [language guide](source/PythonScripts.rst).

See the [desktop guide](source/DesktopGuide.rst) for screenshots.
Run `python -m unittest discover -s tests` to check the desktop offline.

## Planned features

A configurable wizard desktop application to allow management of PythonAnywhere
apps via the API - will include : 

* Gathering statistics
* execution of commands on Bash, Python and PostGres Consoles
* Integration with GIT HUB to identify branches of repositories to deploy
* Smart scripts for common workflows
* Smart UI that reacts to custom work flows where possible.
