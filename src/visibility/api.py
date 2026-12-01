from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID

import psycopg
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from visibility.config import ROOT, db_url
from visibility.demo import load_seed
from visibility.domain import Snapshot, report
from visibility.storage import Store

app = FastAPI(title="AI Visibility Scan", docs_url=None, redoc_url=None)
store = Store(db_url())


def get_scan(scan_id: str) -> Snapshot:
    if scan_id == "demo":
        return load_seed()
    try:
        return store.snapshot(UUID(scan_id))
    except (ValueError, LookupError) as failure:
        raise HTTPException(404, "Scan unavailable") from failure
    except psycopg.Error as failure:
        raise HTTPException(503, "Local PostgreSQL is unavailable") from failure


@app.get("/api/scans")
def scans() -> dict[str, Any]:
    seed = {"id": "demo", "label": "Bissell walkthrough", "mode": "demo", "created_at": None}
    try:
        return {"scans": [seed, *store.scans()], "database": "connected"}
    except psycopg.Error:
        return {"scans": [seed], "database": "offline"}


@app.get("/api/scans/{scan_id}")
def scan(scan_id: str) -> Snapshot:
    return get_scan(scan_id)


@app.get("/api/scans/{scan_id}/report")
def get_report(
    scan_id: str,
    cohort: Literal["unbranded", "branded", "all"] = "unbranded",
    category: Annotated[str, Query(max_length=100)] = "",
    model: Annotated[str, Query(max_length=80)] = "",
) -> dict[str, Any]:
    snapshot = get_scan(scan_id)
    selected = {
        p.key
        for p in snapshot.prompts
        if (cohort == "all" or p.cohort == cohort) and (not category or p.category == category)
    }
    cells = [
        c
        for c in snapshot.cells
        if c.prompt_key in selected and (not model or c.model_key == model)
    ]
    return report(cells).model_dump(mode="json")


web: Path = ROOT / "web/dist"
if web.is_dir():
    app.mount("/assets", StaticFiles(directory=web / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(web / "index.html")
