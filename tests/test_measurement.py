from datetime import UTC, datetime

import httpx
import pytest
from pydantic import HttpUrl, ValidationError

from visibility.catalog import build_prompts, crawl
from visibility.config import load_card
from visibility.domain import Answer, Cell, Model, cite, report
from visibility.router import Receipt, answer_from_response, answer_request
from visibility.service import plan
from visibility.surfaces import Observation, surface_snapshot


def test_counts_unique_source_entity_pairs_and_matched_overlap() -> None:
    first = cite(
        "https://www.example.org/item/?utm_source=abc",
        "BISSELL Little Green",
        "The BISSELL Little Green tank capacity is 48 oz.",
    )
    duplicate = cite(
        "https://example.org/item", "Shark StainStriker", "Shark StainStriker sells for $99."
    )
    not_attributed = cite(
        "https://www.epa.gov/clean", "Cleaning advice", "General cleaning advice."
    )
    answer = Answer(
        citations=(first, duplicate, not_attributed),
        search_results=(HttpUrl("https://example.org/item"),),
    )
    cells = [
        Cell(prompt_key="question", model_key="ok", state="complete", answer=answer),
        Cell(prompt_key="question", model_key="unavailable", state="unavailable"),
    ]

    result = report(cells)

    assert (result.completed, result.expected) == (1, 2)
    assert (result.eligible_citations, result.attributed_citations) == (2, 1)
    assert (result.serp_overlap, result.serp_citations) == (1, 2)
    assert {row.key: row.share for row in result.brands} == {"BISSELL": 50, "Shark": 50}
    assert result.reasons["BISSELL Little Green"][0].label == "Technical specifications"
    assert result.reasons["Shark StainStriker"][0].label == "Price or availability"


def test_provider_annotation_keeps_displayed_link_and_excludes_retrieved_candidate() -> None:
    answer = "Try the BISSELL Little Green [test](https://one.example/test). [Guess](https://invented.example/)."
    annotations = [
        {
            "type": "url_citation",
            "url_citation": {
                "url": "https://one.example/test",
                "title": "BISSELL Little Green",
                "uncited": True,
            },
        },
        {
            "type": "url_citation",
            "url_citation": {"url": "https://two.example/other", "title": "Other", "uncited": True},
        },
    ]
    receipt = Receipt(
        {"choices": [{"message": {"content": answer, "annotations": annotations}}]}, 200, None, 100
    )
    model = Model(key="example", label="Example", family="Meta", id="example/model")

    parsed = answer_from_response(receipt, model)

    assert [str(ref.url) for ref in parsed.citations] == ["https://one.example/test"]
    assert [str(url) for url in parsed.retrieved_results] == [
        "https://one.example/test",
        "https://two.example/other",
    ]


def test_crawler_distinguishes_denied_and_discovered_and_prompts_use_the_catalog() -> None:
    root = "https://www.bissell.com"
    sitemap = root + "/en-us/sitemap_index.xml"
    product = root + "/en-us/product/little-green-1400B.html"
    category = root + "/en-us/category/portablecarpetcleaners/"
    transport = httpx.MockTransport(
        lambda req: {
            "/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow: /private"),
            "/en-us/sitemap_index.xml": httpx.Response(
                200,
                text=f"<urlset><url><loc>{product}</loc></url><url><loc>{category}</loc></url></urlset>",
            ),
            "/en-us/product/little-green-1400B.html": httpx.Response(403),
        }[req.url.path]
    )
    with httpx.Client(transport=transport) as client:
        pages = list(crawl(client, detail_limit=1, pause=0))
    assert sitemap.startswith(root)
    assert [page.status for page in pages] == ["blocked", "sitemap"]
    prompts = build_prompts(pages)
    assert [p.cohort for p in prompts].count("branded") == 2
    assert [p.cohort for p in prompts].count("unbranded") == 3
    assert all(p.evidence for p in prompts)
    card = load_card()
    snapshot = plan("test", prompts, card.models, 2, len(pages))
    assert len(snapshot.cells) == len(prompts) * 12 * 2
    assert sum(cell.state == "unavailable" for cell in snapshot.cells) == len(prompts) * 4
    payload = answer_request(prompts[0], card.models[0], card)
    assert [tool["type"] for tool in payload["tools"]] == [
        "openrouter:web_search",
        "openrouter:web_fetch",
    ]


def test_browser_only_metrics_require_an_actual_answer() -> None:
    record = {
        "prompt_key": "p",
        "surface": "google-ai-mode",
        "observed_at": datetime.now(UTC),
        "region": "US",
        "session_context": "signed out",
        "state": "complete",
    }
    with pytest.raises(ValidationError, match="visible answer"):
        Observation.model_validate(record)
    captured = Observation.model_validate(
        {**record, "state": "unavailable", "limitation": "CAPTCHA"}
    )
    prompt = build_prompts([])
    with pytest.raises(ValueError, match="Unknown prompt"):
        surface_snapshot(tuple(prompt), [captured])
