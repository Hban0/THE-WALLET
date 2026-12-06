import asyncio

import httpx
import pytest

from app.data.providers.api_sports import ApiSportsClient, ApiSportsError


def test_missing_key_and_unsafe_hosts_are_rejected():
    with pytest.raises(ApiSportsError, match="API_SPORTS_KEY"):
        ApiSportsClient("https://v3.football.api-sports.io", "")
    with pytest.raises(ApiSportsError, match="HTTPS api-sports.io"):
        ApiSportsClient("http://example.com", "secret")
    with pytest.raises(ApiSportsError, match="HTTPS api-sports.io"):
        ApiSportsClient("https://api-sports.io.attacker.example", "secret")


def test_status_check_sends_key_only_in_header_and_does_not_log_it():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(
            200,
            headers={"x-ratelimit-requests-remaining": "42"},
            json={"get": "status", "errors": {}, "response": {"account": {"email": "private"}}},
        )

    client = ApiSportsClient(
        "https://v3.football.api-sports.io", "test-secret-key",
        transport=httpx.MockTransport(handler),
    )
    result = asyncio.run(client.check_connection())
    assert result == {"connected": True, "daily_requests_remaining": 42}
    assert len(seen) == 1
    assert seen[0].url.path == "/status"
    assert seen[0].headers["x-apisports-key"] == "test-secret-key"
    assert "test-secret-key" not in str(result)
    assert "test-secret-key" not in str(seen[0].url)


def test_get_supports_sport_specific_query_params():
    def handler(request):
        assert request.url.path == "/fixtures"
        assert request.url.params["from"] == "2026-12-01"
        assert request.url.params["to"] == "2026-12-02"
        return httpx.Response(200, json={"errors": {}, "response": [{"fixture": {"id": 123}}]})

    client = ApiSportsClient(
        "https://v3.football.api-sports.io", "key",
        transport=httpx.MockTransport(handler),
    )
    payload = asyncio.run(client.get("fixtures", {"from": "2026-12-01", "to": "2026-12-02"}))
    assert payload["response"][0]["fixture"]["id"] == 123


def test_api_errors_are_sanitized():
    client = ApiSportsClient(
        "https://v3.football.api-sports.io", "secret",
        transport=httpx.MockTransport(lambda request: httpx.Response(
            200, json={"errors": {"token": "secret private details"}, "response": []}
        )),
    )
    with pytest.raises(ApiSportsError) as error:
        asyncio.run(client.get("status"))
    assert "secret" not in str(error.value)


def test_endpoint_path_cannot_override_the_configured_host():
    client = ApiSportsClient("https://v3.football.api-sports.io", "secret")
    with pytest.raises(ApiSportsError, match="endpoint path"):
        asyncio.run(client.get("https://example.com/steal"))
