"""Small, secret-safe HTTP client for API-Sports' per-sport REST APIs.

This client intentionally exposes raw endpoint responses. Sport APIs have different
schemas; mapping fixtures into the application's common contract needs sport-specific
decisions and must not imply that coverage or predictions are available.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import re
from urllib.parse import urlsplit

import httpx

from app.config import settings

log = logging.getLogger(__name__)


class ApiSportsError(RuntimeError):
    """A sanitized API-Sports configuration or request failure."""


class ApiSportsClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout_seconds: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = self._validate_base_url(base_url)
        if not api_key or not api_key.strip():
            raise ApiSportsError("API_SPORTS_KEY is not configured")
        self._api_key = api_key.strip()
        self.timeout_seconds = timeout_seconds
        self.transport = transport
        self._daily_requests_remaining: int | None = None

    @staticmethod
    def _validate_base_url(base_url: str) -> str:
        try:
            parsed = urlsplit(base_url.strip())
            host = (parsed.hostname or "").lower()
        except ValueError:
            raise ApiSportsError("API-Sports base URL must be an HTTPS api-sports.io host") from None
        if (
            parsed.scheme != "https"
            or not (host == "api-sports.io" or host.endswith(".api-sports.io"))
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ApiSportsError("API-Sports base URL must be an HTTPS api-sports.io host")
        path = parsed.path.rstrip("/")
        return f"https://{host}{path}"

    @classmethod
    def for_sport(cls, sport: str) -> "ApiSportsClient":
        key = sport.strip().lower()
        base_url = settings.api_sports_base_urls.get(key)
        if not base_url:
            raise ApiSportsError(f"No API-Sports base URL configured for {key or 'this sport'}")
        return cls(base_url, settings.api_sports_key)

    async def get(self, endpoint: str, params: dict[str, object] | None = None) -> dict:
        path = endpoint.strip().strip("/")
        if not path or not re.fullmatch(r"[A-Za-z0-9_/-]+", path):
            raise ApiSportsError("API-Sports endpoint path is invalid")
        url = f"{self.base_url}/{path}"
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                transport=self.transport,
                follow_redirects=False,
            ) as client:
                response = await client.get(url, params=params, headers={"x-apisports-key": self._api_key})
        except httpx.HTTPError as exc:
            log.warning("API-Sports request failed (%s)", type(exc).__name__)
            raise ApiSportsError(f"API-Sports request failed ({type(exc).__name__})") from None

        if response.status_code == 204:
            self._daily_requests_remaining = None
            return {"response": [], "errors": {}}
        value = response.headers.get("x-ratelimit-requests-remaining")
        self._daily_requests_remaining = int(value) if value and value.isdigit() else None
        if response.status_code < 200 or response.status_code >= 300:
            log.warning("API-Sports returned HTTP %s", response.status_code)
            raise ApiSportsError(f"API-Sports returned HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError:
            raise ApiSportsError("API-Sports returned a non-JSON response") from None
        if not isinstance(payload, dict):
            raise ApiSportsError("API-Sports returned an unexpected response shape")
        if payload.get("errors"):
            # Do not include provider error text: it can contain request/account details.
            raise ApiSportsError("API-Sports reported an API or subscription error")
        return payload

    async def check_connection(self) -> dict[str, int | bool | None]:
        await self.get("status")
        return {"connected": True, "daily_requests_remaining": self._daily_requests_remaining}


async def _check_configured_sport(sport: str) -> bool:
    try:
        client = ApiSportsClient.for_sport(sport)
        result = await client.check_connection()
    except ApiSportsError as exc:
        print(f"API-Sports : {exc}")
        return False
    remaining = result["daily_requests_remaining"]
    quota = f"; requêtes restantes aujourd'hui : {remaining}" if remaining is not None else ""
    print(f"API-Sports ({sport}) : connexion vérifiée{quota}.")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Vérifier la connexion API-Sports sans afficher la clé.")
    parser.add_argument("--sport", help="Nom configuré dans API_SPORTS_BASE_URLS (ex. football).")
    args = parser.parse_args()
    sports = [args.sport.strip().lower()] if args.sport else sorted(settings.api_sports_base_urls)
    if not sports:
        parser.error("Configurez API_SPORTS_BASE_URLS et API_SPORTS_KEY dans l'environnement avant le test.")
    results = [asyncio.run(_check_configured_sport(sport)) for sport in sports]
    if not all(results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
