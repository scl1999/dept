from pathlib import Path
from urllib.parse import quote_plus

from pydantic import HttpUrl

from visibility.catalog import build_prompts, classify_url
from visibility.config import ROOT, load_card
from visibility.domain import Answer, Cell, Model, Prompt, Snapshot, cite

SOURCES = {
    "Portable carpet cleaners": (
        (
            "https://www.bissell.com/en-us/product/little-green-portable-carpet-upholstery-cleaner-1400B.html",
            "BISSELL Little Green",
            "The BISSELL Little Green is designed for spots and stains on upholstery and has a 48 oz tank.",
        ),
        (
            "https://www.sharkclean.com/products/shark-stainstriker-portable-carpet-upholstery-cleaner-zidPX201",
            "Shark StainStriker",
            "Shark StainStriker is a compact option for spot cleaning pet messes.",
        ),
        (
            "https://hoover.com/products/cleanslate-pet-carpet-upholstery-spot-cleaner",
            "Hoover CleanSlate",
            "The Hoover CleanSlate offers interchangeable tools. Check current price before ordering.",
        ),
        (
            "https://www.goodhousekeeping.com/appliances/carpet-cleaner-reviews/g39850799/best-portable-carpet-cleaners/",
            "Best portable carpet cleaners",
            "We tested the BISSELL Little Green on upholstery stains and found it easy to carry.",
        ),
    ),
    "Wet dry vacuums": (
        (
            "https://www.bissell.com/en-us/product/crosswave-multisurface-wet-dry-vac-1785A.html",
            "BISSELL CrossWave",
            "BISSELL CrossWave vacuums and washes with separate clean and dirty tank capacity.",
        ),
        (
            "https://us.tineco.com/products/floor-one-s5.html",
            "Tineco Floor One S5",
            "Tineco Floor One uses a self-cleaning cycle. Check current price and stock.",
        ),
        (
            "https://www.sharkclean.com/",
            "Shark HydroVac",
            "Shark HydroVac is best for someone who wants to mop sealed hard floors in the same pass.",
        ),
        (
            "https://vacuumwars.com/best-vacuum-mop-combos/",
            "Best vacuum mop combos",
            "We tested Tineco Floor One on dried stains and compared maintenance time.",
        ),
    ),
    "Upright carpet cleaners": (
        (
            "https://www.bissell.com/en-us/product/proheat-2x-revolution-pet-pro-carpet-cleaner-1986.html",
            "BISSELL ProHeat",
            "BISSELL ProHeat lists tank capacity and several cleaning modes.",
        ),
        (
            "https://hoover.com/products/smartwash-automatic-carpet-cleaner",
            "Hoover SmartWash",
            "Hoover SmartWash automates wash and dry passes. It is often recommended for cleaning whole rooms.",
        ),
        (
            "https://www.rugdoctor.com/",
            "Rug Doctor Mighty Pro",
            "Rug Doctor Mighty Pro offers a high-capacity tank. Compare the price of rental versus purchase.",
        ),
        (
            "https://www.goodhousekeeping.com/appliances/carpet-cleaner-reviews/g3121/best-carpet-cleaners/",
            "Best carpet cleaners",
            "We tested BISSELL ProHeat on set-in stains and evaluated water recovery.",
        ),
    ),
}


def demo_prompts() -> tuple[Prompt, ...]:
    root = "https://www.bissell.com/en-us/category/"
    categories = [
        f"{root}products-carpetcleaners-portablecarpetcleaners/",
        f"{root}products-wetdryvacuumsandspinmops-crosswave/",
        f"{root}products-carpetcleaners-uprightcarpetcleaners/",
    ]
    pages = [classify_url(url) for url in categories]
    pages += [classify_url(refs[0][0]) for refs in SOURCES.values()]
    return tuple(build_prompts(pages))


def demo() -> Snapshot:
    prompts = demo_prompts()
    models = load_card().models
    cells = []
    for i, prompt in enumerate(prompts):
        sources = SOURCES[prompt.category]
        for j, model in enumerate(models):
            if not model.id:
                cells.append(
                    Cell(
                        prompt_key=prompt.key,
                        model_key=model.key,
                        state="unavailable",
                        error=model.unavailable,
                    )
                )
                continue
            indices = ((i + j) % 4, (i + 2 * j + 1) % 4, 0 if (i + j) % 3 == 0 else 3)
            refs = tuple(cite(*sources[idx]) for idx in dict.fromkeys(indices))
            links = tuple(HttpUrl(source[0]) for source in sources[: (i + j) % 3 + 1])
            answer = Answer(
                text=" ".join(ref.excerpt for ref in refs),
                citations=refs,
                search_results=links,
                provenance="Illustrative walkthrough data · simulated answer and search list",
            )
            cells.append(
                Cell(prompt_key=prompt.key, model_key=model.key, state="complete", answer=answer)
            )
    return Snapshot(
        label="Bissell walkthrough",
        mode="demo",
        models=models,
        prompts=prompts,
        cells=tuple(cells),
        catalog_count=0,
    )


def load_seed() -> Snapshot:
    seed = Path(ROOT / "data/demo.json")
    return Snapshot.model_validate_json(seed.read_text()) if seed.is_file() else demo()


def surface_url(model: Model, prompt: Prompt) -> str:
    if model.key == "google-ai-mode":
        return f"https://www.google.com/search?udm=50&hl=en&gl=us&q={quote_plus(prompt.text)}"
    if model.key == "chatgpt-shopping":
        return "https://chatgpt.com/"
    return "https://www.amazon.com/"
