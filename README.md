# BISSELL AI Visibility Scan

A DEPT® take-home prototype for e-commerce and search teams. It compares how often shopping answers cite BISSELL and competing products, then exposes the exact prompts, source links and evidence behind the rankings. The walkthrough dataset is labelled illustrative. Live OpenRouter runs and consumer browser observations appear as separate datasets.

## Run the walkthrough

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
npm --prefix web ci
npm --prefix web run build
.venv/bin/uvicorn visibility.api:app --host 127.0.0.1 --port 8000
```

Open [the local dashboard](http://127.0.0.1:8000). The walkthrough works without credentials or a database. Open **Evidence** to see a product’s supporting citations and **Coverage** to inspect a prompt across models.

## Collect measured evidence

```sh
docker compose up -d db
.venv/bin/visibility migrate
.venv/bin/visibility models
.venv/bin/visibility crawl --details 8
.venv/bin/visibility prompts --source catalog --category 'Portable carpet cleaners' --limit 5
.venv/bin/visibility scan --source demo --category 'Portable carpet cleaners' \
  --limit 1 --budget-usd 5.00 --workers 3 --label 'Portable carpet pilot'
.venv/bin/visibility eval
```

Set `VISIBILITY_DATABASE_URL` if you run a different local PostgreSQL 16+ instance. The collector reads `OPENROUTER_API_KEY_SCL` from the process environment or `/home/sam/.local_secrets/.env`. Only the backend uses the key. Start with one question and inspect the coverage and spend before increasing the sample. Each selected prompt is paired with all 12 slots by default. `--prompt` is repeatable and accepts exact keys from `visibility prompts`. `--repeat` runs fresh calls. `--model` explicitly narrows a diagnostic run. Missing catalogue IDs stay visible as unavailable. The scan budget covers conservative pre-dispatch reservations, and OpenRouter separately stops the server-tool loop on its configured step or cost limit. A provider can report additional final-turn charges. `visibility spend SCAN_ID` shows confirmed cost, missing costs, retries, tokens and latency. `visibility reconcile SCAN_ID` looks up generations with receipts, and `visibility record-fx YYYY-MM-DD RATE SOURCE` assigns a locally recorded GBP-per-USD rate for the usage date. Tool amounts included in the OpenRouter debit are attributed once.

The crawler discovers public US product, category and content URLs using `robots.txt` and the official sitemaps. `--details` controls how many HTML pages it attempts. Sitemap-only and access-limited entries remain visible in the inventory. Keep the detail batch modest when testing access. Imported Trends suggestions use a CSV with `category,term,source_url` and `--trends PATH` on catalog prompts or scans. Trends terminology can shape the sample. It cannot give us a distribution of private assistant questions.

### Consumer interfaces and organic results

Repeat the same prompt in Google AI Mode, Alexa for Shopping, or ChatGPT shopping using a controlled browser session. Record the observed interface, actual region, signed-in or personalization context, time, visible answer and source links. `visibility import-surfaces PATH --prompt PROMPT_KEY` builds the browser dataset from a JSON array with fields `prompt_key`, `surface`, `observed_at` (ISO 8601 with offset), `region`, `session_context`, `state`, `answer`, `citations` (`url`, `title`, `excerpt`) and optional `limitation`. Accepted surface keys are `google-ai-mode`, `alexa-shopping` and `chatgpt-shopping`. Use `unavailable` and the specific limitation if the result is gated. Pending rows preserve the separate coverage gap. No purchase action is part of the scan.

Use `visibility import-serp SCAN_ID PROMPT_KEY PATH` to attach an ordered JSON array of URLs from a matching organic search or a labelled research proxy. The pilot uses a research proxy because the Google browser session reached a CAPTCHA. An independent result list stays separate from a model’s own retrieved candidates. Compare within question, region, date and source. Overlap describes an association.

### How to read the figures

- **Brand and product share** counts unique `(answer, canonical URL, entity)` attributions and divides by all attributions of the same kind in the chosen cohort. A single citation can credit multiple brands or product families. Keep branded prompts separate when comparing discoverability.
- **Source type** groups cited sources by publication format. **What sources support** describes evidence near a citation, such as a test, specification or price. The denominator for a product reason is that product’s attributed citations. A citation can support multiple reasons.
- **Coverage** includes each planned slot. A complete answer may lack qualifying citations. Retrieved URLs count only when linked or attached in the answer. Access limits, timeouts and unverified links stay out of ranking denominators.
- **Page content** signals describe captured excerpts and available HTML. Public page access varies by user agent. Training controls, search inclusion and citation eligibility can differ by platform.

[Commercial walkthrough](documentation/walkthrough.md) · [Research and pilot scope](documentation/research.md)

## Local pilot archive

This checkout contains a private PostgreSQL archive at `var/backups/visibility-pilot.pg_dump`. To recreate the measured dashboard after restarting PostgreSQL, restore the archive into an empty local database with `pg_restore --no-owner --no-acl --dbname "$VISIBILITY_DATABASE_URL" var/backups/visibility-pilot.pg_dump`, then start the server with the same database URL. The archive is excluded from Git.
