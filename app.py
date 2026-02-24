"""FastAPI backend for Conversion Finder — wraps the ADK agent for production use."""

from __future__ import annotations

import concurrent.futures
import glob
import json
import logging
import os
import re
import traceback
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("conversion_finder")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
API_KEY = os.environ.get("CONVERSION_FINDER_API_KEY", "")
GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY", "")
GCP_PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "")
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")

os.makedirs(OUTPUT_DIR, exist_ok=True)

# ---------------------------------------------------------------------------
# Lazy Firestore client (avoid crash on import if auth isn't ready)
# ---------------------------------------------------------------------------
_db = None


def get_db():
    """Lazily initialize Firestore client on first use."""
    global _db
    if _db is None:
        from google.cloud import firestore
        kwargs = {}
        if GCP_PROJECT:
            kwargs["project"] = GCP_PROJECT
        _db = firestore.Client(**kwargs)
        logger.info("Firestore client initialized (project=%s)", GCP_PROJECT or "auto-detect")
    return _db


# Thread pool for running agent jobs (max 2 concurrent crawls)
executor = concurrent.futures.ThreadPoolExecutor(max_workers=2)

# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------
app = FastAPI(title="Conversion Finder", version="1.0.0")

# Serve static files
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# ---------------------------------------------------------------------------
# Auth dependency
# ---------------------------------------------------------------------------
async def verify_api_key(request: Request):
    """Check X-API-Key header against configured key."""
    if not API_KEY:
        return  # No key configured = open access
    key = request.headers.get("X-API-Key") or request.query_params.get("api_key")
    if not key or key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------
class AnalyzeRequest(BaseModel):
    url: str
    max_pages: Optional[int] = 25


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.get("/")
async def root():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/health")
async def health():
    """Health check — returns 200 if the server is alive."""
    status = {"status": "ok", "google_api_key_set": bool(GOOGLE_API_KEY), "gcp_project": GCP_PROJECT or "not set"}
    # Test Firestore connection
    try:
        db = get_db()
        db.collection("jobs").limit(1).get()
        status["firestore"] = "connected"
    except Exception as e:
        status["firestore"] = f"error: {e}"
    return status


@app.post("/api/analyze", dependencies=[Depends(verify_api_key)])
async def analyze(req: AnalyzeRequest):
    """Submit a website URL for analysis. Returns a job_id to poll."""
    job_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    db = get_db()

    # Create pending job in Firestore
    db.collection("jobs").document(job_id).set({
        "job_id": job_id,
        "url": req.url,
        "max_pages": min(req.max_pages or 25, 25),
        "status": "pending",
        "created_at": now,
        "completed_at": None,
        "error": None,
    })

    # Launch agent in background thread
    executor.submit(_run_agent_job, job_id, req.url, min(req.max_pages or 25, 25))

    return {"job_id": job_id, "status": "pending"}


@app.get("/api/jobs/{job_id}", dependencies=[Depends(verify_api_key)])
async def get_job(job_id: str):
    """Get job status and results."""
    db = get_db()
    doc = db.collection("jobs").document(job_id).get()
    if not doc.exists:
        raise HTTPException(status_code=404, detail="Job not found")
    data = doc.to_dict()
    # Serialize datetime fields
    for key in ("created_at", "completed_at"):
        if key in data and data[key]:
            data[key] = data[key].isoformat() if hasattr(data[key], "isoformat") else str(data[key])
    return data


@app.get("/api/jobs", dependencies=[Depends(verify_api_key)])
async def list_jobs(limit: int = 20):
    """List recent analysis jobs (summary only)."""
    db = get_db()
    query = (
        db.collection("jobs")
        .order_by("created_at", direction="DESCENDING")
        .limit(limit)
    )
    jobs = []
    for doc in query.stream():
        d = doc.to_dict()
        for key in ("created_at", "completed_at"):
            if key in d and d[key]:
                d[key] = d[key].isoformat() if hasattr(d[key], "isoformat") else str(d[key])
        jobs.append({
            "job_id": d.get("job_id"),
            "url": d.get("url"),
            "status": d.get("status"),
            "created_at": d.get("created_at"),
            "archetype": d.get("archetype"),
            "events_count": len(d.get("conversion_events", []) or []),
        })
    return {"jobs": jobs}


