import os
import re
from decimal import Decimal
from pathlib import Path

import yaml
from dotenv import dotenv_values
from pydantic import Field, SecretStr, model_validator

from visibility.domain import Model, Record

ROOT = Path(__file__).resolve().parents[2]
CARD_DIR = ROOT / "config/agents/visibility"
SECRETS_PATH = Path("/home/sam/.local_secrets/.env")


class Card(Record):
    agent_key: str
    version: int = Field(ge=1)
    schema_version: int = Field(ge=1)
    endpoint: str
    reasoning_effort: str | None = None
    eval_suite: str
    system: str
    extractor_system: str
    extractor_model: str
    models: tuple[Model, ...]
    max_attempts: int = Field(ge=1, le=5)
    timeout_seconds: int = Field(ge=1, le=120)
    max_output_tokens: int = Field(ge=128, le=4000)
    max_tool_rounds: int = Field(ge=1, le=5)
    context_tokens: int = Field(ge=4000, le=131072)
    max_search_results: int = Field(ge=1, le=10)
    max_fetch_tokens: int = Field(ge=128, le=3000)
    max_attempt_usd: Decimal = Field(gt=0, le=1)
    max_extractor_usd: Decimal = Field(gt=0, le=1)

    @model_validator(mode="after")
    def validate_router(self) -> "Card":
        if self.endpoint != "https://openrouter.ai/api/v1/chat/completions":
            raise ValueError("This model card requires the OpenRouter Chat Completions endpoint")
        if len({model.key for model in self.models}) != len(self.models):
            raise ValueError("Model keys must be unique")
        if any(bool(model.id) == bool(model.unavailable) for model in self.models):
            raise ValueError("Each model requires an API ID or an unavailable reason")
        if self.context_tokens < self.max_output_tokens + self.max_tool_rounds * (
            self.max_fetch_tokens + self.max_search_results * 300
        ):
            raise ValueError("Card context must reserve space for search, fetch and output")
        return self


def card_path(version: int) -> Path:
    return CARD_DIR / f"v{version}.yaml"


def load_card(version: int | None = None) -> Card:
    if version is None:
        version = max(int(path.stem[1:]) for path in CARD_DIR.glob("v[0-9]*.yaml"))
    card = Card.model_validate(yaml.safe_load(card_path(version).read_text()))
    if card.version != version:
        raise ValueError("Card filename must match its version")
    return card


def db_url() -> str:
    return os.environ.get(
        "VISIBILITY_DATABASE_URL",
        "postgresql://visibility:local-development-only@127.0.0.1:55432/visibility",
    )


def router_key() -> str:
    settings = dotenv_values(SECRETS_PATH) if SECRETS_PATH.is_file() else {}
    value = os.environ.get("OPENROUTER_API_KEY_SCL") or settings.get("OPENROUTER_API_KEY_SCL")
    secret = SecretStr(value or "").get_secret_value()
    if not re.fullmatch(r"\S{12,}", secret):
        raise ValueError("Set OPENROUTER_API_KEY_SCL in the environment or local secrets file")
    return secret
