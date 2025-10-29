"""Configuration helpers for the Discord Uber Eats bot."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

from dotenv import load_dotenv


def _env_bool(key: str, default: bool = False) -> bool:
    raw = os.getenv(key)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


@dataclass(slots=True)
class Settings:
    discord_token: str
    uber_email: str
    uber_password: str
    uber_totp_secret: Optional[str]
    uber_state_path: str
    uber_auto_apply_promos: bool
    uber_payment_label: Optional[str]
    default_delivery_address: Optional[str]


def load_settings() -> Settings:
    load_dotenv()
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise RuntimeError("DISCORD_TOKEN is not set. Provide your bot token in the environment.")

    email = os.getenv("UBER_EMAIL")
    password = os.getenv("UBER_PASSWORD")
    if not email or not password:
        raise RuntimeError(
            "UBER_EMAIL and UBER_PASSWORD must be provided so the bot can log into Uber Eats."
        )

    state_path = os.getenv("UBER_STATE_PATH", "state/uber_state.json")

    return Settings(
        discord_token=token,
        uber_email=email,
        uber_password=password,
        uber_totp_secret=os.getenv("UBER_TOTP_SECRET"),
        uber_state_path=state_path,
        uber_auto_apply_promos=_env_bool("UBER_AUTO_APPLY_PROMOS", default=True),
        uber_payment_label=os.getenv("UBER_PAYMENT_LABEL"),
        default_delivery_address=os.getenv("DEFAULT_DELIVERY_ADDRESS"),
    )
