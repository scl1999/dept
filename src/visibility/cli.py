from __future__ import annotations

import argparse
import json
import logging
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import httpx
from pydantic import HttpUrl

from visibility.catalog import build_prompts, crawl
from visibility.config import OPENAI_CARD_VERSION, ROOT, db_url, load_card, openai_key, router_key
from visibility.demo import demo, demo_prompts
from visibility.domain import Prompt, Snapshot, report
from visibility.evals import run_evals
from visibility.openai_scan import OpenAIGateway, page_check_plan, read_panel
from visibility.reconcile import assign_fx, reconcile
from visibility.refresh import refresh_citations
from visibility.router import OpenRouter
from visibility.service import ScanRunner, plan
from visibility.storage import Store
from visibility.surfaces import Observation, surface_snapshot


class JsonLogs(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        extra = {
            key: getattr(record, key)
            for key in ("trace_id", "model_key", "prompt_key", "state", "code")
            if hasattr(record, key)
        }
        return json.dumps({"level": record.levelname, "event": record.getMessage(), **extra})


def select_prompts(
    store: Store,
    source: str,
    region: str | None,
    limit: int | None,
    trend_path: Path | None,
    keys: list[str] | None,
) -> list[Prompt]:
    chosen = (
        list(demo_prompts()) if source == "demo" else build_prompts(store.catalog(), trend_path)
    )
    if region:
        chosen = [prompt for prompt in chosen if prompt.category == region]
    if keys:
        chosen = [prompt for prompt in chosen if prompt.key in keys]
        if set(keys) != {prompt.key for prompt in chosen}:
            raise ValueError("One or more selected prompt keys were not found")
    return chosen[:limit]


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(prog="visibility")
    tasks = cli.add_subparsers(dest="command", required=True)
    tasks.add_parser("migrate")
    tasks.add_parser("eval").add_argument("--card-version", type=int)
    tasks.add_parser("models")
    tasks.add_parser("demo")
    tasks.add_parser("scans")
    direct = tasks.add_parser("scan-openai")
    direct.add_argument("--budget-usd", type=Decimal, required=True)
    direct.add_argument("--workers", type=int, default=6)
    direct.add_argument("--preflight", action="store_true")
    crawl_task = tasks.add_parser("crawl")
    crawl_task.add_argument(
        "--details", type=int, default=8, help="Page HTML requests. Use 0 for sitemap only."
    )
    for name in ("prompts", "scan"):
        command = tasks.add_parser(name)
        command.add_argument("--source", choices=["demo", "catalog"], default="demo")
        command.add_argument("--category")
        command.add_argument("--limit", type=int)
        command.add_argument("--prompt", action="append")
        command.add_argument("--trends", type=Path)
        if name == "scan":
            command.add_argument("--budget-usd", required=True, type=Decimal)
            command.add_argument("--repeat", type=int, default=1)
            command.add_argument("--workers", type=int, default=3)
            command.add_argument("--label", default="Bissell US visibility scan")
            command.add_argument("--model", action="append")
            command.add_argument("--rules-only", action="store_true")
    resume = tasks.add_parser("resume")
    resume.add_argument("scan_id", type=UUID)
    resume.add_argument("--workers", type=int, default=3)
    surface = tasks.add_parser("import-surfaces")
    surface.add_argument("path", type=Path)
    surface.add_argument("--prompt", action="append")
    serp = tasks.add_parser("import-serp")
    serp.add_argument("scan_id", type=UUID)
    serp.add_argument("prompt_key")
    serp.add_argument(
        "path", type=Path, help="Ordered JSON array of URLs from a matching organic SERP"
    )
    for name in ("reconcile", "spend", "refresh-citations"):
        audit = tasks.add_parser(name)
        audit.add_argument("scan_id", type=UUID)
    fx = tasks.add_parser("record-fx")
    fx.add_argument("date", type=date.fromisoformat)
    fx.add_argument("gbp_per_usd", type=Decimal)
    fx.add_argument("source")
    serp.add_argument("--basis", default="Organic browser list")
    summary = tasks.add_parser("report")
    summary.add_argument("scan_id", type=UUID)
    return cli


def main() -> None:
    args = parser().parse_args()
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogs())
    logging.getLogger("visibility").addHandler(handler)
    logging.getLogger("visibility").setLevel(logging.INFO)
    store = Store(db_url())
    card = load_card()
    try:
        if args.command == "migrate":
            store.migrate()
        elif args.command == "eval":
            print(run_evals(store, load_card(args.card_version)))
        elif args.command == "models":
            response = httpx.get(
                "https://openrouter.ai/api/v1/models", timeout=12
            ).raise_for_status()
            ids = {item["id"] for item in response.json()["data"]}
            for model in card.models:
                print(
                    f"{model.key:17} {model.id or model.unavailable} · {'listed' if model.id in ids else 'unavailable'}"
                )
        elif args.command == "demo":
            data = demo().model_dump_json(indent=2)
            (ROOT / "data/demo.json").write_text(data)
        elif args.command == "scans":
            print(json.dumps(store.scans(), default=str, indent=2))
        elif args.command == "crawl":
            if not 0 <= args.details <= 5000:
                raise ValueError("Detail limit must be between 0 and 5,000")
            with httpx.Client(timeout=12, follow_redirects=False) as client:
                pages = list(crawl(client, args.details))
            store.put_catalog(pages)
            print(
                json.dumps(
                    {
                        "total": len(pages),
                        "kind": Counter(p.kind for p in pages),
                        "details": Counter(p.status for p in pages),
                    }
                )
            )
        elif args.command in {"prompts", "scan"}:
            if args.limit is not None and args.limit < 1:
                raise ValueError("Prompt limit must be positive")
            prompts = select_prompts(
                store, args.source, args.category, args.limit, args.trends, args.prompt
            )
            if args.command == "prompts":
                print(json.dumps([p.model_dump(mode="json") for p in prompts], indent=2))
                return
            budget: Decimal = args.budget_usd
            if not budget.is_finite() or not Decimal("0.4") <= budget <= Decimal(100):
                raise ValueError("Set a scan budget between $0.40 and $100.00")
            models = [m for m in card.models if not args.model or m.key in args.model]
            if args.model and {m.key for m in models} != set(args.model):
                raise ValueError("One or more selected model keys were not found")
            adapter = OpenRouter(router_key(), card)
            catalog_count = len(store.catalog())
            snapshot = plan(
                args.label,
                prompts,
                models,
                args.repeat,
                catalog_count,
                card.version,
                not args.rules_only,
            )
            scan = store.create_scan(snapshot, budget)
            print(scan, flush=True)
            ScanRunner(store, adapter, card).run(scan, args.workers)
        elif args.command == "scan-openai":
            direct_card = load_card(OPENAI_CARD_VERSION)
            settings = direct_card.openai
            assert settings is not None
            budget = args.budget_usd
            if not budget.is_finite() or not max(
                rate.reservation_usd for rate in settings.rates.values()
            ) <= budget <= Decimal(50):
                raise ValueError(
                    "The direct OpenAI scan needs at least one model reservation and allows at most $50"
                )
            panel_prompts, checked = read_panel(settings)
            gateway = OpenAIGateway(openai_key(), direct_card)
            try:
                snapshot = plan(
                    "OpenAI direct · 48 shopper questions",
                    panel_prompts,
                    direct_card.models,
                    1,
                    len(store.catalog()),
                    direct_card.version,
                    False,
                )
                scan = store.create_scan(page_check_plan(snapshot, checked), budget)
                print(scan, flush=True)
                ScanRunner(store, gateway, direct_card).run(scan, args.workers, args.preflight)
            finally:
                gateway.close()
        elif args.command == "resume":
            pinned = load_card(store.snapshot(args.scan_id).card_version)
            if pinned.openai:
                gateway = OpenAIGateway(openai_key(), pinned)
                try:
                    ScanRunner(store, gateway, pinned).run(args.scan_id, args.workers)
                finally:
                    gateway.close()
            else:
                ScanRunner(store, OpenRouter(router_key(), pinned), pinned).run(
                    args.scan_id, args.workers
                )
        elif args.command == "import-surfaces":
            observations = [
                Observation.model_validate(item) for item in json.loads(args.path.read_text())
            ]
            surface_prompts = tuple(select_prompts(store, "demo", None, None, None, args.prompt))
            print(store.create_scan(surface_snapshot(surface_prompts, observations), Decimal(0)))
        elif args.command == "import-serp":
            raw = json.loads(args.path.read_text())
            if not isinstance(raw, list) or not 1 <= len(raw) <= 100:
                raise ValueError("Include 1–100 ordered search result URLs")
            urls = [str(HttpUrl(value)) for value in raw]
            print(store.attach_search_results(args.scan_id, args.prompt_key, urls, args.basis))
        elif args.command == "refresh-citations":
            print(refresh_citations(store, args.scan_id))
        elif args.command == "reconcile":
            print(json.dumps(reconcile(store, args.scan_id, router_key())))
        elif args.command == "spend":
            with store.connect() as conn:
                totals = conn.execute(
                    "SELECT * FROM visibility.scan_spend WHERE scan_id=%s", (args.scan_id,)
                ).fetchone()
                print(json.dumps(totals, default=str, indent=2))
        elif args.command == "record-fx":
            if not args.gbp_per_usd.is_finite() or args.gbp_per_usd <= 0 or not args.source.strip():
                raise ValueError("An FX rate requires a positive amount and source")
            print(assign_fx(store, args.date, args.gbp_per_usd, args.source))
        elif args.command == "report":
            current: Snapshot = store.snapshot(args.scan_id)
            print(report(list(current.cells)).model_dump_json(indent=2))
    except (OSError, ValueError, LookupError, httpx.HTTPError) as failure:
        parser().error(str(failure))


if __name__ == "__main__":
    main()
