"""HTTP client for the Go API's internal job-status callbacks (ADR-0044):
`POST /internal/jobs/{id}/complete` and `.../fail`.

Authenticated with a shared service-to-service secret via the
`X-Internal-Secret` header — deliberately not the end-user
`Authorization: Bearer <JWT>` scheme (ADR-0019), so the two auth mechanisms
can never be mistaken for one another on either side.
"""

from __future__ import annotations

import requests

#: Default per-request timeout. No ADR sets this; generous enough that a
#: slow-but-alive Go API isn't mistaken for a dead one, short enough that a
#: hung connection doesn't block the consumer loop indefinitely.
DEFAULT_TIMEOUT = 10.0


class InternalAPIClient:
    def __init__(self, base_url: str, secret: str, timeout: float = DEFAULT_TIMEOUT) -> None:
        self._base_url = base_url.rstrip("/")
        self._secret = secret
        self._timeout = timeout

    def complete(self, job_id: str, result_object_key: str) -> None:
        self._post(f"/internal/jobs/{job_id}/complete", {"result_object_key": result_object_key})

    def fail(self, job_id: str, error_message: str) -> None:
        self._post(f"/internal/jobs/{job_id}/fail", {"error_message": error_message})

    def _post(self, path: str, body: dict[str, str]) -> None:
        response = requests.post(
            f"{self._base_url}{path}",
            json=body,
            headers={"X-Internal-Secret": self._secret},
            timeout=self._timeout,
        )
        response.raise_for_status()
