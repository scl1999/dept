from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Page(Record):
    url: HttpUrl
    kind: Literal["product", "category", "content"]
    title: str
    sku: str | None = None
    summary: str = ""
    status: Literal["sitemap", "fetched", "blocked", "error"] = "sitemap"
    signals: tuple[str, ...] = ()


class Prompt(Record):
    key: str
    text: str
    category: str
    intent: str
    product: str | None = None
    cohort: Literal["unbranded", "branded"] = "unbranded"
    evidence: tuple[HttpUrl, ...] = ()
    basis: str = "Catalogue evidence"


class Model(Record):
    key: str
    label: str
    family: str
    id: str | None = None
    search: str = "none"
    fetch: str = "none"
    unavailable: str | None = None


SourceType = Literal[
    "Independent testing",
    "Buying guide or list",
    "Government or standards",
    "Manufacturer",
    "Retailer",
    "Forum",
    "Social or video",
    "Wikipedia",
    "News",
    "Other or unknown",
]
Reason = Literal[
    "Verified claims",
    "Technical specifications",
    "Certification",
    "Awards",
    "Energy savings",
    "Buying advice",
    "Independent testing",
    "Customer experience",
    "Price or availability",
    "Brand recognition",
    "News coverage",
]


class Entity(Record):
    brand: str = Field(min_length=1, max_length=80)
    product: str | None = Field(default=None, max_length=100)
    reasons: tuple[Reason, ...] = ()


class Citation(Record):
    url: HttpUrl
    title: str = Field(default="", max_length=600)
    excerpt: str = Field(default="", max_length=4000)
    source_type: SourceType = "Other or unknown"
    attribution: Literal["rules", "structured", "reviewed", "unattributed"] = "unattributed"
    entities: tuple[Entity, ...] = ()
    signals: tuple[str, ...] = ()


class Answer(Record):
    text: str = Field(default="", max_length=50000)
    citations: tuple[Citation, ...] = Field(default=(), max_length=80)
    retrieved_results: tuple[HttpUrl, ...] = Field(default=(), max_length=100)
    search_results: tuple[HttpUrl, ...] = Field(default=(), max_length=100)
    search_basis: str = ""
    provenance: str = ""
    observed_at: str | None = None
    region: str = "US"


class Cell(Record):
    prompt_key: str
    model_key: str
    repeat_no: int = 1
    state: Literal["pending", "running", "complete", "failed", "unavailable", "interrupted"]
    answer: Answer | None = None
    error: str | None = None


class Snapshot(Record):
    label: str
    mode: Literal["demo", "live", "surface"]
    prompts: tuple[Prompt, ...]
    models: tuple[Model, ...]
    cells: tuple[Cell, ...]
    catalog_count: int = 0
    card_version: int = 1
    classify: bool = True


class Ranking(Record):
    key: str
    label: str
    count: int
    share: float


class Report(Record):
    eligible_citations: int
    attributed_citations: int
    completed: int
    expected: int
    statuses: dict[str, int]
    brands: list[Ranking]
    products: list[Ranking]
    source_types: list[Ranking]
    reasons: dict[str, list[Ranking]]
    product_sources: dict[str, list[Ranking]]
    signals: list[Ranking]
    serp_observations: int
    serp_overlap: int
    serp_citations: int


def canonical_url(url: str) -> str:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().removeprefix("www.")
    path = (parts.path or "/").rstrip("/") or "/"
    tracking = {"gclid", "fbclid", "msclkid", "ref", "ref_", "tag", "utm", "srsltid"}
    parameters = sorted(
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in tracking
    )
    return urlunsplit(("https", host, path, urlencode(parameters), ""))


def merged_citations(answer: Answer) -> list[Citation]:
    groups: defaultdict[str, list[Citation]] = defaultdict(list)
    for citation in answer.citations:
        groups[canonical_url(str(citation.url))].append(citation)
    merged = []
    for group in groups.values():
        first = group[0]
        merged.append(
            first.model_copy(
                update={
                    "entities": tuple(
                        dict.fromkeys(entity for ref in group for entity in ref.entities)
                    ),
                    "signals": tuple(
                        dict.fromkeys(signal for ref in group for signal in ref.signals)
                    ),
                }
            )
        )
    return merged


