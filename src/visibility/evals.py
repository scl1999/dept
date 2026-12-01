import json
from datetime import datetime
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from visibility.config import ROOT, Card
from visibility.domain import cite
from visibility.storage import Store, commit_id, digest, inserted


def run_evals(store: Store, card: Card, output: Path = ROOT / "eval_results") -> Path:
    manifest_path = ROOT / card.eval_suite
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    suite_hash = digest(manifest_bytes)
    build = commit_id()
    card_id = store.register(card)
    with store.connect() as conn:
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s)::bigint)", ("eval:" + manifest["suite_key"],)
        )
        prior = conn.execute(
            "SELECT id,manifest_sha256 FROM llm_audit.eval_suites WHERE suite_key=%s AND version=%s",
            (manifest["suite_key"], manifest["version"]),
        ).fetchone()
        if prior and prior["manifest_sha256"] != suite_hash:
            raise ValueError("Eval suite version has drifted")
        suite_id = (
            int(prior["id"])
            if prior
            else inserted(
                conn.execute(
                    """INSERT INTO llm_audit.eval_suites
            (suite_key,version,git_commit,manifest_path,manifest_sha256,scorer_version,cases,scoring_config,gates)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                    (
                        manifest["suite_key"],
                        manifest["version"],
                        build,
                        card.eval_suite,
                        suite_hash,
                        manifest["scorer_version"],
                        Jsonb(manifest["cases"]),
                        Jsonb(manifest["scoring_config"]),
                        Jsonb(manifest["gates"]),
                    ),
                )
            )
        )
        baseline = conn.execute(
            """SELECT id FROM llm_audit.eval_runs WHERE suite_id=%s AND state='completed'
            AND mode='hermetic' ORDER BY finished_at DESC LIMIT 1""",
            (suite_id,),
        ).fetchone()
        new = conn.execute(
            """INSERT INTO llm_audit.eval_runs
            (llm_id,suite_id,baseline_run_id,mode,state,run_config,app_commit,planned_count,started_at)
            VALUES (%s,%s,%s,'hermetic','running',%s,%s,%s,now()) RETURNING id""",
            (
                card_id,
                suite_id,
                baseline["id"] if baseline else None,
                Jsonb({"suite_sha256": suite_hash}),
                build,
                len(manifest["cases"]),
            ),
        ).fetchone()
        assert new is not None
        run_id: UUID = new["id"]
    lines = []
    for case in manifest["cases"]:
        ref = cite(case["url"], case["title"], case["excerpt"])
        first = ref.entities[0] if ref.entities else None
        actual = {
            "brand": first.brand if first else None,
            "product": first.product if first else None,
            "type": ref.source_type,
        }
        outcome = "passed" if actual == case["expected"] else "failed"
        lines.append(f"{case['key']} {outcome}")
        with store.connect() as conn:
            conn.execute(
                """INSERT INTO llm_audit.eval_trials
                (eval_run_id,case_key,fixture_sha256,trial_no,outcome,input,expected,actual,scores,
                 redaction_version,started_at,finished_at,duration_ms)
                VALUES (%s,%s,%s,1,%s,%s,%s,%s,%s,'public-v1',now(),now(),0)""",
                (
                    run_id,
                    case["key"],
                    digest(json.dumps(case, sort_keys=True).encode()),
                    outcome,
                    Jsonb(case),
                    Jsonb(case["expected"]),
                    Jsonb(actual),
                    Jsonb([{"exact_match": outcome == "passed"}]),
                ),
            )
    with store.connect() as conn:
        summary = conn.execute(
            """WITH counts AS (
            SELECT count(*) FILTER (WHERE outcome='passed') AS pass,
                   count(*) FILTER (WHERE outcome='failed') AS fail,
                   count(*) FILTER (WHERE outcome='error') AS error,
                   count(*) FILTER (WHERE outcome='skipped') AS skip
            FROM llm_audit.eval_trials WHERE eval_run_id=%s)
            UPDATE llm_audit.eval_runs SET state='completed',finished_at=clock_timestamp(),
              duration_ms=(extract(epoch FROM (clock_timestamp()-started_at))*1000)::bigint,
              passed_count=counts.pass,failed_count=counts.fail,error_count=counts.error,skipped_count=counts.skip,
              gate_result=CASE WHEN (100.0*counts.pass/planned_count) >= %s THEN 'pass' ELSE 'fail' END
            FROM counts WHERE id=%s RETURNING finished_at,passed_count,failed_count,error_count,skipped_count,
              planned_count,accuracy_pct,gate_result""",
            (run_id, manifest["gates"]["minimum_accuracy_pct"], run_id),
        ).fetchone()
        assert summary is not None
    finish: datetime = summary["finished_at"].astimezone(ZoneInfo("Europe/London"))
    output.mkdir(parents=True, exist_ok=True)
    file = output / f"{finish.strftime('%Y-%m-%d_%H-%M-%S_%f_%Z')}.txt"
    file.write_text(
        "\n".join(
            [
                f"Hermetic eval {run_id}",
                f"Finished {finish.isoformat()}",
                f"Card {card.agent_key} v{card.version} · suite {manifest['suite_key']} v{manifest['version']}",
                f"Build {build} · spend USD 0.00 · baseline {baseline['id'] if baseline else 'first run'}",
                f"Planned {summary['planned_count']} · passed {summary['passed_count']} · failed {summary['failed_count']} · errors {summary['error_count']} · skipped {summary['skipped_count']}",
                f"Accuracy {summary['accuracy_pct']}% · gate {summary['gate_result']}",
                "",
                *lines,
                "",
            ]
        )
    )
    return file
