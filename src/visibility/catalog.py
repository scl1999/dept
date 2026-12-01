from __future__ import annotations

import csv
import itertools
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Literal
from urllib.parse import unquote, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup
from pydantic import HttpUrl

from visibility.domain import Page, Prompt

BASE = "https://www.bissell.com"
SITEMAP = BASE + "/en-us/sitemap_index.xml"
AGENT = "DEPT-VisibilityScan/0.1"
CATEGORIES: dict[str, tuple[str, str, str]] = {
    "Portable carpet cleaners": (
        "portable carpet cleaner",
        "cleaning pet accidents from upholstery",
        "easy to carry upstairs and rinse out",
    ),
    "Wet dry vacuums": (
        "wet dry vacuum mop",
        "dried muddy paw prints on sealed hard floors",
        "easy to clean after daily use",
    ),
    "Upright carpet cleaners": (
        "upright carpet cleaner",
        "deep cleaning a carpeted home with pets",
        "effective on stains and light enough to move around",
    ),
    "Upright vacuums": (
        "upright vacuum",
        "picking up embedded pet hair from carpet",
        "well filtered and easy to maintain",
    ),
    "Steam cleaners": (
        "steam mop",
        "cleaning sealed tile and grout",
        "adjustable and compatible with reusable pads",
    ),
    "Other floor care": (
        "home floor cleaning product",
        "cleaning a home with pets",
        "compatible with the surfaces and machines you already have",
    ),
}


def category(value: str) -> str:
    text = value.casefold()
    for terms, name in (
        (
            ("little green", "spotclean", "portable carpet", "portablecarpet"),
            "Portable carpet cleaners",
        ),
        (("crosswave", "wet dry", "wetdry"), "Wet dry vacuums"),
        (
            ("proheat", "turboclean", "big green", "upright carpet", "uprightcarpet"),
            "Upright carpet cleaners",
        ),
        (("cleanview", "upright vacuum", "uprightvacuum"), "Upright vacuums"),
        (("powerfresh", "steam mop", "steam cleaner", "steamclean"), "Steam cleaners"),
    ):
        if any(term in text for term in terms):
            return name
    return "Other floor care"


def classify_url(url: str) -> Page:
    path = urlsplit(url).path
    slug = unquote(path.rstrip("/").split("/")[-1]).removesuffix(".html")
    sku = re.search(r"-(\d{3,}[a-z0-9]*)$", slug, re.IGNORECASE) if "/product/" in path else None
    name = slug[: sku.start()] if sku else slug
    kind: Literal["product", "category", "content"] = (
        "product" if "/product/" in path else "category" if "/category/" in path else "content"
    )
    title = name.replace("-", " ").title()
    for legacy, present in (
        ("Crosswave", "CrossWave"),
        ("Cleanview", "CleanView"),
        ("Powerfresh", "PowerFresh"),
        ("Proheat", "ProHeat"),
    ):
        title = title.replace(legacy, present)
    return Page(url=HttpUrl(url), kind=kind, sku=sku.group(1).upper() if sku else None, title=title)


def allowed(url: str) -> bool:
    parsed = urlsplit(url)
    return (
        parsed.scheme == "https"
        and parsed.netloc == "www.bissell.com"
        and parsed.path.startswith("/en-us/")
    )


def locations(data: bytes) -> list[str]:
    root = ET.fromstring(data)
    return [node.text for node in root.findall(".//{*}loc") if node.text and allowed(node.text)]


def page_details(page: Page, html: str) -> Page:
    dom = BeautifulSoup(html, "html.parser")
    heading = dom.find("h1") or dom.find("title")
    description = dom.find("meta", attrs={"name": "description"})
    markup = tuple(
        name
        for name, flag in (
            ("Product structured data", '"Product"' in html),
            ("Aggregate ratings", '"AggregateRating"' in html),
            ("Offer structured data", '"Offer"' in html),
            (
                "Specifications heading",
                bool(dom.find(string=re.compile(r"^\s*specifications\s*$", re.IGNORECASE))),
            ),
        )
        if flag
    )
    return page.model_copy(
        update={
            "status": "fetched",
            "signals": markup,
            "title": heading.get_text(" ", strip=True)[:300] if heading else page.title,
            "summary": str(description.get("content", ""))[:800] if description else "",
        }
    )