def ranked(counts: Counter[str], denominator: int) -> list[Ranking]:
    return [
        Ranking(
            key=key,
            label=key,
            count=count,
            share=round(100 * count / denominator, 1) if denominator else 0,
        )
        for key, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    ]


def report(cells: list[Cell]) -> Report:
    statuses: Counter[str] = Counter(cell.state for cell in cells)
    brands: Counter[str] = Counter()
    products: Counter[str] = Counter()
    types: Counter[str] = Counter()
    signals: Counter[str] = Counter()
    reasons: defaultdict[str, Counter[str]] = defaultdict(Counter)
    product_sources: defaultdict[str, Counter[str]] = defaultdict(Counter)
    total = attributed = serp_observations = serp_overlap = serp_citations = 0
    for cell in cells:
        if cell.state != "complete" or cell.answer is None:
            continue
        serp = {canonical_url(str(link)) for link in cell.answer.search_results}
        serp_observations += bool(serp)
        for ref in merged_citations(cell.answer):
            total += 1
            attributed += bool(ref.entities)
            serp_citations += bool(serp)
            serp_overlap += canonical_url(str(ref.url)) in serp
            brands.update({entity.brand for entity in ref.entities})
            named: defaultdict[str, set[str]] = defaultdict(set)
            for entity in ref.entities:
                if entity.product:
                    named[f"{entity.brand} {entity.product}"].update(entity.reasons)
            products.update(set(named))
            for key, categories in named.items():
                reasons[key].update(categories)
                product_sources[key].update([ref.source_type])
            types.update([ref.source_type])
            signals.update(set(ref.signals))
    return Report(
        eligible_citations=total,
        attributed_citations=attributed,
        completed=statuses["complete"],
        expected=len(cells),
        statuses=dict(statuses),
        brands=ranked(brands, sum(brands.values())),
        products=ranked(products, sum(products.values())),
        source_types=ranked(types, total),
        signals=ranked(signals, total),
        reasons={key: ranked(items, products[key]) for key, items in reasons.items()},
        product_sources={
            key: ranked(items, products[key]) for key, items in product_sources.items()
        },
        serp_observations=serp_observations,
        serp_overlap=serp_overlap,
        serp_citations=serp_citations,
    )


BRANDS = {
    "BISSELL": (
        "Little Green",
        "CrossWave",
        "CleanView",
        "ProHeat",
        "Big Green",
        "PowerFresh",
        "FlexClean",
        "SurfaceSense",
        "Pet Hair Eraser",
        "TurboClean",
    ),
    "Shark": ("StainStriker", "HydroVac", "Stratos", "Navigator", "Steam & Scrub", "PowerDetect"),
    "Hoover": ("CleanSlate", "SmartWash", "PowerDash", "ONEPWR", "FloorMate", "WindTunnel"),
    "Tineco": ("Floor One", "iFloor", "Carpet One", "Pure One"),
    "Dyson": ("WashG1", "V15 Detect", "V12 Detect", "Gen5detect", "Ball Animal"),
    "Rug Doctor": ("Mighty Pro", "Pet Portable Spot Cleaner", "Deep Carpet Cleaner"),
    "Kärcher": ("SE 3 Compact", "FC 7"),
    "Dirt Devil": ("Portable Spot Cleaner", "Endura"),
    "Eureka": ("PowerSpeed", "RapidWash"),
    "Roborock": ("Dyad", "Flexi", "Saros"),
}


def contains(text: str, phrase: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text, re.IGNORECASE))


