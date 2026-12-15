"""Client wrapper with exponential backoff retry for UetShop API."""

import time
import requests


class APIError(Exception):
    """Actionable API error carrying error code, message, and HTTP status."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(f"{status} {code}: {message}")
        self.code = code
        self.message = message
        self.status = status


class UetShopClient:
    """Typed client for UetShop API with automatic 429/5xx retries."""

    def __init__(
        self,
        api_key: str,
        base: str = "http://localhost:5000",
        retries: int = 3,
        timeout: int = 10,
    ):
        if not api_key.startswith(("sk_live_", "sk_test_")):
            raise ValueError("key phải sk_test_ hoặc sk_live_")
        self.session = requests.Session()
        self.session.headers["Authorization"] = f"Bearer {api_key}"
        self.base = base.rstrip("/")
        self.retries = retries
        self.timeout = timeout

    def pricing(self) -> dict:
        """Fetch current API pricing tiers and version."""
        return self._request("GET", "/api/v1/pricing")

    def usage(self, cid: str, tier: str = "free") -> dict:
        """Fetch current usage and estimated billable cost for a customer."""
        return self._request("GET", f"/api/v1/usage/{cid}", params={"tier": tier})

    def _request(self, method: str, path: str, **kw) -> dict:
        for i in range(self.retries):
            r = self.session.request(
                method, f"{self.base}{path}", timeout=self.timeout, **kw
            )
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(2**i)
                continue
            if r.ok:
                return r.json()

            try:
                err = r.json().get("error", {})
            except ValueError:
                err = {}
            raise APIError(
                err.get("code", "?"),
                err.get("message", r.text),
                r.status_code,
            )

        raise APIError("max_retries", "exhausted", status=503)
