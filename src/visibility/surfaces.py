from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, HttpUrl, model_validator

from visibility.domain import Answer, Cell, Model, Prompt, Record, Snapshot, cite

SURFACES = (
    Model(key="google-ai-mode", label="Google AI Mode", family="Browser"),
    Model(key="alexa-shopping", label="Alexa for Shopping", family="Browser"),
    Model(key="chatgpt-shopping", label="ChatGPT shopping", family="Browser"),
)


class VisibleSource(Record):
    url: HttpUrl
    title: str = Field(max_length=600)
    excerpt: str = Field(max_length=4000)


class Observation(Record):
    prompt_key: str
    surface: Literal["google-ai-mode", "alexa-shopping", "chatgpt-shopping"]
    observed_at: datetime
    region: str = Field(min_length=2, max_length=30)
    session_context: str = Field(min_length=3, max_length=120)
    state: Literal["complete", "unavailable", "failed"]
    answer: str = Field(default="", max_length=50000)
    citations: tuple[VisibleSource, ...] = Field(default=(), max_length=80)
    search_results: tuple[HttpUrl, ...] = Field(default=(), max_length=100)
    limitation: str | None = Field(default=None, max_length=400)

    @model_validator(mode="after")
    def valid_observation(self) -> Observation:
        if self.observed_at.utcoffset() is None:
            raise ValueError("Browser observations require an explicit time zone")
        if self.state == "complete" and not self.answer.strip():
            raise ValueError("Completed browser observations require the visible answer")
        if self.state != "complete" and not self.limitation:
            raise ValueError("An unavailable browser observation requires the visible blocker")
        return self


def surface_snapshot(prompts: tuple[Prompt, ...], observations: list[Observation]) -> Snapshot:
    expected = {(prompt.key, model.key) for prompt in prompts for model in SURFACES}
    keyed: dict[tuple[str, str], list[Observation]] = {}
    for item in observations:
        key = (item.prompt_key, item.surface)
        if key not in expected:
            raise ValueError(f"Unknown prompt or shopping surface {key}")
        keyed.setdefault(key, []).append(item)
    cells = []
    for prompt in prompts:
        for model in SURFACES:
            matches = sorted(
                keyed.get((prompt.key, model.key), []), key=lambda item: item.observed_at
            )
            if not matches:
                cells.append(Cell(prompt_key=prompt.key, model_key=model.key, state="pending"))
            for number, item in enumerate(matches, start=1):
                answer = None
                if item.state == "complete":
                    answer = Answer(
                        text=item.answer,
                        citations=tuple(
                            cite(str(ref.url), ref.title, ref.excerpt) for ref in item.citations
                        ),
                        search_results=item.search_results,
                        observed_at=item.observed_at.isoformat(),
                        region=item.region,
                        provenance=f"{item.surface} · browser observation · {item.session_context}",
                    )
                cells.append(
                    Cell(
                        prompt_key=prompt.key,
                        model_key=model.key,
                        repeat_no=number,
                        state=item.state,
                        answer=answer,
                        error=item.limitation,
                    )
                )
    return Snapshot(
        label="Point-of-purchase surfaces",
        mode="surface",
        prompts=prompts,
        models=SURFACES,
        cells=tuple(cells),
    )