# ---------------------------------------------------------------------------
# Background agent runner
# ---------------------------------------------------------------------------
def _run_agent_job(job_id: str, url: str, max_pages: int):
    """Run the ADK agent in a background thread."""
    try:
        db = get_db()

        # Update status to running
        db.collection("jobs").document(job_id).update({"status": "running"})
        logger.info("Job %s: starting analysis of %s", job_id, url)

        # Set the Gemini API key in the environment for this thread
        if GOOGLE_API_KEY:
            os.environ["GOOGLE_API_KEY"] = GOOGLE_API_KEY

        # Lazy import — agent + Playwright are heavy, only load when needed
        from google.genai import types
        from google.adk.runners import InMemoryRunner
        from conversion_finder.agent import root_agent

        # Create an InMemoryRunner (handles session/artifact services internally)
        runner = InMemoryRunner(agent=root_agent, app_name="conversion_finder")

        # Build the user message
        user_message = types.Content(
            role="user",
            parts=[types.Part(text=f"Analyze this website: {url}")]
        )

        # Run the agent synchronously (we're already in a thread)
        for event in runner.run(
            user_id="api",
            session_id=job_id,
            new_message=user_message,
        ):
            pass  # Events flow through; tools execute automatically

        # Agent finished — parse the output files
        result_data = _parse_latest_output(url)
        logger.info("Job %s: completed successfully", job_id)

        # Save results to Firestore
        db.collection("jobs").document(job_id).update({
            "status": "completed",
            "completed_at": datetime.now(timezone.utc),
            **result_data,
        })

    except Exception as e:
        logger.error("Job %s: failed — %s\n%s", job_id, e, traceback.format_exc())
        try:
            db = get_db()
            db.collection("jobs").document(job_id).update({
                "status": "error",
                "error": str(e)[:2000],
                "completed_at": datetime.now(timezone.utc),
            })
        except Exception:
            logger.error("Job %s: failed to write error to Firestore", job_id)


def _sanitize_domain(url: str) -> str:
    """Extract filesystem-safe domain from URL."""
    from urllib.parse import urlparse
    host = urlparse(url).netloc or url
    return re.sub(r"[^a-zA-Z0-9\-]", "_", host)


def _parse_latest_output(url: str) -> dict:
    """Read the latest report files for the given URL and return structured data."""
    domain = _sanitize_domain(url)

    # Find latest report JSON
    pattern = os.path.join(OUTPUT_DIR, f"report_{domain}_*.json")
    json_files = sorted(glob.glob(pattern), reverse=True)
    if not json_files:
        return {"error": "No report file generated by agent"}

    report_path = json_files[0]
    with open(report_path, "r", encoding="utf-8") as f:
        report = json.load(f)

    # Find latest markdown report
    md_pattern = os.path.join(OUTPUT_DIR, f"report_{domain}_*.md")
    md_files = sorted(glob.glob(md_pattern), reverse=True)
    markdown_content = ""
    if md_files:
        with open(md_files[0], "r", encoding="utf-8") as f:
            markdown_content = f.read()

    # Extract structured data for Firestore
    classification = report.get("classification", {})
    metadata = report.get("metadata", {})

    return {
        "archetype": classification.get("archetype", "unknown"),
        "archetype_reasoning": classification.get("reasoning", ""),
        "summary": report.get("summary", ""),
        "conversion_events": report.get("conversion_events", []),
        "recommendations": report.get("recommendations", []),
        "crawl_stats": {
            "pages_crawled": metadata.get("pages_crawled", 0),
            "crawl_duration_seconds": metadata.get("crawl_duration_seconds", 0),
            "crawl_errors": metadata.get("crawl_errors", []),
        },
        "markdown_report": markdown_content,
    }
