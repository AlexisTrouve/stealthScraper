"""
API client for target platform.
Direct HTTP interactions with the backend API.
Used after authentication for programmatic access.
"""

import logging
from typing import Dict, Optional

import aiohttp

logger = logging.getLogger(__name__)

# API base URL for the target platform
DEFAULT_API_BASE = "https://api.acme-api.example.com/v1"


class StealthAPIClient:
    """
    Async HTTP client for target platform API.
    Handles authenticated API requests with Bearer token.
    """

    def __init__(self, base_url: str = DEFAULT_API_BASE, api_token: Optional[str] = None):
        self.base_url = base_url.rstrip("/")
        self.api_token = api_token
        self.session: Optional[aiohttp.ClientSession] = None

    async def __aenter__(self):
        self.session = aiohttp.ClientSession()
        return self

    async def __aexit__(self, *args):
        if self.session:
            await self.session.close()

    def _headers(self) -> Dict[str, str]:
        headers = {
            "User-Agent": "stealthScraper/1.0",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if self.api_token:
            headers["Authorization"] = f"Bearer {self.api_token}"
        return headers

    # ── Generic request ────────────────────────────────────────────

    async def _request(self, method: str, path: str, **kwargs) -> Optional[Dict]:
        """
        Make an authenticated API request.

        Returns parsed JSON dict or None on error.
        """
        if not self.session:
            raise RuntimeError("Client not initialized — use 'async with StealthAPIClient() as client:'")

        url = f"{self.base_url}/{path.lstrip('/')}"
        headers = self._headers()

        try:
            async with self.session.request(method, url, headers=headers, **kwargs) as resp:
                logger.debug(f"{method} {url} -> {resp.status}")

                if resp.status == 401:
                    logger.error("Unauthorized — token may be invalid or expired")
                    return None
                if resp.status == 403:
                    logger.error("Forbidden — insufficient permissions")
                    return None
                if resp.status == 404:
                    logger.error(f"Not found: {url}")
                    return None
                if resp.status >= 500:
                    logger.error(f"Server error {resp.status} on {url}")
                    return None

                resp.raise_for_status()

                # Some endpoints may return empty body
                text = await resp.text()
                if not text.strip():
                    return {}

                return await resp.json(content_type=None)

        except aiohttp.ClientError as e:
            logger.error(f"Request failed: {e}")
            return None

    async def get(self, path: str, **kwargs) -> Optional[Dict]:
        return await self._request("GET", path, **kwargs)

    async def post(self, path: str, **kwargs) -> Optional[Dict]:
        return await self._request("POST", path, **kwargs)

    async def put(self, path: str, **kwargs) -> Optional[Dict]:
        return await self._request("PUT", path, **kwargs)

    async def delete(self, path: str, **kwargs) -> Optional[Dict]:
        return await self._request("DELETE", path, **kwargs)

    # ── Endpoint methods ───────────────────────────────────────────

    async def get_account_info(self) -> Optional[Dict]:
        """Fetch account information via API."""
        # Try common API patterns
        for path in ["account", "me", "user", "profile", "v1/account", "v1/me", "v1/user"]:
            result = await self.get(path)
            if result is not None:
                return result
        return None

    async def get_token_usage(self) -> Optional[Dict]:
        """Get token/API usage statistics."""
        for path in ["usage", "tokens/usage", "v1/usage", "v1/tokens/usage", "billing/usage", "stats"]:
            result = await self.get(path)
            if result is not None:
                return result
        return None

    async def list_tokens(self) -> Optional[Dict]:
        """List all API tokens."""
        for path in ["tokens", "api-tokens", "v1/tokens", "v1/api-tokens", "keys"]:
            result = await self.get(path)
            if result is not None:
                return result
        return None

    async def create_token(self, name: str = "stealthScraper") -> Optional[Dict]:
        """Create a new API token via the API."""
        for path in ["tokens", "api-tokens", "v1/tokens", "v1/api-tokens", "keys"]:
            result = await self.post(path, json={"name": name})
            if result is not None:
                return result
        return None

    async def add_funds(self, amount: float) -> Optional[Dict]:
        """Add funds to account via API."""
        for path in ["billing/add-funds", "credits", "v1/billing/add-funds", "v1/credits", "funds", "payment"]:
            result = await self.post(path, json={"amount": amount})
            if result is not None:
                return result
        return None

    async def discover_endpoints(self) -> Dict[str, Optional[Dict]]:
        """
        Probe common API endpoints to discover what's available.
        Returns a map of endpoint -> response (or None if 404/error).
        """
        endpoints = [
            "",  # API root
            "health",
            "status",
            "docs",
            "openapi.json",
            "swagger.json",
            "v1",
            "v1/docs",
            "account",
            "me",
            "user",
            "tokens",
            "usage",
            "billing",
            "models",
            "keys",
            "stats",
        ]

        results = {}
        for ep in endpoints:
            result = await self.get(ep)
            status = "OK" if result is not None else "NOT FOUND"
            results[ep] = result
            if result is not None:
                logger.info(f"  API /{ep} -> {status}: {list(result.keys()) if isinstance(result, dict) else type(result).__name__}")
            else:
                logger.debug(f"  API /{ep} -> {status}")

        return results
