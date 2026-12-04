"""Direct Responses API shopping scans and redacted web-tool receipts."""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from time import monotonic
from typing import Any

from openai import APIConnectionError, APIStatusError, OpenAI
from pydantic import HttpUrl, ValidationError

from visibility.config import ROOT, Card, OpenAIRate, OpenAISettings
from visibility.domain import Answer, Model, Prompt, Record, Snapshot, canonical_url
from visibility.router import LINK, Receipt, RouterFailure, answer_from_response

TRENDS = HttpUrl(
    "https://trends.google.com/trends/explore?geo=US"
    "&q=carpet%20cleaner,upholstery%20cleaner,vacuum%20mop,steam%20mop,pet%20hair%20vacuum"
)
STAMP = re.compile(r'"answer"\s*:\s*"')
TRANSIENT_HTTP = {408, 429, 500, 502, 503, 504}


class ShoppingReply(Record):
    answer: str


def read_panel(settings: OpenAISettings) -> tuple[tuple[Prompt, ...], frozenset[str]]:
    with (ROOT / settings.panel).open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, strict=True))
    if (
        len(rows) != 48
        or len({row["key"] for row in rows}) != 48
        or any(None in row or row["page_check"] not in ("true", "false") for row in rows)
    ):
        raise ValueError("Expected 48 unique shopping prompts with a page-check flag")
    checked = frozenset(row["key"] for row in rows if row["page_check"] == "true")
    if len(checked) != 12 or sum(row["key"].startswith("baseline-") for row in rows) != 3:
        raise ValueError("Expected three pilot controls and twelve paired page checks")
    return (
        tuple(
            Prompt(
                key=row["key"],
                text=row["question"],
                category=row["category"],
                intent="discover",
                evidence=() if row["key"].startswith("baseline-") else (TRENDS,),
                basis=(
                    "Original live pilot question"
                    if row["key"].startswith("baseline-")
                    else "Shopper wording based on Google Trends related queries"
                ),
            )
            for row in rows
        ),
        checked,
    )


def request_body(prompt: Prompt, model: Model, card: Card, page_check: bool) -> dict[str, Any]:
    settings = card.openai
    assert settings is not None
    return {
        "model": model.id,
        "instructions": card.system + ("\n\n" + settings.page_check if page_check else ""),
        "input": prompt.text,
        "reasoning": {"effort": card.reasoning_effort},
        "tools": [
            {
                "type": "web_search",
                "search_context_size": settings.search_context_size,
                "user_location": {"type": "approximate", "country": settings.region},
            }
        ],
        "tool_choice": "required",
        "include": ["web_search_call.action.sources"],
        "max_tool_calls": card.max_tool_rounds,
        "max_output_tokens": card.max_output_tokens,
        "text": {
            "format": {
                "type": "json_schema",
                "name": "shopping_answer",
                "schema": ShoppingReply.model_json_schema(),
                "strict": True,
            }
        },
        "service_tier": "default",
        "store": False,
        "truncation": "disabled",
    }


def url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return str(HttpUrl(value))
    except ValidationError:
        return None


def objects(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, list):
        yield from (item for item in value if isinstance(item, dict))


def decoded_position(raw: str, position: Any, text: str) -> int | None:
    match = STAMP.search(raw)
    if match is None or not isinstance(position, int) or position <= match.end():
        return None
    # An offset can land on the closing quote or the closing JSON brace.
    for end in range(min(position, len(raw)), max(match.end(), position - 8), -1):
        try:
            prefix = json.loads('"' + raw[match.end() : end] + '"')
        except ValueError:
            continue
        if isinstance(prefix, str) and text.startswith(prefix):
            return len(prefix)
    return None


