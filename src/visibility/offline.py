"""Project the local visibility evidence into the standalone dashboard contract."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import DictRow

from visibility.catalog import build_prompts
from visibility.config import ROOT, db_url
from visibility.csv_archive import copy_database, read_study, write_study
from visibility.demo import load_seed
from visibility.domain import Snapshot, canonical_url, merged_citations
from visibility.router import LINK
from visibility.storage import Store


def snapshot_data(identifier: str, snapshot: Snapshot, created_at: str | None) -> dict[str, Any]:
    payload = snapshot.model_dump(mode="json")
    payload.update(id=identifier, created_at=created_at)
    for cell, item in zip(snapshot.cells, payload["cells"], strict=True):
        if cell.answer is None:
            continue
        text = cell.answer.text
        observed_links = {
            canonical_url((match.group(2) or match.group(3)).rstrip(".,;"))
            for match in LINK.finditer(text)
        }
        comparison = {canonical_url(str(url)) for url in cell.answer.search_results}
        item["answer"]["citations"] = [
            {
                **ref.model_dump(mode="json"),
                "canonical": canonical_url(str(ref.url)),
                "inline": canonical_url(str(ref.url)) in observed_links,
                "matched_search": canonical_url(str(ref.url)) in comparison,
            }
            for ref in merged_citations(cell.answer)
        ]
    return payload


def audit_data(
    connection: psycopg.Connection[DictRow], identifiers: list[UUID]
) -> list[dict[str, Any]]:
    # Select measurement fields and citation annotations explicitly. The archive is meant for
    # browsing the study and contains no auth headers, provider reasoning text or secret settings.
    rows = connection.execute(
        """SELECT c.scan_id, c.prompt_key, c.model_key, c.repeat_no,
               r.role, a.attempt_no, a.state, a.requested_model, a.served_model, a.provider,
               a.sent_at, a.finished_at, a.duration_ms, a.http_status, a.finish_reason,
               a.input_tokens, a.output_tokens, a.total_tokens, a.reasoning_tokens,
               a.cost_usd, a.cost_quality, a.fx_rate_id, a.accounted_by_attempt_id IS NOT NULL AS duplicate_cost,
               a.generation_id, t.trace_id, a.error->>'code' AS error,
               a.response #> '{choices,0,message,annotations}' AS annotations,
               CASE WHEN a.endpoint = 'https://api.openai.com/v1/responses' THEN
                 jsonb_build_object('web_actions', a.usage_details->'openai_web_actions',
                     'billing', a.usage_details->'openai_billing',
                     'response_request_id', a.upstream_id)
               ELSE a.usage_details->'generation_endpoint' END AS provider_metrics
            FROM visibility.cell c JOIN llm_audit.turns t ON t.id = c.turn_id
            JOIN llm_audit.agent_runs r ON r.turn_id = t.id
            JOIN llm_audit.llm_attempts a ON a.agent_run_id = r.id
            WHERE c.scan_id = ANY(%s) AND a.sent_at IS NOT NULL
            ORDER BY a.sent_at, a.attempt_no, a.id""",
        (identifiers,),
    ).fetchall()
    for row in rows:
        annotations = row["annotations"]
        row["annotations"] = []
        for entry in annotations if isinstance(annotations, list) else []:
            if not isinstance(entry, dict):
                continue
            data = entry.get("url_citation", entry)
            if isinstance(data, dict) and isinstance(data.get("url"), str):
                row["annotations"].append(
                    {
                        key: data[key]
                        for key in (
                            "url",
                            "title",
                            "content",
                            "start_index",
                            "end_index",
                            "uncited",
                        )
                        if key in data
                    }
                )
    return rows


def export_data(store: Store, connection: psycopg.Connection[DictRow]) -> dict[str, Any]:
    scans = store.scans(connection, limit=None)
    datasets = [
        snapshot_data(
            str(scan["id"]), store.snapshot(scan["id"], connection), scan["created_at"].isoformat()
        )
        for scan in scans
    ]
    datasets.append(snapshot_data("demo", load_seed(), None))
    pages = store.catalog(connection)
    sweeps = connection.execute(
        """SELECT r.id, r.mode, r.state, r.finished_at, r.planned_count, r.passed_count,
               r.failed_count, r.error_count, r.skipped_count, r.accuracy_pct, r.gate_result,
               s.suite_key, s.version
            FROM llm_audit.eval_runs r JOIN llm_audit.eval_suites s ON s.id = r.suite_id
            ORDER BY r.created_at, r.id"""
    ).fetchall()
    trials = connection.execute(
        """SELECT eval_run_id, case_key, outcome, input, expected, actual, scores
            FROM llm_audit.eval_trials ORDER BY case_key, trial_no, id"""
    ).fetchall()
    for sweep in sweeps:
        sweep["trials"] = [
            {key: value for key, value in trial.items() if key != "eval_run_id"}
            for trial in trials
            if trial["eval_run_id"] == sweep["id"]
        ]
    return {
        "datasets": datasets,
        "catalog": [page.model_dump(mode="json") for page in pages],
        "candidate_prompts": [prompt.model_dump(mode="json") for prompt in build_prompts(pages)],
        "attempts": audit_data(connection, [scan["id"] for scan in scans]),
        "evals": sweeps,
    }


def save_archive(store: Store, directory: Path) -> None:
    directory = directory.resolve()
    directory.parent.mkdir(parents=True, exist_ok=True)
    if directory.exists():
        raise FileExistsError(f"Choose a new CSV archive directory: {directory}")
    with TemporaryDirectory(dir=directory.parent, prefix=".visibility-csv-") as temporary:
        stage = Path(temporary) / "archive"
        stage.mkdir(mode=0o700)
        with store.connect() as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            export = export_data(store, connection)
            copy_database(connection, stage / "database")
        write_study(stage, export)
        stage.rename(directory)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--csv", type=Path, default=ROOT / "data/pilot", help="CSV snapshot to read")
    mode.add_argument("--export-csv", type=Path, help="Copy PostgreSQL into a new CSV directory")
    args = parser.parse_args()
    if args.export_csv:
        save_archive(Store(db_url()), args.export_csv)
        print(args.export_csv.resolve())
        return
    print(json.dumps(read_study(args.csv), ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
