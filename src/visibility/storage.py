from __future__ import annotations

import hashlib
import json
import subprocess
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import DictRow, dict_row
from psycopg.types.json import Jsonb

from visibility.config import ROOT, Card, card_path, load_card
from visibility.domain import Cell, Model, Page, Prompt, Snapshot, canonical_url
from visibility.router import Receipt


def commit_id() -> str:
    process = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    return process.stdout.strip() or "local"


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


@dataclass(frozen=True)
class Trace:
    conversation: UUID
    turn: UUID
    trace_id: UUID
    run: UUID


class Store:
    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def connect(self) -> psycopg.Connection[DictRow]:
        return psycopg.connect(
            self.dsn,
            connect_timeout=3,
            row_factory=dict_row,
            options="-c timezone=UTC -c statement_timeout=15000",
        )

    def migrate(self) -> None:
        with self.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(52071420)")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS public.visibility_migration (name text PRIMARY KEY, sha text NOT NULL)"
            )
            for path in sorted((ROOT / "migrations").glob("*.sql")):
                sql = path.read_bytes()
                sha = digest(sql)
                prior = conn.execute(
                    "SELECT sha FROM public.visibility_migration WHERE name=%s", (path.name,)
                ).fetchone()
                if prior:
                    if prior["sha"] != sha:
                        raise ValueError(f"Migration drift for {path.name}")
                    continue
                conn.execute(sql.decode(), prepare=False)
                conn.execute(
                    "INSERT INTO public.visibility_migration VALUES (%s,%s)", (path.name, sha)
                )

    def register(self, card: Card) -> int:
        identifier = 0
        for version in range(1, card.version + 1):
            identifier = self._register_version(load_card(version))
        return identifier

    def _register_version(self, card: Card) -> int:
        path = card_path(card.version)
        source = path.read_bytes()
        sha = digest(source)
        with self.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s)::bigint)", (card.agent_key,))
            row = conn.execute(
                "SELECT id,yaml_sha256 FROM llm_audit.llm WHERE agent_key=%s AND version=%s",
                (card.agent_key, card.version),
            ).fetchone()
            if row:
                if row["yaml_sha256"] != sha:
                    raise ValueError("Model card drift. Add a new card version.")
                return int(row["id"])
            count = conn.execute(
                "SELECT coalesce(max(version),0) AS v FROM llm_audit.llm WHERE agent_key=%s",
                (card.agent_key,),
            ).fetchone()
            assert count is not None
            if int(count["v"]) + 1 != card.version:
                raise ValueError("Card versions must be registered consecutively")
            return inserted(
                conn.execute(
                    """INSERT INTO llm_audit.llm
                (agent_key, version, schema_version, model_id, api_endpoint, yaml_path, yaml_source,
                 yaml_sha256, git_commit, config) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                    (
                        card.agent_key,
                        card.version,
                        card.schema_version,
                        "openai-responses-matrix" if card.openai else "openrouter-model-matrix",
                        card.endpoint,
                        str(path.relative_to(ROOT)),
                        source.decode(),
                        sha,
                        commit_id(),
                        Jsonb(card.model_dump(mode="json")),
                    ),
                )
            )

    def put_catalog(self, pages: Sequence[Page]) -> None:
        with self.connect() as conn, conn.cursor() as cursor:
            cursor.executemany(
                """INSERT INTO visibility.catalog (url,page) VALUES (%s,%s)
                ON CONFLICT(url) DO UPDATE SET page=EXCLUDED.page,seen_at=now()
                WHERE EXCLUDED.page->>'status' <> 'sitemap' OR visibility.catalog.page->>'status' = 'sitemap' """,
                [(str(page.url), Jsonb(page.model_dump(mode="json"))) for page in pages],
            )

    def catalog(self, connection: psycopg.Connection[DictRow] | None = None) -> list[Page]:
        with nullcontext(connection) if connection is not None else self.connect() as conn:
            return [
                Page.model_validate(row["page"])
                for row in conn.execute("SELECT page FROM visibility.catalog ORDER BY url")
            ]

    def create_scan(self, snapshot: Snapshot, budget: Decimal) -> UUID:
        plan = snapshot.model_dump(mode="json", exclude={"cells"})
        sha = digest(json.dumps(plan, sort_keys=True).encode())
        scan_id = uuid4()
        with self.connect() as conn, conn.cursor() as cursor:
            conn.execute(
                "INSERT INTO visibility.scan (id,label,mode,plan_hash,plan,budget) VALUES (%s,%s,%s,%s,%s,%s)",
                (scan_id, snapshot.label, snapshot.mode, sha, Jsonb(plan), budget),
            )
            cursor.executemany(
                """INSERT INTO visibility.cell
                (scan_id,prompt_key,model_key,repeat_no,state,result) VALUES (%s,%s,%s,%s,%s,%s)""",
                [
                    (
                        scan_id,
                        cell.prompt_key,
                        cell.model_key,
                        cell.repeat_no,
                        cell.state,
                        Jsonb(cell.model_dump(mode="json")),
                    )
                    for cell in snapshot.cells
                ],
            )
        return scan_id

    def scans(
        self, connection: psycopg.Connection[DictRow] | None = None, limit: int | None = 100
    ) -> list[dict[str, Any]]:
        with nullcontext(connection) if connection is not None else self.connect() as conn:
            return list(
                conn.execute(
                    "SELECT id,label,mode,created_at FROM visibility.scan ORDER BY created_at DESC,id LIMIT %s",
                    (limit,),
                )
            )

    def snapshot(
        self, scan: UUID, connection: psycopg.Connection[DictRow] | None = None
    ) -> Snapshot:
        with nullcontext(connection) if connection is not None else self.connect() as conn:
            row = conn.execute("SELECT plan FROM visibility.scan WHERE id=%s", (scan,)).fetchone()
            if row is None:
                raise LookupError("Scan does not exist")
            cells = list(
                conn.execute(
                    """SELECT state,result FROM visibility.cell WHERE scan_id=%s
                ORDER BY prompt_key,model_key,repeat_no""",
                    (scan,),
                )
            )
        return Snapshot.model_validate(
            {**row["plan"], "cells": [{**cell["result"], "state": cell["state"]} for cell in cells]}
        )

    @contextmanager
    def scan_lock(self, scan: UUID) -> Iterator[None]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT pg_try_advisory_lock(hashtextextended(%s,0)) AS acquired", (str(scan),)
            ).fetchone()
            if row is None or not row["acquired"]:
                raise ValueError("An active runner already holds this scan")
            conn.commit()
            yield

    def recover_interrupted(self, scan: UUID) -> None:
        with self.connect() as conn:
            cells = conn.execute(
                """SELECT prompt_key,model_key,repeat_no,turn_id,result FROM visibility.cell
                WHERE scan_id=%s AND state='running' FOR UPDATE""",
                (scan,),
            ).fetchall()
            for row in cells:
                trace = row["turn_id"]
                sent = conn.execute(
                    """SELECT 1 FROM llm_audit.llm_attempts a
                    JOIN llm_audit.agent_runs r ON r.id=a.agent_run_id WHERE r.turn_id=%s LIMIT 1""",
                    (trace,),
                ).fetchone()
                state = "interrupted" if sent else "pending"
                diagnostic = (
                    "Prior worker stopped after dispatch. Check its provider receipt before rerunning."
                    if sent
                    else None
                )
                result = Cell.model_validate({**row["result"], "state": state, "error": diagnostic})
                conn.execute(
                    """UPDATE llm_audit.conversations SET state='interrupted',finished_at=now()
                    WHERE id=(SELECT conversation_id FROM llm_audit.turns WHERE id=%s)""",
                    (trace,),
                )
                conn.execute(
                    "UPDATE llm_audit.turns SET state='interrupted',finished_at=now() WHERE id=%s",
                    (trace,),
                )
                conn.execute(
                    "UPDATE llm_audit.agent_runs SET state='interrupted',finished_at=now() WHERE turn_id=%s AND state='running'",
                    (trace,),
                )
                conn.execute(
                    """UPDATE visibility.cell SET state=%s,result=%s,finished_at=now()
                    WHERE scan_id=%s AND turn_id=%s""",
                    (state, Jsonb(result.model_dump(mode="json")), scan, trace),
                )

    def claim(
        self, scan: UUID, cell: Cell, prompt: Prompt, model: Model, card_id: int
    ) -> Trace | None:
        conversation, turn, trace_id, run = uuid4(), uuid4(), uuid4(), uuid4()
        with self.connect() as conn:
            updated = conn.execute(
                """UPDATE visibility.cell SET state='running',started_at=now()
                WHERE scan_id=%s AND prompt_key=%s AND model_key=%s AND repeat_no=%s AND state='pending' """,
                (scan, cell.prompt_key, cell.model_key, cell.repeat_no),
            )
            if updated.rowcount != 1:
                return None
            conn.execute(
                """INSERT INTO llm_audit.conversations (id,project_key,environment,purpose,state,metadata)
                VALUES (%s,'visibility','local','application','running',%s)""",
                (conversation, Jsonb({"scan": str(scan)})),
            )
            conn.execute(
                """INSERT INTO llm_audit.turns
                (id,conversation_id,turn_no,trigger_key,trace_id,trigger_kind,state,started_at,queue_ms)
                VALUES (%s,%s,1,%s,%s,'matrix','running',now(),0)""",
                (turn, conversation, cell.prompt_key, trace_id),
            )
            conn.execute(
                """INSERT INTO llm_audit.messages
                (conversation_id,turn_id,message_no,role,visibility,content,redaction_version,expires_at)
                VALUES (%s,%s,1,'user','user',%s,'public-v1',now()+interval '30 days')""",
                (conversation, turn, Jsonb({"text": prompt.text})),
            )
            conn.execute(
                """INSERT INTO llm_audit.agent_runs (id,turn_id,llm_id,role,app_commit,state,effective_config)
                VALUES (%s,%s,%s,'subject',%s,'running',%s)""",
                (run, turn, card_id, commit_id(), Jsonb(model.model_dump(mode="json"))),
            )
            conn.execute(
                """UPDATE visibility.cell SET turn_id=%s
                WHERE scan_id=%s AND prompt_key=%s AND model_key=%s AND repeat_no=%s""",
                (turn, scan, cell.prompt_key, cell.model_key, cell.repeat_no),
            )
        return Trace(conversation, turn, trace_id, run)

    def helper(self, trace: Trace, card_id: int, model: str) -> UUID:
        identifier = uuid4()
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO llm_audit.agent_runs
                (id,turn_id,parent_run_id,llm_id,role,app_commit,state,effective_config)
                VALUES (%s,%s,%s,%s,'helper',%s,'running',%s)""",
                (identifier, trace.turn, trace.run, card_id, commit_id(), Jsonb({"model": model})),
            )
        return identifier

    def reserve(
        self,
        scan: UUID,
        run: UUID,
        call: UUID,
        number: int,
        body: dict[str, Any],
        card: Card,
        amount: Decimal,
        backoff_ms: int,
        retry_reason: str | None,
    ) -> UUID | None:
        with self.connect() as conn:
            limit = conn.execute(
                "SELECT budget FROM visibility.scan WHERE id=%s FOR UPDATE", (scan,)
            ).fetchone()
            assert limit is not None
            spent = conn.execute(
                """SELECT coalesce(sum(coalesce(a.cost_usd,a.reserved_usd,0)),0) AS amount
                FROM llm_audit.llm_attempts a JOIN llm_audit.agent_runs r ON r.id=a.agent_run_id
                JOIN visibility.cell c ON c.turn_id=r.turn_id WHERE c.scan_id=%s
                AND a.accounted_by_attempt_id IS NULL""",
                (scan,),
            ).fetchone()
            assert spent is not None
            if spent["amount"] + amount > limit["budget"]:
                return None
            identifier = uuid4()
            conn.execute(
                """INSERT INTO llm_audit.llm_attempts
                (id,agent_run_id,call_id,attempt_no,retry_reason,state,endpoint,adapter_version,requested_model,
                 stream,request,payload_redaction_version,payload_expires_at,sent_at,backoff_ms,reserved_usd)
                VALUES (%s,%s,%s,%s,%s,'dispatching',%s,'1',%s,false,%s,'public-v1',
                        now()+interval '30 days',now(),%s,%s)""",
                (
                    identifier,
                    run,
                    call,
                    number,
                    retry_reason,
                    card.endpoint,
                    body["model"],
                    Jsonb(body),
                    backoff_ms,
                    amount,
                ),
            )
            return identifier

    def receipt(self, attempt: UUID, run: UUID, receipt: Receipt, error: str | None = None) -> None:
        body = receipt.body
        usage = body.get("usage") or {}
        completion = usage.get("completion_tokens_details") or {}
        prompt = usage.get("prompt_tokens_details") or {}
        choices = body.get("choices") or []
        generation = body.get("id")
        cost = receipt.cost
        quality = receipt.cost_source if cost is not None else "unknown"
        direct = body.get("provider") == "OpenAI direct"
        with self.connect() as conn:
            owner = None
            if generation:
                conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s)::bigint)", (generation,))
                prior = conn.execute(
                    """SELECT id FROM llm_audit.llm_attempts
                    WHERE generation_id=%s AND accounted_by_attempt_id IS NULL AND id<>%s""",
                    (generation, attempt),
                ).fetchone()
                owner = prior["id"] if prior else None
            saved_response = scrub_response(body)
            conn.execute(
                """UPDATE llm_audit.llm_attempts SET state=%s, served_model=%s, provider=%s,
                generation_id=%s, response_id=%s, openrouter_request_id=%s, upstream_id=%s, accounted_by_attempt_id=%s,
                response=%s,error=%s,http_status=%s,finish_reason=%s,finished_at=now(),duration_ms=%s,
                headers_ms=%s,input_tokens=%s,output_tokens=%s,total_tokens=%s,reasoning_tokens=%s,
                cache_read_tokens=%s,cache_write_tokens=%s,usage_details=%s,cost_usd=%s,cost_quality=%s,cost_details=%s,
                reservation_released_at=CASE WHEN %s OR %s THEN now() END
                WHERE id=%s AND state='dispatching' """,
                (
                    "failed" if error else "complete",
                    body.get("model"),
                    body.get("provider"),
                    generation,
                    generation,
                    receipt.request_id if not direct else None,
                    receipt.request_id if direct else None,
                    owner,
                    Jsonb(saved_response),
                    Jsonb({"code": error}) if error else None,
                    receipt.status or None,
                    choices[0].get("finish_reason") if choices else None,
                    receipt.ms,
                    receipt.headers_ms,
                    usage.get("prompt_tokens"),
                    usage.get("completion_tokens"),
                    usage.get("total_tokens"),
                    completion.get("reasoning_tokens"),
                    prompt.get("cached_tokens"),
                    prompt.get("cache_write_tokens"),
                    Jsonb(usage),
                    cost,
                    quality,
                    Jsonb(usage.get("openai_billing") or {}),
                    cost is not None,
                    owner is not None,
                    attempt,
                ),
            )
            for action in usage.get("openai_web_actions") or []:
                action_id = action.get("id")
                if not isinstance(action_id, str):
                    continue
                conn.execute(
                    """INSERT INTO llm_audit.tool_executions
                    (agent_run_id,source_attempt_id,invocation_key,provider_tool_call_id,attempt_no,
                     idempotency_key,tool_name,tool_version,origin,state,policy_decision,result,
                     started_at,finished_at,cost_usd,cost_quality,cost_details,payload_redaction_version)
                    VALUES (%s,%s,%s,%s,1,%s,%s,'1','provider',%s,'card-allowed',%s,now(),now(),
                            0,'no_charge',%s,'public-v1') ON CONFLICT DO NOTHING""",
                    (
                        run,
                        attempt,
                        action_id,
                        action_id,
                        f"{attempt}:{action_id}",
                        f"web_search.{action.get('type', 'unknown')}",
                        "complete" if action.get("status") == "completed" else "failed",
                        Jsonb(action),
                        Jsonb({"billing": "included in the attempt estimate"}),
                    ),
                )
            tool_counts = usage.get("server_tool_use") or {}
            for count_key, tool_name in (
                ("web_search_requests", "web_search"),
                ("web_fetch_requests", "web_fetch"),
            ):
                count = tool_counts.get(count_key, 0)
                if isinstance(count, int) and count > 0:
                    conn.execute(
                        """INSERT INTO llm_audit.tool_executions
                        (agent_run_id,source_attempt_id,invocation_key,attempt_no,idempotency_key,tool_name,
                         tool_version,origin,state,policy_decision,result,started_at,finished_at,
                         cost_usd,cost_quality,cost_details,payload_redaction_version)
                        VALUES (%s,%s,%s,1,%s,%s,'1','provider','complete','card-allowed',%s,now(),now(),
                        0,'no_charge',%s,'public-v1') ON CONFLICT DO NOTHING""",
                        (
                            run,
                            attempt,
                            f"{attempt}:{tool_name}",
                            f"{attempt}:{tool_name}",
                            tool_name,
                            Jsonb({"reported_count": count}),
                            Jsonb({"billing": "included in OpenRouter debit"}),
                        ),
                    )

    def finish_helper(self, run: UUID, error: str | None) -> None:
        with self.connect() as conn:
            conn.execute(
                """UPDATE llm_audit.agent_runs SET state=%s,finished_at=now(),error=%s,
                duration_ms=(extract(epoch FROM (clock_timestamp()-started_at))*1000)::bigint WHERE id=%s""",
                ("failed" if error else "complete", Jsonb({"code": error}) if error else None, run),
            )

    def finish(self, scan: UUID, trace: Trace, cell: Cell, elapsed: int) -> None:
        with self.connect() as conn:
            if cell.answer:
                conn.execute(
                    """INSERT INTO llm_audit.messages
                    (conversation_id,turn_id,message_no,role,visibility,content,redaction_version,expires_at)
                    VALUES (%s,%s,2,'assistant','user',%s,'public-v1',now()+interval '30 days')""",
                    (trace.conversation, trace.turn, Jsonb({"text": cell.answer.text})),
                )
            conn.execute(
                "UPDATE llm_audit.conversations SET state=%s,finished_at=now(),duration_ms=%s WHERE id=%s",
                (cell.state, elapsed, trace.conversation),
            )
            conn.execute(
                "UPDATE llm_audit.turns SET state=%s,finished_at=now(),duration_ms=%s,error=%s WHERE id=%s",
                (
                    cell.state,
                    elapsed,
                    Jsonb({"code": cell.error}) if cell.error else None,
                    trace.turn,
                ),
            )
            conn.execute(
                "UPDATE llm_audit.agent_runs SET state=%s,finished_at=now(),duration_ms=%s WHERE id=%s",
                (cell.state, elapsed, trace.run),
            )
            conn.execute(
                """UPDATE visibility.cell SET state=%s,result=%s,finished_at=now()
                WHERE scan_id=%s AND turn_id=%s""",
                (cell.state, Jsonb(cell.model_dump(mode="json")), scan, trace.turn),
            )

    def attach_search_results(
        self, scan: UUID, prompt_key: str, urls: list[str], basis: str
    ) -> int:
        with self.connect() as conn:
            rows = conn.execute(
                """SELECT model_key,repeat_no,result FROM visibility.cell
                WHERE scan_id=%s AND prompt_key=%s AND state='complete' FOR UPDATE""",
                (scan, prompt_key),
            ).fetchall()
            normalized = list({canonical_url(url): url for url in urls}.values())
            for row in rows:
                data = row["result"]
                data["answer"]["search_results"] = normalized
                data["answer"]["search_basis"] = basis
                conn.execute(
                    """UPDATE visibility.cell SET result=%s
                    WHERE scan_id=%s AND prompt_key=%s AND model_key=%s AND repeat_no=%s""",
                    (Jsonb(data), scan, prompt_key, row["model_key"], row["repeat_no"]),
                )
            return len(rows)


def inserted(cursor: psycopg.Cursor[DictRow]) -> int:
    row = cursor.fetchone()
    assert row is not None
    return int(row["id"])


def scrub_response(body: dict[str, Any]) -> dict[str, Any]:
    summary: dict[str, Any] = {
        key: body[key]
        for key in (
            "id",
            "model",
            "provider",
            "usage",
            "openai_output_text",
            "openai_original_answer",
        )
        if key in body
    }
    options = body.get("choices") or []
    summary["choices"] = [
        {
            "finish_reason": option.get("finish_reason"),
            "message": {
                key: value
                for key, value in (option.get("message") or {}).items()
                if key in {"role", "content", "annotations", "refusal"}
            },
        }
        for option in options
        if isinstance(option, dict)
    ]
    return summary