def text_with_citations(
    raw: str, native: list[dict[str, Any]]
) -> tuple[str, str, list[dict[str, Any]]]:
    text = ShoppingReply.model_validate_json(raw).answer.strip()
    linked = {
        canonical_url((match.group(2) or match.group(3)).rstrip(".,;"))
        for match in LINK.finditer(text)
    }
    insertions: dict[int, list[str]] = {}
    annotations = []
    for citation in native:
        href = url(citation.get("url"))
        if href is None:
            continue
        position = decoded_position(raw, citation.get("end_index"), text)
        item = {
            "url": href,
            "title": citation.get("title") or "",
            "start_index": citation.get("start_index"),
            "end_index": citation.get("end_index"),
            "uncited": False,
        }
        if position is not None and position > 0:
            item["content"] = text[max(0, position - 280) : position]
        annotations.append(item)
        key = canonical_url(href)
        if position is not None and key not in linked:
            label = re.sub(r"[\[\]\n]", "", str(item["title"] or HttpUrl(href).host))[:90]
            insertions.setdefault(position, []).append(f"[{label}]({href})")
            linked.add(key)
    rendered = text
    for position, links in sorted(insertions.items(), reverse=True):
        rendered = rendered[:position] + " " + " ".join(links) + rendered[position:]
    return text, rendered, annotations


def usage_cost(
    usage: dict[str, Any], completed_searches: int, rates: OpenAIRate, settings: OpenAISettings
) -> dict[str, Any]:
    inputs, outputs = usage.get("input_tokens"), usage.get("output_tokens")
    if not isinstance(inputs, int) or not isinstance(outputs, int):
        return {}
    inputs_details = usage.get("input_tokens_details") or {}
    cached = inputs_details.get("cached_tokens") or 0
    written = inputs_details.get("cache_write_tokens") or 0
    cache_details = inputs_details.get("cache_write_tokens_details") or {}
    written_12h = cache_details.get("ttl_12h_tokens") or 0
    output_factor = Decimal("1.5") if inputs > 272000 else Decimal(1)
    input_factor = 2 if inputs > 272000 else 1
    token_cost = (
        (
            (inputs - cached + written * Decimal("0.25") + written_12h * Decimal("1.25"))
            * rates.input_per_million
            + cached * rates.cached_per_million
        )
        * input_factor
        + outputs * rates.output_per_million * output_factor
    ) / Decimal(1000000)
    # Prefer the provider's billable call counter when present.
    tool_usage = usage.get("tool_usage") or {}
    reported = (tool_usage.get("web_search") or usage.get("web_search") or {}).get("num_requests")
    count = reported if isinstance(reported, int) else completed_searches
    tool_cost = Decimal(count) * settings.search_usd
    return {
        "prompt_tokens": inputs,
        "completion_tokens": outputs,
        "total_tokens": usage.get("total_tokens"),
        "prompt_tokens_details": {"cached_tokens": cached, "cache_write_tokens": written},
        "completion_tokens_details": usage.get("output_tokens_details") or {},
        "cost": str(token_cost + tool_cost),
        "openai_billing": {
            "model_usd": str(token_cost),
            "web_search_usd": str(tool_cost),
            "billable_search_requests": count,
            "search_count_source": "provider usage"
            if isinstance(reported, int)
            else "search actions",
        },
    }


def normalize(payload: dict[str, Any], settings: OpenAISettings, model: str) -> dict[str, Any]:
    actions = []
    annotations: list[dict[str, Any]] = []
    source_refs: list[dict[str, Any]] = []
    message_items: list[dict[str, Any]] = []
    for item in objects(payload.get("output")):
        if item.get("type") == "web_search_call":
            metadata = item.get("action") or {}
            action = {"id": item.get("id"), "status": item.get("status"), **metadata}
            actions.append(action)
            for source in objects(action.get("sources")):
                href = url(source.get("url"))
                if href:
                    source_refs.append(
                        {"url": href, "title": source.get("title") or "", "uncited": True}
                    )
        elif item.get("type") == "message":
            message_items.extend(objects(item.get("content")))
    raw = "".join(
        str(item.get("text") or "") for item in message_items if item.get("type") == "output_text"
    )
    native = [
        annotation
        for part in message_items
        for annotation in objects(part.get("annotations"))
        if annotation.get("type") == "url_citation"
    ]
    original, rendered = "", ""
    if raw:
        try:
            original, rendered, annotations = text_with_citations(raw, native)
        except ValidationError:
            # Preserve the receipt and usage even if the provider cut off structured output.
            pass
    usage = dict(payload.get("usage") or {})
    if payload.get("tool_usage"):
        usage["tool_usage"] = payload["tool_usage"]
    billing = usage_cost(
        usage,
        sum(action.get("type") == "search" for action in actions),
        settings.rates[model],
        settings,
    )
    billing["openai_web_actions"] = actions
    return {
        "id": payload.get("id"),
        "model": payload.get("model"),
        "provider": "OpenAI direct",
        "usage": billing,
        "openai_output_text": raw,
        "openai_original_answer": original,
        "choices": [
            {
                "finish_reason": (payload.get("incomplete_details") or {}).get("reason")
                or payload.get("status"),
                "message": {"content": rendered, "annotations": [*source_refs, *annotations]},
            }
        ],
    }


