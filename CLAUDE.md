# Conversion Finder

Google Ads conversion event discovery agent. Crawls websites with a headless browser, identifies trackable conversion events (forms, CTAs, contact info, e-commerce signals), and generates gtag.js/GTM implementation code with reports.

## Architecture

- **Google ADK agent** (`conversion_finder/agent.py`) — orchestrates the workflow using Gemini (`gemini-3-pro-preview`), with two tools: `crawl_website` and `generate_report`
- **FastAPI backend** (`app.py`) — production API wrapping the ADK agent, async job queue with Firestore persistence
- **Playwright crawler** (`conversion_finder/crawler.py`) — headless Chromium BFS crawl (max 25 pages), extracts forms/CTAs/contact info/pricing signals, saves full data to JSON, returns compact summary to LLM
- **Report generator** (`conversion_finder/report_generator.py`) — takes LLM analysis + crawl data, enriches with gtag.js snippets and GTM configs, outputs JSON/Markdown/action replay/Playwright script to `output/`
- **GTM templates** (`conversion_finder/gtm_templates.py`) — generates gtag.js event snippets and GTM tag+trigger configurations
- **Data models** (`conversion_finder/models.py`) — Pydantic models for crawl results, forms, CTAs, contact info, interaction logs

## Key Files

```
app.py                              # FastAPI server (port 8080 via gunicorn)
conversion_finder/
  agent.py                          # ADK Agent definition + system prompt
  crawler.py                        # Playwright website crawler
  report_generator.py               # Report file generation
  gtm_templates.py                  # gtag.js / GTM code generators
  models.py                         # Pydantic data models
static/                             # Frontend (index.html, style.css, app.js)
output/                             # Generated reports (gitignored)
Dockerfile                          # Production container (python:3.11-slim + Playwright)
deploy.sh                           # Deployment script
requirements.txt                    # Python dependencies
```

## Tech Stack

- Python 3.11 (3.9 in local venv)
- Google ADK (`google-adk`) for agent orchestration
- Playwright (async, Chromium) for web crawling
- FastAPI + Uvicorn + Gunicorn for the API server
- Pydantic v2 for data validation
- Google Cloud Firestore for job persistence
- nest-asyncio for event loop compatibility

## Development

```bash
# Activate venv
source .venv/bin/activate

# Install deps
pip install -r requirements.txt
playwright install chromium

# Run locally
uvicorn app:app --reload --port 8080

# Required env vars
GOOGLE_API_KEY=...              # Gemini API key
GOOGLE_CLOUD_PROJECT=...        # GCP project for Firestore
CONVERSION_FINDER_API_KEY=...   # Optional API auth key
```

## API Endpoints

- `GET /` — serves static frontend
- `GET /health` — health check (Firestore connectivity)
- `POST /api/analyze` — submit URL for analysis (returns job_id)
- `GET /api/jobs/{job_id}` — poll job status/results
- `GET /api/jobs` — list recent jobs

## Conventions

- Agent tools return compact summaries to minimize LLM token usage; full data saved to files
- Crawl data files: `output/crawl_data_{domain}_{timestamp}.json`
- Report files: `output/report_{domain}_{timestamp}.{json,md}`
- Google Ads conversion categories: PURCHASE, SIGNUP, SUBSCRIBE_PAID, SUBMIT_LEAD_FORM, BOOK_APPOINTMENT, REQUEST_QUOTE, CONTACT, ADD_TO_CART, BEGIN_CHECKOUT, GET_DIRECTIONS, PAGE_VIEW, OUTBOUND_CLICK
- Trigger types: form_submit, button_click, page_view, outbound_click
- CSS selectors from crawl data are used directly in generated tracking code
- URL normalization strips fragments, tracking params (utm_*, fbclid, gclid)
- Docker runs single gunicorn worker with 300s timeout (Playwright is memory-heavy)
