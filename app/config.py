import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


def _admin_ids() -> frozenset[int]:
    raw = os.getenv("TELEGRAM_ADMIN_IDS", "")
    try:
        return frozenset(int(value.strip()) for value in raw.split(",") if value.strip())
    except ValueError as exc:
        raise ValueError("TELEGRAM_ADMIN_IDS must be comma-separated Telegram numeric user IDs") from exc


@dataclass(frozen=True)
class Settings:
    app_env: str = os.getenv("APP_ENV", "development")
    timezone: str = os.getenv("APP_TIMEZONE", "Europe/Brussels")
    database_path: Path = Path(os.getenv("DATABASE_PATH", "data/the_wallet.sqlite3"))
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    telegram_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_chat_id: str = os.getenv("TELEGRAM_CHAT_ID", "")
    vip_channel_id: str = os.getenv("VIP_CHANNEL_ID", "")
    telegram_admin_ids: frozenset[int] = _admin_ids()


settings = Settings()
