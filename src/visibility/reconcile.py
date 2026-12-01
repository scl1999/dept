from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

import httpx
from psycopg.types.json import Jsonb

from visibility.storage import Store


def amount(value: Any) -> Decimal | None:
    try:
        parsed = Decimal(str(value))
        return parsed if parsed.is_finite() and parsed >= 0 else None
    except InvalidOperation:
        return None


def reconcile(store: Store, scan: UUID, key: str, limit: int = 100) -> dict[str, int]:
    with store.connect() as conn:
        pending = conn.execute(
            """SELECT a.id,a.generation_id FROM llm_audit.llm_attempts a
            JOIN llm_audit.agent_runs r ON r.id=a.agent_run_id JOIN visibility.cell c ON c.turn_id=r.turn_id
            WHERE c.scan_id=%s AND a.generation_id IS NOT NULL AND a.accounted_by_attempt_id IS NULL
              AND (a.cost_quality <> 'reconciled' OR a.upstream_id IS NULL)
            ORDER BY a.sent_at LIMIT %s""",
            (scan, limit),
        ).fetchall()
    summary = {"inspected": len(pending), "updated": 0, "unavailable": 0}
    with httpx.Client(timeout=10, headers={"Authorization": f"Bearer {key}"}) as client:
        for item in pending:
            try:
                response = client.get(
                    "https://openrouter.ai/api/v1/generation", params={"id": item["generation_id"]}
                )
                raw = response.raise_for_status().json()["data"]
            except (httpx.HTTPError, ValueError, KeyError):
                summary["unavailable"] += 1
                continue
            if not isinstance(raw, dict) or raw.get("id") != item["generation_id"]:
                summary["unavailable"] += 1
                continue
            update_observation(store, item["id"], raw)
            summary["updated"] += 1
    return summary


def update_observation(store: Store, attempt: UUID, raw: dict[str, Any]) -> None:
    cost = amount(raw.get("total_cost"))
    timing_and_tools = {
        key: raw[key]
        for key in (
            "latency",
            "generation_time",
            "moderation_latency",
            "num_fetches",
            "num_search_results",
            "web_search_engine",
            "native_tokens_completion_images",
            "num_input_audio_prompt",
            "is_byok",
        )
        if key in raw
    }
    with store.connect() as conn:
        conn.execute(
            """UPDATE llm_audit.llm_attempts SET
            usage_history=usage_history || jsonb_build_array(jsonb_build_object('observed_at',now(),'usage',usage_details,
                'input_tokens',input_tokens,'output_tokens',output_tokens,'total_tokens',total_tokens)),
            usage_details=usage_details || %s,
            input_tokens=coalesce(%s,input_tokens),output_tokens=coalesce(%s,output_tokens),
            reasoning_tokens=coalesce(%s,reasoning_tokens),cache_read_tokens=coalesce(%s,cache_read_tokens),
            upstream_id=coalesce(%s,upstream_id),provider=coalesce(%s,provider),
            openrouter_request_id=coalesce(%s,openrouter_request_id),
            cost_history=CASE WHEN %s THEN cost_history || jsonb_build_array(jsonb_build_object(
                'observed_at',now(),'cost_usd',cost_usd,'cost_quality',cost_quality)) ELSE cost_history END,
            cost_usd=coalesce(%s,cost_usd),cost_quality=CASE WHEN %s THEN 'reconciled' ELSE cost_quality END,
            reservation_released_at=CASE WHEN %s THEN coalesce(reservation_released_at,now()) ELSE reservation_released_at END
            WHERE id=%s AND accounted_by_attempt_id IS NULL""",
            (
                Jsonb({"generation_endpoint": timing_and_tools}),
                raw.get("native_tokens_prompt"),
                raw.get("native_tokens_completion"),
                raw.get("native_tokens_reasoning"),
                raw.get("native_tokens_cached"),
                raw.get("upstream_id"),
                raw.get("provider_name"),
                raw.get("request_id"),
                cost is not None,
                cost,
                cost is not None,
                cost is not None,
                attempt,
            ),
        )


def assign_fx(store: Store, effective: date, rate: Decimal, source: str) -> int:
    with store.connect() as conn:
        row = conn.execute(
            """INSERT INTO llm_audit.fx_rates(gbp_per_usd,effective_at,observed_at,source,source_ref)
            VALUES (%s,%s,now(),%s,%s) RETURNING id""",
            (rate, effective, source, str(effective)),
        ).fetchone()
        assert row is not None
        return conn.execute(
            """UPDATE llm_audit.llm_attempts SET fx_rate_id=%s
            WHERE sent_at::date=%s AND fx_rate_id IS NULL AND cost_usd > 0
              AND accounted_by_attempt_id IS NULL""",
            (row["id"], effective),
        ).rowcount
