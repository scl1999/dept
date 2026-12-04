import json
from datetime import UTC, datetime
from decimal import Decimal

from visibility.config import OPENAI_CARD_VERSION, load_card
from visibility.openai_scan import (
    answer_from_openai,
    normalize,
    page_check_plan,
    read_panel,
    request_body,
)
from visibility.router import Receipt
from visibility.service import plan


def test_direct_panel_preserves_the_questions_between_passes() -> None:
    card = load_card(OPENAI_CARD_VERSION)
    assert card.openai is not None
    prompts, checked = read_panel(card.openai)
    snapshot = page_check_plan(
        plan("Direct test", prompts, card.models, 1, 0, card.version), checked
    )

    assert len(prompts) == 48
    assert sum(cell.repeat_no == 1 for cell in snapshot.cells) == 144
    assert sum(cell.repeat_no == 2 for cell in snapshot.cells) == 36
    prompt = next(item for item in prompts if item.key in checked)
    base = request_body(prompt, card.models[0], card, False)
    page_check = request_body(prompt, card.models[0], card, True)
    assert base.pop("instructions") != page_check.pop("instructions")
    assert base == page_check
    assert base["input"] == prompt.text
    assert base["max_tool_calls"] == 4
    assert base["text"]["format"]["strict"]


def test_openai_response_renders_native_citations_and_tracks_actual_actions() -> None:
    card = load_card(OPENAI_CARD_VERSION)
    assert card.openai is not None
    model = card.models[0]
    assert model.id is not None
    href = "https://example.test/review"
    text = "We’d choose the BISSELL Little Green. It is compact."
    raw = json.dumps({"answer": text})
    first_sentence = raw.index("Green.") + len("Green.")
    response = {
        "id": "resp_example",
        "model": model.id,
        "status": "completed",
        "output": [
            {
                "id": "ws_search",
                "type": "web_search_call",
                "status": "completed",
                "action": {
                    "type": "search",
                    "queries": ["portable carpet cleaner"],
                    "sources": [{"url": href}, {"url": "https://example.test/uncited"}],
                },
            },
            {
                "id": "ws_open",
                "type": "web_search_call",
                "status": "completed",
                "action": {"type": "open_page", "url": href},
            },
            {"id": "rs_example", "type": "reasoning", "summary": [{"text": "private"}]},
            {
                "type": "message",
                "content": [
                    {
                        "type": "output_text",
                        "text": raw,
                        "annotations": [
                            {
                                "type": "url_citation",
                                "title": "Independent test",
                                "url": href,
                                "start_index": first_sentence - 12,
                                "end_index": first_sentence,
                            }
                        ],
                    }
                ],
            },
        ],
        "usage": {
            "input_tokens": 5000,
            "input_tokens_details": {"cached_tokens": 1000},
            "output_tokens": 500,
            "tool_usage": {"web_search": {"num_requests": 1}},
        },
    }

    body = normalize(response, card.openai, model.id)
    receipt = Receipt(body, 200, "req_example", 1, cost_source="estimated")
    answer = answer_from_openai(receipt, model, True, datetime.now(UTC))

    assert body["openai_original_answer"] == text
    assert "BISSELL Little Green. [Independent test](https://example.test/review)" in answer.text
    assert [str(reference.url) for reference in answer.citations] == [href]
    assert len(answer.retrieved_results) == 2
    assert "1 page opens" in answer.provenance
    assert receipt.cost == Decimal("0.0232")
    assert body["usage"]["openai_billing"]["search_count_source"] == "provider usage"
    assert "private" not in json.dumps(body)
