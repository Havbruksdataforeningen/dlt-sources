"""How a request is sent: `GET` only, with basic authentication, on one session for the whole run."""

from typing import Any

from dlt.sources.helpers.requests import Client
from dlt.sources.helpers.rest_client.auth import HttpBasicAuth
from dlt.sources.helpers.rest_client.client import RESTClient
from requests import HTTPError


class Api:
    """The API as one user. The session is dlt's, which asks again after a `429`, a `5xx` or no answer, and
    waits as long as `Retry-After` says.
    """

    def __init__(self, base_url: str, user_id: str, password: str, max_attempts: int, max_retry_delay: float) -> None:
        session = Client(
            raise_for_status=False, request_max_attempts=max_attempts, request_max_retry_delay=max_retry_delay
        ).session
        # The user ID is a number, and arrives as one from an environment variable.
        self._client = RESTClient(base_url=base_url, auth=HttpBasicAuth(str(user_id), password), session=session)

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """The body of one answer.

        A refusal is raised with its body, which is where Optoscale says what was wrong with the request. dlt's
        own error leaves the body out unless configured otherwise.
        """
        response = self._client.get(path, params=params)
        if not response.ok:
            message = f"{response.status_code} {response.reason} from Optoscale for {path}: {response.text}"
            raise HTTPError(message, response=response)
        return response.json()
