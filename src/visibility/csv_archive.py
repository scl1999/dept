"""Write a portable study snapshot and read it back for the offline dashboard."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql
from psycopg.rows import DictRow

from visibility.domain import Answer, Cell, Citation, Model, Page, Prompt, Snapshot

Row = dict[str, Any]
NULL = r"\N"
CELL_KEY = ("dataset_id", "prompt_key", "model_key", "repeat_no")


@dataclass(frozen=True)
class Table:
    columns: tuple[str, ...]
    json_columns: tuple[str, ...] = ()
    int_columns: tuple[str, ...] = ()
    bool_columns: tuple[str, ...] = ()

    def write(self, path: Path, rows: Iterable[Row]) -> None:
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(self.columns)
            for row in rows:
                writer.writerow(self.encode(column, row[column]) for column in self.columns)

    def encode(self, column: str, value: Any) -> str:
        if value is None:
            return NULL
        if column in self.json_columns:
            return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))
        if column in self.bool_columns:
            return "true" if value else "false"
        text = str(value)
        return "\\" + text if text.startswith("\\") else text

    def read(self, path: Path) -> Iterator[Row]:
        with path.open(encoding="utf-8", newline="") as file:
            reader = csv.reader(file, strict=True)
            if tuple(next(reader, [])) != self.columns:
                raise ValueError(f"{path.name} has an unexpected header")
            for values in reader:
                try:
                    yield {
                        column: self.decode(column, value)
                        for column, value in zip(self.columns, values, strict=True)
                    }
                except ValueError as failure:
                    raise ValueError(
                        f"{path.name} line {reader.line_num}: invalid CSV row"
                    ) from failure

    def decode(self, column: str, value: str) -> Any:
        if value == NULL:
            return None
        if column in self.json_columns:
            return json.loads(value)
        if column in self.int_columns:
            return int(value)
        if column in self.bool_columns:
            if value not in ("true", "false"):
                raise ValueError("Expected a boolean")
            return value == "true"
        return value[1:] if value.startswith("\\\\") else value


TABLES = {
    "datasets": Table(
        ("id", "label", "mode", "created_at", "catalog_count", "card_version", "classify"),
        int_columns=("catalog_count", "card_version"),
        bool_columns=("classify",),
    ),
    "prompts": Table(("dataset_id", *Prompt.model_fields), json_columns=("evidence",)),
    "models": Table(("dataset_id", *Model.model_fields)),
    "cells": Table(
        ("dataset_id", *(key for key in Cell.model_fields if key != "answer")),
        int_columns=("repeat_no",),
    ),
    "answers": Table(
        (*CELL_KEY, *(key for key in Answer.model_fields if key != "citations")),
        json_columns=("retrieved_results", "search_results"),
        int_columns=("repeat_no",),
    ),
    "citations": Table(
        (*CELL_KEY, *Citation.model_fields, "canonical", "inline", "matched_search"),
        json_columns=("entities", "signals"),
        int_columns=("repeat_no",),
        bool_columns=("inline", "matched_search"),
    ),
    "catalog": Table(tuple(Page.model_fields), json_columns=("signals",)),
    "candidate_prompts": Table(tuple(Prompt.model_fields), json_columns=("evidence",)),
    "attempts": Table(
        (
            *CELL_KEY[1:],
            "scan_id",
            "role",
            "attempt_no",
            "state",
            "requested_model",
            "served_model",
            "provider",
            "sent_at",
            "finished_at",
            "duration_ms",
            "http_status",
            "finish_reason",
            "input_tokens",
            "output_tokens",
            "total_tokens",
            "reasoning_tokens",
            "cost_usd",
            "cost_quality",
            "fx_rate_id",
            "duplicate_cost",
            "generation_id",
            "trace_id",
            "error",
            "annotations",
            "provider_metrics",
        ),
        json_columns=("annotations", "provider_metrics"),
        int_columns=(
            "repeat_no",
            "attempt_no",
            "duration_ms",
            "http_status",
            "input_tokens",
            "output_tokens",
            "total_tokens",
            "reasoning_tokens",
            "fx_rate_id",
        ),
        bool_columns=("duplicate_cost",),
    ),
    "evals": Table(
        (
            "id",
            "mode",
            "state",
            "finished_at",
            "planned_count",
            "passed_count",
            "failed_count",
            "error_count",
            "skipped_count",
            "accuracy_pct",
            "gate_result",
            "suite_key",
            "version",
        ),
        int_columns=(
            "planned_count",
            "passed_count",
            "failed_count",
            "error_count",
            "skipped_count",
            "version",
        ),
    ),
    "eval_trials": Table(
        ("eval_id", "case_key", "outcome", "input", "expected", "actual", "scores"),
        json_columns=("input", "expected", "actual", "scores"),
    ),
}


def study_rows(data: Row) -> dict[str, list[Row]]:
    tables: dict[str, list[Row]] = {name: [] for name in TABLES}
    for dataset in data["datasets"]:
        keys = {"dataset_id": dataset["id"]}
        tables["datasets"].append(dataset)
        for name in ("prompts", "models", "cells"):
            tables[name].extend({**keys, **row} for row in dataset[name])
        for cell in dataset["cells"]:
            if (answer := cell["answer"]) is None:
                continue
            cell_keys = {**keys, **{name: cell[name] for name in CELL_KEY[1:]}}
            tables["answers"].append({**cell_keys, **answer})
            tables["citations"].extend({**cell_keys, **ref} for ref in answer["citations"])
    for name in ("catalog", "candidate_prompts", "attempts", "evals"):
        tables[name] = data[name]
    for evaluation in data["evals"]:
        tables["eval_trials"].extend(
            {"eval_id": evaluation["id"], **row} for row in evaluation["trials"]
        )
    return tables


def write_study(directory: Path, data: Row) -> None:
    for name, rows in study_rows(data).items():
        TABLES[name].write(directory / f"{name}.csv", rows)


def take_groups(rows: list[Row], keys: tuple[str, ...]) -> dict[tuple[Any, ...], list[Row]]:
    grouped: dict[tuple[Any, ...], list[Row]] = defaultdict(list)
    for row in rows:
        grouped[tuple(row.pop(key) for key in keys)].append(row)
    return grouped


def read_study(directory: Path) -> Row:
    tables = {name: list(table.read(directory / f"{name}.csv")) for name, table in TABLES.items()}
    prompts = take_groups(tables.pop("prompts"), ("dataset_id",))
    models = take_groups(tables.pop("models"), ("dataset_id",))
    cells = take_groups(tables.pop("cells"), ("dataset_id",))
    answers = take_groups(tables.pop("answers"), CELL_KEY)
    citations = take_groups(tables.pop("citations"), CELL_KEY)
    trials = take_groups(tables.pop("eval_trials"), ("eval_id",))
    for dataset in tables["datasets"]:
        dataset_key = (dataset["id"],)
        dataset["prompts"] = prompts.pop(dataset_key, [])
        dataset["models"] = models.pop(dataset_key, [])
        dataset["cells"] = cells.pop(dataset_key, [])
        for cell in dataset["cells"]:
            cell_key = (*dataset_key, *(cell[key] for key in CELL_KEY[1:]))
            answer_rows = answers.pop(cell_key, [])
            if len(answer_rows) > 1:
                raise ValueError(f"Duplicate answer for {cell_key}")
            answer = answer_rows[0] if answer_rows else None
            if answer is not None:
                answer["citations"] = citations.pop(cell_key, [])
            cell["answer"] = answer
        # Check the dashboard contract without dropping the added archive fields.
        Snapshot.model_validate(
            {
                **{name: dataset[name] for name in Snapshot.model_fields},
                "cells": [
                    {**cell, "answer": _domain_answer(cell["answer"])} for cell in dataset["cells"]
                ],
            }
        )
    for evaluation in tables["evals"]:
        evaluation["trials"] = trials.pop((evaluation["id"],), [])
    if any((prompts, models, cells, answers, citations, trials)):
        raise ValueError("CSV archive contains rows without a parent record")
    return tables


def _domain_answer(answer: Row | None) -> Row | None:
    if answer is None:
        return None
    return {
        **answer,
        "citations": [
            {key: ref[key] for key in Citation.model_fields} for ref in answer["citations"]
        ],
    }


def copy_database(connection: psycopg.Connection[DictRow], directory: Path) -> None:
    directory.mkdir()
    tables = connection.execute(
        """SELECT schemaname, tablename FROM pg_tables
           WHERE schemaname IN ('visibility', 'llm_audit')
              OR (schemaname = 'public' AND tablename = 'visibility_migration')
           ORDER BY schemaname, tablename"""
    ).fetchall()
    for table in tables:
        schema, name = table["schemaname"], table["tablename"]
        query = sql.SQL("COPY {} TO STDOUT (FORMAT CSV, HEADER TRUE)").format(
            sql.Identifier(schema, name)
        )
        with (
            (directory / f"{schema}.{name}.csv").open("wb") as file,
            connection.cursor().copy(query) as copy,
        ):
            for chunk in copy:
                file.write(chunk)
