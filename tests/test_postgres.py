import os
import shutil
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
import pytest

from visibility import storage
from visibility.config import ROOT, load_card
from visibility.csv_archive import read_study
from visibility.demo import demo_prompts
from visibility.evals import run_evals
from visibility.offline import save_archive
from visibility.router import Receipt
from visibility.service import ScanRunner, plan
from visibility.storage import Store


class Gateway:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def send(self, body: dict[str, Any]) -> Receipt:
        self.calls.append(body)
        link = "https://bissell.com/example"
        return Receipt(
            {
                "id": "gen-test-dedup",
                "model": body["model"],
                "usage": {"prompt_tokens": 5, "completion_tokens": 3, "cost": 0.02},
                "choices": [
                    {
                        "message": {
                            "content": f"BISSELL Little Green [site]({link})",
                            "annotations": [
                                {
                                    "url_citation": {
                                        "url": link,
                                        "title": "Little Green",
                                        "uncited": True,
                                    }
                                }
                            ],
                        }
                    }
                ],
            },
            200,
            None,
            25,
        )


def test_fresh_migration_upgrade_immutable_registry_spend_and_evals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dsn = os.environ.get("VISIBILITY_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set VISIBILITY_TEST_DATABASE_URL to an empty isolated PostgreSQL 16 database")
    store = Store(dsn)
    with store.connect() as conn:
        existing = conn.execute(
            "SELECT 1 FROM pg_namespace WHERE nspname IN ('llm_audit','visibility')"
        ).fetchone()
        assert existing is None, "Test database must start empty"
    scripts = tmp_path / "migrations"
    scripts.mkdir()
    shutil.copyfile(ROOT / "migrations/001_llm_audit.sql", scripts / "001_llm_audit.sql")
    with monkeypatch.context() as patch:
        patch.setattr(storage, "ROOT", tmp_path)
        store.migrate()
    store.migrate()
    store.migrate()
    card = load_card()
    identifier = store.register(card)
    assert store.register(card) == identifier
    with pytest.raises(psycopg.Error, match="immutable"), store.connect() as conn:
        conn.execute("UPDATE llm_audit.llm SET model_id=%s WHERE id=%s", ("wrong", identifier))
    gateway = Gateway()
    snapshot = plan("test", demo_prompts()[:1], card.models[:1], 2, 0, card.version, False)
    scan = store.create_scan(snapshot, Decimal("1.50"))
    runner = ScanRunner(store, gateway, card)
    runner.run(scan, workers=2)
    runner.run(scan)
    assert len(gateway.calls) == 2
    assert all(cell.state == "complete" for cell in store.snapshot(scan).cells)
    with store.connect() as conn:
        spend = conn.execute(
            "SELECT confirmed_usd,missing_fx,dispatched FROM visibility.scan_spend WHERE scan_id=%s",
            (scan,),
        ).fetchone()
        assert spend == {"confirmed_usd": Decimal("0.02"), "missing_fx": 1, "dispatched": 2}
        generations = conn.execute(
            "SELECT accounted_by_attempt_id FROM llm_audit.llm_attempts WHERE generation_id='gen-test-dedup'"
        ).fetchall()
        assert sum(row["accounted_by_attempt_id"] is None for row in generations) == 1
    limited = store.create_scan(snapshot, Decimal(0))
    runner.run(limited)
    assert all(cell.error == "Scan spend limit reached" for cell in store.snapshot(limited).cells)
    assert len(gateway.calls) == 2
    interrupted = store.create_scan(snapshot, Decimal("1.00"))
    initial = store.snapshot(interrupted).cells[0]
    trace = store.claim(interrupted, initial, snapshot.prompts[0], snapshot.models[0], identifier)
    assert trace is not None
    assert store.reserve(
        interrupted, trace.run, uuid4(), 1, {"model": "test"}, card, Decimal(".4"), 0, None
    )
    runner.run(interrupted)
    assert {cell.state for cell in store.snapshot(interrupted).cells} == {"interrupted", "complete"}
    output = run_evals(store, card, tmp_path / "eval_results")
    assert output.name.endswith(".txt")
    assert "Accuracy 100.0000% · gate pass" in output.read_text()

    archive = tmp_path / "csv"
    save_archive(store, archive)

    study = read_study(archive)
    saved_scan = next(dataset for dataset in study["datasets"] if dataset["id"] == str(scan))
    assert len(saved_scan["cells"]) == 2
    assert all(cell["answer"]["citations"][0]["inline"] for cell in saved_scan["cells"])
    assert (archive / "database" / "llm_audit.llm_attempts.csv").is_file()
    with pytest.raises(FileExistsError):
        save_archive(store, archive)
