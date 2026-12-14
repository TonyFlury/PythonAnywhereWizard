import requests
from abc import ABC, abstractmethod
from typing import Generator

from wizard_logging import logging, WizardLogger
logger:WizardLogger = logging.getLogger('PyAnywhereAccess')


class ServerBase(ABC):
    """Define the interface for server access and console operations."""
    @abstractmethod
    def verify(self):
        """Check server access.

        Implementations return True or raise ConnectionRefusedError.
        The base method returns NotImplemented.
        """
        return NotImplemented

    @abstractmethod
    def consoles(self, console_type:str, name_match:str) -> Generator[tuple[str, str], None, None]:
        """Find consoles by executable and by text in the console name.

        Implementations yield name and ID pairs. An empty filter permits
        all values. The base method returns NotImplemented.
        """
        return NotImplemented

    @abstractmethod
    def apps(self) -> Generator[str, None, None]:
        """Get the web apps on the server.

        Implementations yield one record per app. The base method
        returns NotImplemented.
        """
        return NotImplemented

    def send_to_console(self, console_type:str, console_name:str, commands:list[str]) -> Generator[str, None, None]:
        """Send commands to a console by type and name.

        Implementations can yield the output of each command.
        The base method returns NotImplemented and sends no commands.
        """
        return NotImplemented

    def get_console_output(self, console_name:str, console_id:str) -> Generator[str, None, None]:
        """Get the output of a console by name and ID.

        The base method returns NotImplemented without a server request.
        """
        return NotImplemented


class PyAnyWhere(ServerBase):
    """Use the PythonAnywhere API to access web apps and consoles."""
    def __init__(self, **kwargs):
        """Store the username, token, and host from the keyword arguments.

        Log the first missing key and raise AttributeError if a required
        key is absent. The optional apps string contains app names with
        a comma between names.
        """
        self.username: str = ''
        self.token : str = ''
        self.host: str = ''

        for data_item in {'username', 'token', 'host'}:

            # Stop before the client uses an incomplete account configuration.
            if data_item not in kwargs:
                logger.critical(f'Missing \'{data_item}\' from configuration')
                raise AttributeError(f'Missing PythonAnywhere \'{data_item}\' from configuration data')

            setattr(self, data_item, kwargs[data_item])

        # Remove spaces around each name so they do not affect console selection.
        if 'apps' in kwargs:
            self._apps = [app.strip() for app in kwargs['apps'].split(',')]

        # Use an empty list to permit a direct console search.
        else:
            self._apps = []

    def _url(self, endpoint):
        """Return the HTTPS URL for the specified endpoint and user."""
        return f'https://{self.host}/api/v0/user/{self.username}/{endpoint}/'

    def _get(self, endpoint):
        """Send a GET request with the user token and return the response.

        Use the specified API endpoint. A request failure can raise
        requests.RequestException.
        """
        return requests.get( self._url(endpoint),
                             headers={'Authorization': f'Token {self.token}'}
                             )

    def _post(self, endpoint, data):
        """Send data as the input field to the specified API endpoint.

        Use the user token and return the POST response. A request
        failure can raise requests.RequestException.
        """
        return requests.post(self._url(endpoint),
                            headers={'Authorization': f'Token {self.token}'},
                            data = {'input': data}
                            )

    def verify(self):
        """Request CPU data to check account access.

        Return True for HTTP 200. Raise ConnectionRefusedError for
        other status codes. Network errors pass to the caller.
        """
        response = self._get('cpu')

        # Only HTTP 200 confirms access. Reject all other status codes.
        if response.status_code == 200:
            return True

        # Report the status code so the caller can identify the failure.
        else:
            raise ConnectionRefusedError(f'Unable to connect to PythonAnywhere - status code {response.status_code}')

    def apps(self) -> Generator[str, None, None]:
        """Request the web apps and yield each record from the JSON response.

        Raise ConnectionError for a status code other than 200.
        Request and JSON errors pass to the caller.
        """
        response = self._get('webapps')

        # Stop before the client reads an error response as a list of apps.
        if response.status_code != 200:
            raise ConnectionError(f'Unable to enumerate Webapps : error {response.status_code}')

        for app in response.json():
            yield app

    def consoles(self, console_type: str = '', name_match: str = ''):
        """Request the consoles and yield each matching name and ID.

        Use console_type for an exact executable match and name_match
        for a substring of the name. Empty strings disable the filters.
        Raise ConnectionError for a status code other than 200.
        Request, JSON, and missing field errors pass to the caller.
        """
        response = self._get('consoles')

        # Stop before the client reads an error response as a list of consoles.
        if response.status_code != 200:
            raise ConnectionError(f'Unable to fetch console list from PythonAnywhere - status code {response.status_code}')

        for console in response.json():

            # An empty type permits all executables. Otherwise, require the specified
            # executable to exclude consoles of other types.
            if (console_type and console['executable'] == console_type) or (console_type == ''):

                # Keep all names for an empty filter. Otherwise, require the text
                # in the name to exclude unrelated consoles.
                if (name_match == '') or (name_match and name_match in console['name']):
                    yield console['name'], console['id']

    def consoles_for_apps(self, console_type: str = ''):
        """Yield each configured app name and the ID of each matching console.

        The console name must contain the app name. This method ignores
        console_type. Errors from consoles() pass to the caller.
        """

        # Skip the server request when there are no app names to find.
        if not self._apps:
            return None

        for name, id in self.consoles():
            for app in self._apps:

                # Use the app name in the console name to identify a possible match.
                if app in name:
                    yield app, id

    def send_to_console(self, console_type:str='', console_name:str=None, commands:list[str]=''):
        """Send each command with a final newline and yield the latest output.

        Use console_name as a substring of an app name or console name.
        A missing name can cause TypeError during the search. Use
        console_type only for a direct console search. Raise AttributeError
        for a second match. With no match, the URL contains None as the ID.

        Print the response body for a failed POST. Otherwise, print the
        GET status code. Request, JSON, and missing field errors can
        pass to the caller.
        """

        # Search by app name when the configuration specifies apps.
        if self._apps :
            consoles = self.consoles_for_apps( console_type=console_type)

        # Without app names, use the console type to limit the search.
        else:
            consoles = self.consoles(console_type=console_type)

        found_id = None
        for console, console_id in consoles:

            # Skip names that do not contain the requested text.
            if console_name not in console:
                continue

            # Check each match to prevent an ambiguous selection.
            else:

                # Keep the first ID. Reject a second match before any command
                # can go to the wrong console.
                if found_id is None:
                    found_id = console_id

                # Stop because the name does not identify one console.
                else:
                    raise AttributeError('More than one console with matched names')

        for command in commands:
            resp = self._post( endpoint= f'consoles/{found_id}/send_input', data=command+'\n')

            # Show the error and skip the output request to avoid old output.
            if resp.status_code != 200:
                print(resp.content)
                continue

            resp = self._get( endpoint=f'consoles/{found_id}/get_latest_output')
            print(resp.status_code)
            yield resp.json()['output']