class OpenAIGateway:
    def __init__(self, key: str, card: Card) -> None:
        assert card.openai is not None
        self.settings = card.openai
        self.client = OpenAI(
            api_key=key,
            base_url="https://api.openai.com/v1",
            timeout=card.timeout_seconds,
            max_retries=0,
        )

    def close(self) -> None:
        self.client.close()

    def send(self, body: dict[str, Any]) -> Receipt:
        start = monotonic()
        try:
            raw = self.client.responses.with_raw_response.create(
                model=body["model"],
                input=body["input"],
                extra_body={
                    key: value for key, value in body.items() if key not in {"model", "input"}
                },
            )
            payload = raw.http_response.json()
        except APIStatusError as failure:
            rejected = 400 <= failure.status_code < 500 and failure.status_code != 408
            receipt = Receipt(
                {"provider": "OpenAI direct", **({"usage": {"cost": "0"}} if rejected else {})},
                failure.status_code,
                failure.response.headers.get("x-request-id"),
                int((monotonic() - start) * 1000),
                cost_source="no_charge",
            )
            code = str(failure.code or "")
            retry = failure.status_code in TRANSIENT_HTTP and code not in {
                "insufficient_quota",
                "billing_hard_limit_reached",
                "billing_not_active",
            }
            if not re.fullmatch(r"[A-Za-z0-9_]{1,80}", code):
                code = ""
            raise RouterFailure(
                f"HTTP {failure.status_code}" + (f" ({code})" if code else ""), receipt, retry
            ) from failure
        except APIConnectionError as failure:
            # An ambiguous timeout can still have incurred a charge.
            raise RouterFailure(
                type(failure).__name__,
                Receipt({}, 0, None, int((monotonic() - start) * 1000)),
                False,
            ) from failure
        elapsed = int((monotonic() - start) * 1000)
        if not isinstance(payload, dict):
            raise RouterFailure(
                "Invalid OpenAI response", Receipt({}, raw.status_code, None, elapsed), False
            )
        normalized = normalize(payload, self.settings, body["model"])
        return Receipt(
            normalized,
            raw.status_code,
            raw.headers.get("x-request-id"),
            elapsed,
            cost_source="estimated",
        )


def answer_from_openai(
    receipt: Receipt, model: Model, page_check: bool, observed_at: datetime
) -> Answer:
    answer = answer_from_response(receipt, model)
    actions = list(objects((receipt.body.get("usage") or {}).get("openai_web_actions")))
    searches = sum(item.get("type") == "search" for item in actions)
    opens = sum(item.get("type") == "open_page" for item in actions)
    finds = sum(item.get("type") == "find_in_page" for item in actions)
    mode = "page opening requested" if page_check else "standard web search"
    return answer.model_copy(
        update={
            "observed_at": observed_at.isoformat(),
            "provenance": f"OpenAI Responses API · {mode} · {searches} searches · {opens} page opens · {finds} in-page finds",
        }
    )


def page_check_plan(snapshot: Snapshot, checked: frozenset[str]) -> Snapshot:
    return snapshot.model_copy(
        update={
            "cells": (
                *snapshot.cells,
                *(
                    cell.model_copy(update={"repeat_no": 2})
                    for cell in snapshot.cells
                    if cell.prompt_key in checked
                ),
            )
        }
    )
