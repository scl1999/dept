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
ROUTER_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
OPENAI_ENDPOINT = "https://api.openai.com/v1/responses"
OPENAI_CARD_VERSION = 3


class OpenAIRate(Record):
    input_per_million: Decimal
    cached_per_million: Decimal
    output_per_million: Decimal
    reservation_usd: Decimal = Field(gt=0)
    workers: int = Field(ge=1, le=8)


class OpenAISettings(Record):
    panel: str
    preflight: frozenset[str]
    region: str
    search_context_size: str
    search_usd: Decimal
    page_check: str
    rates: dict[str, OpenAIRate]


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
    openai: OpenAISettings | None = None

    @model_validator(mode="after")
    def validate_router(self) -> "Card":
        if self.endpoint not in {ROUTER_ENDPOINT, OPENAI_ENDPOINT}:
            raise ValueError("Unsupported model card endpoint")
        if (self.endpoint == OPENAI_ENDPOINT) != (self.openai is not None):
            raise ValueError("Direct OpenAI cards require OpenAI settings")
        if self.openai and set(self.openai.rates) != {model.id for model in self.models}:
            raise ValueError("Pin the rates and reservation for every direct OpenAI model")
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
        version = 2  # Preserve the legacy matrices and the illustrative dataset.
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


def openai_key() -> str:
    settings = dotenv_values(SECRETS_PATH) if SECRETS_PATH.is_file() else {}
    secret = SecretStr(os.environ.get("OPENAI_API_KEY") or settings.get("OPENAI_API_KEY") or "")
    if not re.fullmatch(r"\S{12,}", secret.get_secret_value()):
        raise ValueError("OpenAI API key is missing or invalid")
    return secret.get_secret_value()
