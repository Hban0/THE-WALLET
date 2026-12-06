import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


def _admin_ids() -> frozenset[int]:
    raw = os.getenv("TELEGRAM_ADMIN_IDS", "")
    try:
        return frozenset(int(value.strip()) for value in raw.split(",") if value.strip())
    except ValueError as exc:
        raise ValueError("TELEGRAM_ADMIN_IDS must be comma-separated Telegram numeric user IDs") from exc


def _api_sports_base_urls() -> dict[str, str]:
    """Parse sport=HTTPS API host pairs without reading or logging the API key."""
    raw = os.getenv("API_SPORTS_BASE_URLS", "")
    endpoints: dict[str, str] = {}
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        sport, separator, url = item.partition("=")
        sport, url = sport.strip().lower(), url.strip()
        if not separator or not sport or not url:
            raise ValueError("API_SPORTS_BASE_URLS must use comma-separated sport=https://host pairs")
        if sport in endpoints:
            raise ValueError(f"Duplicate API-Sports endpoint for {sport}")
        endpoints[sport] = url
    return endpoints


@dataclass(frozen=True)
class Settings:
    app_env: str = os.getenv("APP_ENV", "development")
    timezone: str = os.getenv("APP_TIMEZONE", "Europe/Brussels")
    database_path: Path = Path(os.getenv("DATABASE_PATH", "data/the_wallet.sqlite3"))
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    telegram_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_chat_id: str = os.getenv("TELEGRAM_CHAT_ID", "")
    vip_channel_id: str = os.getenv("VIP_CHANNEL_ID", "")
    normal_channel_id: str = os.getenv("NORMAL_CHANNEL_ID", "")
    publication_enabled: bool = os.getenv("TELEGRAM_PUBLISH_ENABLED", "false").strip().lower() in {"1", "true", "yes"}
    telegram_admin_ids: frozenset[int] = _admin_ids()
    api_sports_key: str = os.getenv("API_SPORTS_KEY", "")
    api_sports_base_urls: dict[str, str] = field(default_factory=_api_sports_base_urls)


settings = Settings()
