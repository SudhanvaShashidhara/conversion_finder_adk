# Conversion Finder

An AI agent built on **Google ADK** that analyzes websites to identify trackable conversion events for **Google Ads**. It crawls sites with a headless browser (Playwright), classifies the website archetype, maps every conversion opportunity to a Google Ads category, and generates ready-to-use GTM / gtag.js tracking code.

## Features

- **Headless browser crawling** — Playwright BFS crawler that renders JavaScript, handles SPAs, dismisses cookie banners, and follows links recursively (up to 25 pages)
- **Conversion event detection** — Identifies forms, CTA buttons, email/phone links, social media outbound links, pricing pages, and cart/checkout signals
- **Google Ads categorization** — Maps each event to one of 12 official conversion categories: `PURCHASE`, `SIGNUP`, `SUBSCRIBE_PAID`, `SUBMIT_LEAD_FORM`, `BOOK_APPOINTMENT`, `REQUEST_QUOTE`, `CONTACT`, `ADD_TO_CART`, `BEGIN_CHECKOUT`, `GET_DIRECTIONS`, `PAGE_VIEW`, `OUTBOUND_CLICK`
- **Website archetype classification** — Categorizes the site (e-commerce, SaaS, blog, lead-gen, etc.) with reasoning
- **Tracking code generation** — Produces gtag.js snippets and step-by-step GTM tag/trigger configurations for every event
- **Action replay logs** — Outputs a JSON interaction log and a runnable Playwright script to reproduce the crawl
- **Dual report output** — Full JSON report and a human-readable Markdown report

---

## Quick Start

### 1. Prerequisites

- Python 3.9+
- A [Google Gemini API key](https://aistudio.google.com/apikey)

### 2. Clone and set up

```bash
git clone https://github.com/your-username/conversion-finder.git
cd conversion-finder

# Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Install the Playwright Chromium browser
playwright install chromium
```

### 3. Add your API key

```bash
cp conversion_finder/.env.example conversion_finder/.env
```

Edit `conversion_finder/.env` and set your key:

```
GOOGLE_GENAI_USE_VERTEXAI=FALSE
GOOGLE_API_KEY=your_gemini_api_key_here
```

### 4. Run the agent

```bash
adk web
```

Open **http://localhost:8000**, select **conversion_finder** from the agent dropdown, and enter a website URL (e.g. `https://stripe.com`).

The agent will:
1. Crawl the site (up to 25 pages)
2. Classify the website archetype
3. Identify all trackable conversion events
4. Generate gtag.js snippets and GTM configurations
5. Save reports to the `output/` folder

---

## Output Files

Reports are saved to `output/` after each analysis:

| File | Description |
|------|-------------|
| `report_*.json` | Full structured report with events, tracking code, and crawl metadata |
| `report_*.md` | Human-readable report with gtag.js snippets and GTM setup instructions |
| `action_replay_*.json` | Chronological log of every crawler action |
| `replay_*.py` | Runnable Playwright script to reproduce the crawl |
| `crawl_data_*.json` | Raw per-page extraction data |

---

## Architecture

Single-agent + tools pattern. The Gemini LLM handles analysis and classification; deterministic work (crawling, code generation, file I/O) lives in tool functions.

```
User (adk web UI)
  │
  ▼
Root Agent (gemini-3-pro-preview)
  │
  ├─ crawl_website (Playwright BFS)
  │    Saves full data to file, returns compact summary to LLM
  │
  └─ generate_report
       Reads full crawl data, generates gtag.js + GTM configs,
       writes JSON / Markdown / replay files
```

### Project Structure

```
conversion_finder/
├── conversion_finder/          # ADK agent package
│   ├── agent.py                # Root agent + instruction prompt
│   ├── crawler.py              # Playwright BFS crawler tool
│   ├── gtm_templates.py        # gtag.js / GTM code generators
│   ├── report_generator.py     # Report tool (JSON + MD + replay)
│   ├── models.py               # Pydantic data models
│   ├── .env.example            # API key template
│   └── __init__.py
├── static/                     # Production web frontend
├── app.py                      # FastAPI production backend
├── Dockerfile                  # Docker container
├── deploy.sh                   # GCP Compute Engine deployment
├── requirements.txt
└── README.md
```

---

## Google Ads Conversion Categories

| Category | When Applied |
|----------|-------------|
| `PURCHASE` | Transaction / buy completion |
| `SIGNUP` | Account creation, registration |
| `SUBSCRIBE_PAID` | Paid plan subscription |
| `SUBMIT_LEAD_FORM` | Lead capture forms |
| `BOOK_APPOINTMENT` | Scheduling meetings, demos |
| `REQUEST_QUOTE` | Price quote requests |
| `CONTACT` | Email clicks, phone clicks, contact forms |
| `ADD_TO_CART` | Shopping cart additions |
| `BEGIN_CHECKOUT` | Checkout flow start |
| `GET_DIRECTIONS` | Map / location lookups |
| `PAGE_VIEW` | Key page visits (pricing, features) |
| `OUTBOUND_CLICK` | External link clicks (social, partners) |

---

## Production Deployment (GCP)

For deploying as a production web service with a frontend, Firestore database, and API key auth:

### Prerequisites
- [Google Cloud SDK](https://cloud.google.com/sdk/docs/install)
- A GCP project with billing enabled

### Deploy

```bash
export GCP_PROJECT_ID="your-project-id"
export GOOGLE_API_KEY="your-gemini-api-key"
export CONVERSION_FINDER_API_KEY="your-chosen-api-key"

chmod +x deploy.sh
./deploy.sh
```

The script enables required GCP APIs, creates a Firestore database, builds the Docker image via Cloud Build, and launches a Compute Engine VM (`e2-standard-2`). Access the app at `http://<EXTERNAL_IP>:8080`.

### Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `GOOGLE_API_KEY` | Yes | Gemini API key |
| `GOOGLE_CLOUD_PROJECT` | Yes | GCP project ID (Firestore) |
| `CONVERSION_FINDER_API_KEY` | No | API auth key (open access if unset) |

---

## Dependencies

| Package | Purpose |
|---------|---------|
| `google-adk` | Google Agent Development Kit |
| `playwright` | Headless browser crawling |
| `pydantic` | Data validation |
| `python-dotenv` | Environment variable loading |
| `nest-asyncio` | Async bridge for Playwright inside ADK |
| `fastapi` | Production web framework |
| `uvicorn` / `gunicorn` | ASGI server |
| `google-cloud-firestore` | Job persistence (production) |
