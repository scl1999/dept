from uuid import UUID

from psycopg.types.json import Jsonb

from visibility.domain import Cell
from visibility.router import Receipt, RouterFailure, answer_from_response, normalize_entity
from visibility.storage import Store


def refresh_citations(store: Store, scan: UUID) -> int:
    snapshot = store.snapshot(scan)
    models = {model.key: model for model in snapshot.models}
    updated = 0
    with store.connect() as conn:
        rows = conn.execute(
            """SELECT c.prompt_key,c.model_key,c.repeat_no,c.result, a.response,
            a.http_status,a.duration_ms
            FROM visibility.cell c JOIN llm_audit.agent_runs r ON r.turn_id = c.turn_id AND r.role='subject'
            JOIN LATERAL (SELECT response,http_status,duration_ms FROM llm_audit.llm_attempts
                          WHERE agent_run_id = r.id AND state='complete' AND response IS NOT NULL
                          ORDER BY sent_at DESC LIMIT 1) a ON true
            WHERE c.scan_id=%s AND c.state='complete' FOR UPDATE OF c""",
            (scan,),
        ).fetchall()
        for row in rows:
            cell = Cell.model_validate(row["result"])
            previous = cell.answer
            if previous is None:
                continue
            try:
                model = models[cell.model_key]
                answer = answer_from_response(
                    Receipt(row["response"], row["http_status"], None, row["duration_ms"]), model
                )
            except RouterFailure:
                continue
            # Existing structured labels apply only if the cited URL and the original evidence agree.
            previous_resolved = {
                (str(ref.url), ref.excerpt): ref.model_copy(
                    update={
                        "entities": tuple(
                            dict.fromkeys(normalize_entity(entity) for entity in ref.entities)
                        )
                    }
                )
                for ref in previous.citations
            }
            answer = answer.model_copy(
                update={
                    "citations": tuple(
                        previous_resolved.get((str(ref.url), ref.excerpt), ref)
                        for ref in answer.citations
                    ),
                    "search_results": previous.search_results,
                    "search_basis": previous.search_basis,
                    "observed_at": previous.observed_at,
                    "provenance": f"{answer.provenance} · citation parser v2",
                }
            )
            result = cell.model_copy(update={"answer": answer})
            conn.execute(
                """UPDATE visibility.cell SET result=%s
                WHERE scan_id=%s AND prompt_key=%s AND model_key=%s AND repeat_no=%s""",
                (
                    Jsonb(result.model_dump(mode="json")),
                    scan,
                    cell.prompt_key,
                    cell.model_key,
                    cell.repeat_no,
                ),
            )
            updated += 1
    return updated
