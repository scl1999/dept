from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from visibility.config import Card
from visibility.domain import Cell, Model, Prompt, Snapshot
from visibility.openai_scan import answer_from_openai, request_body
from visibility.router import (
    Gateway,
    Receipt,
    RouterFailure,
    answer_from_response,
    answer_request,
    apply_extractor,
    extractor_request,
)
from visibility.storage import Store

LOG = logging.getLogger("visibility")


def plan(
    label: str,
    prompts: Sequence[Prompt],
    models: Sequence[Model],
    repeats: int,
    catalog_count: int,
    card_version: int = 1,
    classify: bool = True,
) -> Snapshot:
    if not prompts or not models or not 1 <= repeats <= 5:
        raise ValueError("Select at least one prompt and model, and 1–5 repeats")
    return Snapshot(
        label=label,
        mode="live",
        prompts=tuple(prompts),
        models=tuple(models),
        cells=tuple(
            Cell(
                prompt_key=prompt.key,
                model_key=model.key,
                repeat_no=repeat,
                state="pending" if model.id else "unavailable",
                error=model.unavailable,
            )
            for prompt in prompts
            for model in models
            for repeat in range(1, repeats + 1)
        ),
        catalog_count=catalog_count,
        card_version=card_version,
        classify=classify,
    )


class ScanRunner:
    def __init__(self, store: Store, router: Gateway, card: Card) -> None:
        self.store = store
        self.router = router
        self.card = card

    def run(self, scan: UUID, workers: int = 3, preflight: bool = False) -> None:
        with self.store.scan_lock(scan):
            self.store.recover_interrupted(scan)
            self._run_pending(scan, workers, preflight)

    def _run_pending(self, scan: UUID, workers: int, preflight: bool) -> None:
        snapshot = self.store.snapshot(scan)
        if snapshot.card_version != self.card.version:
            raise ValueError("Scan must use its pinned card version")
        card_id = self.store.register(self.card)
        prompts = {p.key: p for p in snapshot.prompts}
        models = {m.key: m for m in snapshot.models}
        settings = self.card.openai
        pending = [
            cell
            for cell in snapshot.cells
            if cell.state == "pending"
            and (not preflight or (settings and cell.prompt_key in settings.preflight))
        ]
        batches = [(pending, min(max(1, workers), 4))]
        if settings:
            # Use each model's own concurrency limit so worst-case reservations fit the cap.
            batches = [
                (
                    [cell for cell in pending if cell.model_key == model.key],
                    max(1, min(workers, settings.rates[model.id or ""].workers)),
                )
                for model in snapshot.models
            ]
        for cells, concurrency in batches:
            if cells:
                self._run_batch(
                    scan, cells, prompts, models, card_id, snapshot.classify, concurrency
                )

    def _run_batch(
        self,
        scan: UUID,
        cells: list[Cell],
        prompts: dict[str, Prompt],
        models: dict[str, Model],
        card_id: int,
        classify: bool,
        workers: int,
    ) -> None:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            jobs = [
                executor.submit(
                    self._cell,
                    scan,
                    cell,
                    prompts[cell.prompt_key],
                    models[cell.model_key],
                    card_id,
                    classify,
                )
                for cell in cells
            ]
            for job in jobs:
                job.result()

    def _send(self, scan: UUID, run: UUID, body: dict[str, Any], cost: Decimal) -> Receipt:
        call = uuid4()
        reason = None
        for number in range(1, self.card.max_attempts + 1):
            backoff = (number - 1) * 400
            if backoff:
                time.sleep(backoff / 1000)
            attempt = self.store.reserve(
                scan, run, call, number, body, self.card, cost, backoff, reason
            )
            if attempt is None:
                raise RouterFailure("Scan spend limit reached", Receipt({}, 0, None, 0), False)
            try:
                receipt = self.router.send(body)
            except RouterFailure as failure:
                self.store.receipt(attempt, run, failure.receipt, failure.code)
                if not failure.retry or number >= self.card.max_attempts:
                    raise
                reason = failure.code
            else:
                self.store.receipt(attempt, run, receipt)
                return receipt
        raise AssertionError("Retry loop must return or raise")

    def _cell(
        self, scan: UUID, cell: Cell, prompt: Prompt, model: Model, card_id: int, enrich: bool
    ) -> None:
        start = time.monotonic()
        trace = self.store.claim(scan, cell, prompt, model, card_id)
        if trace is None:
            return
        detail = {"trace_id": str(trace.trace_id), "model_key": model.key, "prompt_key": prompt.key}
        try:
            if settings := self.card.openai:
                page_check = cell.repeat_no == 2
                receipt = self._send(
                    scan,
                    trace.run,
                    request_body(prompt, model, self.card, page_check),
                    settings.rates[model.id or ""].reservation_usd,
                )
                answer = answer_from_openai(receipt, model, page_check, datetime.now(UTC))
            else:
                receipt = self._send(
                    scan,
                    trace.run,
                    answer_request(prompt, model, self.card),
                    self.card.max_attempt_usd,
                )
                answer = answer_from_response(receipt, model).model_copy(
                    update={"observed_at": datetime.now(UTC).isoformat()}
                )
            if enrich and answer.citations:
                helper = self.store.helper(trace, card_id, self.card.extractor_model)
                failure_code = None
                try:
                    extraction = self._send(
                        scan,
                        helper,
                        extractor_request(answer, self.card),
                        self.card.max_extractor_usd,
                    )
                    answer = apply_extractor(answer, extraction)
                except RouterFailure as failure:
                    failure_code = failure.code
                    LOG.info("citation_extraction_fallback", extra={**detail, "code": failure_code})
                self.store.finish_helper(helper, failure_code)
            result = cell.model_copy(update={"state": "complete", "answer": answer})
        except RouterFailure as failure:
            result = cell.model_copy(update={"state": "failed", "error": failure.code})
        self.store.finish(scan, trace, result, int((time.monotonic() - start) * 1000))
        LOG.info(
            "scan_cell_finished", extra={**detail, "state": result.state, "code": result.error}
        )
