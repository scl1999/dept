from pathlib import Path

import pytest
from pydantic import HttpUrl

from visibility.csv_archive import read_study, write_study
from visibility.domain import Answer, Cell, Prompt, Snapshot, cite
from visibility.offline import snapshot_data


def test_offline_snapshot_keeps_original_reply_and_deduplicates_ranked_citations() -> None:
    original = "BISSELL Little Green [test](https://example.test/review?utm_source=trial)."
    inline = cite("https://www.example.test/review", "Little Green", "Pet stain testing")
    duplicate = cite("https://example.test/review#test", "Independent test", "BISSELL Little Green")
    annotation = cite("https://example.test/extra", "Source metadata", "Another source")
    answer = Answer(
        text=original,
        citations=(inline, duplicate, annotation),
        search_results=(HttpUrl("https://example.test/review?ref=example"),),
    )
    question = Prompt(key="p", text="Find a cleaner", category="Floor care", intent="discover")
    snapshot = Snapshot(
        label="Saved run",
        mode="live",
        prompts=(question,),
        models=(),
        cells=(
            Cell(prompt_key="p", model_key="known", state="complete", answer=answer),
            Cell(prompt_key="p", model_key="missing", state="unavailable"),
        ),
    )

    exported = snapshot_data("run", snapshot, None)

    first, second = exported["cells"]
    assert first["answer"]["text"] == original
    assert [(ref["inline"], ref["matched_search"]) for ref in first["answer"]["citations"]] == [
        (True, True),
        (False, False),
    ]
    assert second["state"] == "unavailable"
    assert second["answer"] is None


def test_csv_archive_round_trips_original_answers(tmp_path: Path) -> None:
    original = 'Line one, with "quotes".\n[BISSELL](https://example.test/review)\n\\N'
    question = Prompt(key="p", text="Find a cleaner", category="Floor care", intent="discover")
    answer = Answer(
        text=original,
        citations=(
            cite("https://example.test/review", "BISSELL Little Green", "Test, with quotes"),
        ),
    )
    snapshot = Snapshot(
        label="Saved run",
        mode="live",
        prompts=(question,),
        models=(),
        cells=(
            Cell(prompt_key="p", model_key="known", state="complete", answer=answer),
            Cell(prompt_key="p", model_key="missing", state="unavailable", error=r"\N"),
        ),
    )
    archive = {
        "datasets": [snapshot_data("run", snapshot, None)],
        "catalog": [],
        "candidate_prompts": [question.model_dump(mode="json")],
        "attempts": [],
        "evals": [],
    }

    write_study(tmp_path, archive)

    assert read_study(tmp_path) == archive
    answers = tmp_path / "answers.csv"
    answers.write_text(answers.read_text().replace("run,p,", "unknown,p,", 1))
    with pytest.raises(ValueError, match="rows without a parent"):
        read_study(tmp_path)
