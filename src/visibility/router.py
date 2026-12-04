from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from time import monotonic
from typing import Any, Literal, Protocol

from openai import APIConnectionError, APIStatusError, OpenAI
from pydantic import Field, ValidationError

from visibility.config import Card
from visibility.domain import (
    BRANDS,
    Answer,
    Citation,
    Entity,
    Model,
    Prompt,
    Record,
    SourceType,
    canonical_url,
    cite,
    contains,
)


class Attribution(Record):
    index: int
    quote: str
    source_type: SourceType
    entities: tuple[Entity, ...]


class Classifications(Record):
    citations: tuple[Attribution, ...] = Field(max_length=24)


@dataclass(frozen=True)
class Receipt:
    body: dict[str, Any]
    status: int
    request_id: str | None
    ms: int
    headers_ms: int | None = None
    cost_source: Literal["reported", "estimated", "no_charge"] = "reported"

    @property
    def cost(self) -> Decimal | None:
        usage = self.body.get("usage") or {}
        try:
            value = Decimal(str(usage.get("cost")))
            return value if value.is_finite() and value >= 0 else None
        except InvalidOperation:
            return None


class RouterFailure(Exception):
    def __init__(self, code: str, receipt: Receipt, retry: bool) -> None:
        super().__init__(code)
        self.code = code
        self.receipt = receipt
        self.retry = retry


class Gateway(Protocol):
    def send(self, body: dict[str, Any]) -> Receipt: ...


class OpenRouter:
    def __init__(self, api_key: str, card: Card) -> None:
        self.client = OpenAI(
            api_key=api_key,
            base_url="https://openrouter.ai/api/v1",
            max_retries=0,
            timeout=card.timeout_seconds,
        )

    def send(self, body: dict[str, Any]) -> Receipt:
        start = monotonic()
        try:
            raw = self.client.chat.completions.with_raw_response.create(
                model=body["model"],
                messages=body["messages"],
                extra_body={
                    key: value for key, value in body.items() if key not in {"model", "messages"}
                },
            )
            elapsed = int((monotonic() - start) * 1000)
            payload = raw.http_response.json()
        except APIStatusError as failure:
            code = f"HTTP {failure.status_code}"
            ms = int((monotonic() - start) * 1000)
            request_id = failure.response.headers.get("x-request-id")
            receipt = Receipt({}, failure.status_code, request_id, ms)
            raise RouterFailure(
                code, receipt, failure.status_code in {408, 429, 500, 502, 503, 504}
            ) from failure
        except APIConnectionError as failure:
            receipt = Receipt({}, 0, None, int((monotonic() - start) * 1000))
            raise RouterFailure(failure.__class__.__name__, receipt, False) from failure
        except ValueError as failure:
            receipt = Receipt({}, 0, None, int((monotonic() - start) * 1000))
            raise RouterFailure("Invalid response JSON", receipt, False) from failure
        if not isinstance(payload, dict):
            raise RouterFailure(
                "Invalid response shape", Receipt({}, raw.status_code, None, elapsed), False
            )
        receipt = Receipt(payload, raw.status_code, raw.headers.get("x-request-id"), elapsed)
        if "error" in payload:
            data = payload["error"]
            provider_code = data.get("code") if isinstance(data, dict) else None
            raise RouterFailure(
                f"Provider response error {provider_code}",
                receipt,
                provider_code in {408, 429, 500, 502, 503, 504},
            )
        return receipt


def answer_request(prompt: Prompt, model: Model, card: Card) -> dict[str, Any]:
    search = {
        "engine": model.search,
        "max_results": card.max_search_results,
        "max_total_results": card.max_search_results * card.max_tool_rounds,
        "max_characters": 900,
    }
    return {
        "model": model.id,
        "messages": [
            {"role": "system", "content": card.system},
            {"role": "user", "content": prompt.text},
        ],
        "max_completion_tokens": card.max_output_tokens,
        "parallel_tool_calls": False,
        **(
            {"reasoning": {"effort": card.reasoning_effort, "exclude": True}}
            if card.reasoning_effort
            else {}
        ),
        "provider": {"allow_fallbacks": False, "data_collection": "deny"},
        "tools": [
            {"type": "openrouter:web_search", "parameters": search},
            {
                "type": "openrouter:web_fetch",
                "parameters": {"engine": model.fetch, "max_content_tokens": card.max_fetch_tokens},
            },
        ],
        "stop_server_tools_when": [
            {"type": "step_count_is", "step_count": card.max_tool_rounds},
            {"type": "max_cost", "max_cost_in_dollars": float(card.max_attempt_usd / 2)},
        ],
    }


LINK = re.compile(r"\[([^\]\n]*)\]\((https?://[^\s)]+)\)|(?<![\w/])(https?://[^\s)\]>]+)")


def local_sentence(text: str, position: int) -> str:
    start = max(text.rfind("\n", 0, position), text.rfind(". ", 0, position))
    return text[max(start + 1, position - 300) : position].strip(" .\n")