def evidence_labels(text: str) -> tuple[Reason, ...]:
    keywords: tuple[tuple[Reason, str], ...] = (
        ("Verified claims", r"verified|test(?:ed|ing) shows|substantiated"),
        (
            "Technical specifications",
            r"\d\s*(?:oz\b|lb\b|lbs\b|watt|ft\b|minutes)|suction|tank capacity|cord length",
        ),
        ("Certification", r"certifi|energy star|carpet and rug institute|pet proven"),
        ("Awards", r"award|editors[’\'] choice"),
        ("Energy savings", r"energy sav|less electricity|energy efficien"),
        ("Buying advice", r"best (?:for|overall|value)|buying guide|top pick|recommended for"),
        ("Independent testing", r"lab test|hands.on test|we tested|independent test"),
        ("Customer experience", r"customer review|owner report|reviewers|user feedback"),
        ("Price or availability", r"\$\d|price|in stock|available at"),
        ("Brand recognition", r"well.known|popular brand|household name"),
        ("News coverage", r"press release|announced|news report"),
    )
    return tuple(label for label, pattern in keywords if re.search(pattern, text, re.IGNORECASE))


def source_type(url: str, title: str) -> SourceType:
    host = urlsplit(url).hostname or ""
    domain = host.removeprefix("www.")
    if domain.endswith(".gov") or domain in {"carpet-rug.org", "energystar.gov", "ul.com"}:
        return "Government or standards"
    if domain == "wikipedia.org" or domain.endswith(".wikipedia.org"):
        return "Wikipedia"
    if domain in {"reddit.com", "quora.com"} or domain.startswith("forum."):
        return "Forum"
    if domain in {"youtube.com", "youtu.be", "tiktok.com", "instagram.com", "facebook.com"}:
        return "Social or video"
    if domain in {
        "walmart.com",
        "amazon.com",
        "target.com",
        "lowes.com",
        "homedepot.com",
        "bestbuy.com",
        "costco.com",
    }:
        return "Retailer"
    if domain in {
        "bissell.com",
        "sharkclean.com",
        "hoover.com",
        "tineco.com",
        "dyson.com",
        "rugdoctor.com",
        "global.tineco.com",
        "kaercher.com",
    }:
        return "Manufacturer"
    if domain in {"consumerreports.org", "goodhousekeeping.com", "rtings.com", "vacuumwars.com"}:
        return "Independent testing"
    if re.search(r"\bbest\b|top \d+|buying guide", title, re.IGNORECASE) or "/wirecutter/" in url:
        return "Buying guide or list"
    if domain in {"reuters.com", "apnews.com", "bbc.com", "cnbc.com", "nytimes.com"}:
        return "News"
    return "Other or unknown"


def cite(url: str, title: str, excerpt: str) -> Citation:
    local = f"{title} {excerpt}"
    entities: list[Entity] = []
    labels = evidence_labels(local)
    brands = [brand for brand, _ in BRANDS.items() if contains(local, brand)]
    named = {
        brand: tuple(product for product in products if contains(local, product))
        for brand, products in BRANDS.items()
    }
    for brand, products in named.items():
        if products:
            entities.extend(
                Entity(brand=brand, product=product, reasons=labels if len(brands) < 2 else ())
                for product in products
                if brand in brands or sum(product in p for p in named.values()) == 1
            )
        elif brand in brands:
            entities.append(Entity(brand=brand, reasons=labels if len(brands) == 1 else ()))
    signals = tuple(
        signal
        for signal, present in (
            ("Quantified specs", "Technical specifications" in labels),
            ("Independent tests", "Independent testing" in labels),
            ("Price or stock details", "Price or availability" in labels),
            ("Certification reference", "Certification" in labels),
            (
                "Guide or list title",
                bool(re.search(r"\bbest\b|top \d+|buying guide", title, re.IGNORECASE)),
            ),
        )
        if present
    )
    return Citation(
        url=HttpUrl(url),
        title=title[:600],
        excerpt=excerpt[:4000],
        source_type=source_type(url, title),
        entities=tuple(entities),
        signals=signals,
        attribution="rules" if entities else "unattributed",
    )