def crawl(client: httpx.Client, detail_limit: int, pause: float = 0.3) -> Iterator[Page]:
    robots = RobotFileParser()
    content = client.get(BASE + "/robots.txt", headers={"User-Agent": AGENT}).raise_for_status()
    robots.parse(content.text.splitlines())
    pending = [SITEMAP]
    seen: set[str] = set()
    index: dict[str, Page] = {}
    while pending and len(seen) < 32:
        url = pending.pop(0)
        if url in seen or not robots.can_fetch(AGENT, url):
            continue
        seen.add(url)
        data = client.get(url, headers={"User-Agent": AGENT}).raise_for_status().content
        for loc in locations(data):
            if urlsplit(loc).path.endswith(".xml"):
                pending.append(loc)
            elif robots.can_fetch(AGENT, loc):
                index.setdefault(loc, classify_url(loc))
    # Sample diverse products, categories and content first, then continue over the whole index.
    priorities = [
        "little-green",
        "crosswave",
        "cleanview",
        "proheat",
        "powerfresh",
        "portablecarpet",
        "/blog/",
    ]
    first = dict.fromkeys(next((url for url in index if query in url), "") for query in priorities)
    selected = list(
        itertools.islice((url for url in dict.fromkeys([*first, *index]) if url), detail_limit)
    )
    details: dict[str, Page] = {}
    for url in selected:
        page = index[url]
        time.sleep(max(pause, float(robots.crawl_delay(AGENT) or 0)))
        try:
            response = client.get(url, headers={"User-Agent": AGENT})
            if response.status_code in {401, 403, 429}:
                details[url] = page.model_copy(update={"status": "blocked"})
            else:
                response.raise_for_status()
                details[url] = page_details(page, response.text)
        except httpx.HTTPError:
            details[url] = page.model_copy(update={"status": "error"})
    for url, page in index.items():
        yield details.get(url, page)


def build_prompts(pages: Sequence[Page], trends_csv: Path | None = None) -> list[Prompt]:
    trends: dict[str, list[tuple[str, HttpUrl]]] = {}
    if trends_csv:
        with trends_csv.open(newline="") as stream:
            for row in csv.DictReader(stream):
                if row["term"].strip() and len(row["term"]) <= 160:
                    trends.setdefault(row["category"], []).append(
                        (row["term"].strip(), HttpUrl(row["source_url"]))
                    )
    prompts = []
    for page in pages:
        if page.kind == "content":
            continue
        group = category(page.title)
        term, mission, constraint = CATEGORIES[group]
        identity = re.sub(r"[^a-z0-9]+", "-", urlsplit(str(page.url)).path.casefold()).strip("-")
        entries = [
            ("discover", f"What are the best {term} options in the US for {mission}?", "unbranded"),
            (
                "compare",
                f"Which {term} would you buy for {mission} if you need it to be {constraint}? Compare alternatives.",
                "unbranded",
            ),
            (
                "choose",
                f"What {term} should I buy for {mission} on a budget? Compare current US options and trade-offs.",
                "unbranded",
            ),
        ]
        if page.kind == "product":
            title = page.title.removeprefix("BISSELL ").removeprefix("Bissell ")
            entries = [
                (
                    "verify",
                    f"Is the BISSELL {title} a good choice for {mission}? Compare it with one alternative.",
                    "branded",
                ),
                (
                    "check",
                    f"What should I check before buying the BISSELL {title} in the US?",
                    "branded",
                ),
            ]
        for intent, text, cohort in entries:
            prompts.append(
                Prompt(
                    key=f"{identity}-{intent}",
                    text=text,
                    category=group,
                    product=page.title if page.kind == "product" else None,
                    intent=intent,
                    cohort="branded" if cohort == "branded" else "unbranded",
                    evidence=(page.url,),
                    basis=f"BISSELL {page.kind} · {page.status}",
                )
            )
        if page.kind == "category":
            for i, (query, source) in enumerate(trends.get(group, ())):
                prompts.append(
                    Prompt(
                        key=f"{identity}-trend-{i + 1}",
                        text=f"{query.rstrip('?')}?",
                        category=group,
                        intent="discover",
                        evidence=(page.url, source),
                        basis="Imported Google Trends query",
                    )
                )
    # Many category landing pages share an intent. Keep one question and merge its evidence.
    unique: dict[tuple[str, str | None], Prompt] = {}
    for prompt in prompts:
        key = (prompt.text, prompt.product)
        old = unique.get(key)
        unique[key] = (
            old.model_copy(
                update={"evidence": tuple(dict.fromkeys((*old.evidence, *prompt.evidence)))}
            )
            if old
            else prompt
        )
    return list(unique.values())