def answer_from_response(receipt: Receipt, model: Model) -> Answer:
    choices = receipt.body.get("choices") or []
    message = choices[0].get("message", {}) if choices and isinstance(choices[0], dict) else {}
    text = message.get("content") or ""
    if not isinstance(text, str) or not text.strip():
        raise RouterFailure("Empty answer", receipt, False)
    results: dict[str, Citation] = {}
    links: dict[str, Citation] = {}
    verified: set[str] = set()
    for match in LINK.finditer(text):
        raw_url = (match.group(2) or match.group(3)).rstrip(".,;")
        try:
            ref = cite(raw_url, match.group(1) or "", local_sentence(text, match.start()))
            links[canonical_url(raw_url)] = ref
        except (ValueError, ValidationError):
            continue
    for item in (message.get("annotations") or [])[:160]:
        data = item.get("url_citation", item) if isinstance(item, dict) else {}
        if not isinstance(data, dict) or not isinstance(data.get("url"), str):
            continue
        url = data["url"]
        title = data.get("title") or ""
        excerpt = data.get("content") or ""
        end = data.get("end_index")
        key = canonical_url(url)
        inline = links.get(key)
        if not isinstance(title, str) or not isinstance(excerpt, str):
            continue
        position = end if isinstance(end, int) and 0 < end <= len(text) else None
        attached = (
            position is not None
            or inline is not None
            or data.get("uncited") is False
            or (model.family == "Claude" and "uncited" not in data and bool(excerpt))
        )
        try:
            candidate = cite(
                url,
                title or (inline.title if inline else ""),
                excerpt
                or (inline.excerpt if inline else "")
                or (local_sentence(text, position) if position is not None else ""),
            )
        except (ValueError, ValidationError):
            continue
        # Hosted search may annotate every retrieved result. It counts as a citation only when
        # linked in the answer or when the provider supplies an in-answer position.
        results[key] = candidate
        if inline is not None or (attached and data.get("uncited") is not True):
            links[key] = candidate
            verified.add(key)
    valid_links = [ref for key, ref in links.items() if key in verified]
    return Answer(
        text=text[:50000],
        citations=tuple(valid_links[:80]),
        retrieved_results=tuple(ref.url for ref in results.values())[:100],
        provenance=f"OpenRouter API · {model.search} search requested · {model.fetch} fetch requested",
    )


def extractor_request(answer: Answer, card: Card) -> dict[str, Any]:
    import json

    refs = [
        {"index": i, "url": str(ref.url), "title": ref.title, "excerpt": ref.excerpt[:500]}
        for i, ref in enumerate(answer.citations[:16])
    ]
    # Use a flat explicit schema. OpenRouter forwards strict schemas to providers that support them.
    schema = Classifications.model_json_schema()
    for key in ("Attribution", "Entity"):
        model_schema = schema["$defs"][key]
        model_schema["required"] = list(model_schema["properties"])
        for property_schema in model_schema["properties"].values():
            property_schema.pop("default", None)
    return {
        "model": card.extractor_model,
        "messages": [
            {"role": "system", "content": card.extractor_system},
            {"role": "user", "content": json.dumps(refs, ensure_ascii=False)},
        ],
        "max_completion_tokens": card.max_output_tokens,
        "provider": {
            "allow_fallbacks": False,
            "require_parameters": True,
            "data_collection": "deny",
        },
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "citation_attribution",
                "strict": True,
                "schema": schema,
            },
        },
    }


def apply_extractor(answer: Answer, receipt: Receipt) -> Answer:
    try:
        parsed = Classifications.model_validate_json(
            receipt.body["choices"][0]["message"]["content"]
        )
    except (KeyError, IndexError, TypeError, ValidationError) as failure:
        raise RouterFailure("Invalid classification output", receipt, False) from failure
    refs = list(answer.citations)
    seen: set[int] = set()
    for item in parsed.citations:
        if item.index in seen or not 0 <= item.index < min(len(refs), 16):
            continue
        seen.add(item.index)
        ref = refs[item.index]
        local = f"{ref.title} {ref.excerpt[:500]}"
        if len(item.quote.strip()) < 4 or item.quote.casefold() not in local.casefold():
            continue
        valid = tuple(
            entity
            for entity in item.entities
            if (
                contains(local, entity.product) if entity.product else contains(local, entity.brand)
            )
        )
        corrected = cite(str(ref.url), ref.title, ref.excerpt)
        merged = {
            (entity.brand.casefold(), (entity.product or "").casefold()): entity
            for entity in (*valid, *corrected.entities)
        }
        refs[item.index] = ref.model_copy(
            update={
                "entities": tuple(merged.values()),
                "source_type": item.source_type,
                "attribution": "structured" if merged else "unattributed",
            }
        )
    return answer.model_copy(update={"citations": tuple(refs)})


def normalize_entity(entity: Entity) -> Entity:
    brand = next(
        (name for name in BRANDS if name.casefold() == entity.brand.casefold()), entity.brand
    )
    family = next(
        (
            name
            for name in BRANDS.get(brand, ())
            if entity.product and contains(entity.product, name)
        ),
        entity.product,
    )
    return entity.model_copy(update={"brand": brand, "product": family})
