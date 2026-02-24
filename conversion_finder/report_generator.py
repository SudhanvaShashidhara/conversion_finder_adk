"""Report generation tool for the Conversion Finder agent.

This is a single tool that takes the LLM's analysis results and generates
all output files: JSON report, Markdown report, action replay log, and
Playwright replay script. It also generates gtag.js and GTM code internally
so the LLM doesn't have to.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from urllib.parse import urlparse

from .gtm_templates import generate_gtag_snippet, generate_gtm_config


def _get_output_dir() -> str:
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    output_dir = os.path.join(base, "output")
    os.makedirs(output_dir, exist_ok=True)
    return output_dir


def _sanitize_domain(url: str) -> str:
    host = urlparse(url).netloc or url
    return re.sub(r"[^a-zA-Z0-9\-]", "_", host)


def generate_report(
    website_url: str,
    crawl_data_file: str,
    archetype: str,
    archetype_reasoning: str,
    summary: str,
    conversion_events_json: str,
    recommendations_json: str,
) -> dict:
    """Generates all output files: JSON report, Markdown report, action replay log, and Playwright script.

    This tool reads the full crawl data from the saved file, enriches each
    conversion event with gtag.js code and GTM configuration, then writes
    all report files to the output/ directory.

    Args:
        website_url: The analyzed website URL.
        crawl_data_file: Path to the crawl data JSON file (from crawl_website result).
        archetype: Website archetype (e.g. 'e-commerce', 'saas', 'blog').
        archetype_reasoning: Why this archetype was chosen (1-2 sentences).
        summary: Executive summary of the website (2-4 sentences).
        conversion_events_json: JSON string - a list of conversion event objects. Each object needs: event_name (str), description (str), google_ads_category (str), trigger_type (str: form_submit/button_click/page_view/outbound_click), trigger_selector (str or null), source_page (str), confidence (str: high/medium/low).
        recommendations_json: JSON string - a list of recommendation strings.

    Returns:
        A dict with status, file paths, and a brief summary of what was generated.
    """
    output_dir = _get_output_dir()
    domain = _sanitize_domain(website_url)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # Parse the LLM's conversion events
    try:
        conversion_events = json.loads(conversion_events_json)
    except (json.JSONDecodeError, TypeError):
        conversion_events = []

    try:
        recommendations = json.loads(recommendations_json)
    except (json.JSONDecodeError, TypeError):
        recommendations = []

    # Load full crawl data from file
    crawl_data = {}
    interaction_log = []
    replay_script = ""
    try:
        with open(crawl_data_file, "r", encoding="utf-8") as f:
            crawl_data = json.load(f)
        interaction_log = crawl_data.get("interaction_log", [])
        replay_script = crawl_data.get("replay_script", "")
    except Exception as e:
        crawl_data = {"error": f"Could not read crawl data: {str(e)}"}

    # Enrich each conversion event with gtag.js and GTM code
    enriched_events = []
    for event in conversion_events:
        event_name = event.get("event_name", "unknown_event")
        category = event.get("google_ads_category", "PAGE_VIEW")
        trigger_type = event.get("trigger_type", "page_view")
        trigger_selector = event.get("trigger_selector")
        source_page = event.get("source_page", "")

        # Generate gtag.js snippet
        gtag_snippet = generate_gtag_snippet(
            event_name=event_name,
            conversion_category=category,
            trigger_type=trigger_type,
            trigger_selector=trigger_selector,
        )

        # Generate GTM config
        gtm_config = generate_gtm_config(
            event_name=event_name,
            conversion_category=category,
            trigger_type=trigger_type,
            trigger_selector=trigger_selector,
            trigger_url=source_page,
        )

        enriched_event = {
            **event,
            "gtag_snippet": gtag_snippet,
            "gtm_config": gtm_config,
        }
        enriched_events.append(enriched_event)

    # === Build JSON Report ===
    json_report = {
        "metadata": {
            "website_url": website_url,
            "analysis_timestamp": datetime.now().isoformat(),
            "agent_version": "1.0.0",
            "pages_crawled": crawl_data.get("pages_crawled", 0),
            "crawl_duration_seconds": crawl_data.get("crawl_duration_seconds", 0),
            "crawl_errors": crawl_data.get("errors", []),
        },
        "classification": {
            "archetype": archetype,
            "reasoning": archetype_reasoning,
        },
        "summary": summary,
        "conversion_events": enriched_events,
        "action_replay_log": interaction_log,
        "recommendations": recommendations,
    }

    json_path = os.path.join(output_dir, f"report_{domain}_{timestamp}.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(json_report, f, indent=2, ensure_ascii=False)

    # === Save Action Replay Log ===
    action_log_path = os.path.join(output_dir, f"action_replay_{domain}_{timestamp}.json")
    with open(action_log_path, "w", encoding="utf-8") as f:
        json.dump(interaction_log, f, indent=2, ensure_ascii=False)

    # === Save Playwright Replay Script ===
    script_path = os.path.join(output_dir, f"replay_{domain}_{timestamp}.py")
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(replay_script)

    # === Build Markdown Report ===
    md_lines = [
        f"# Conversion Finder Report: {website_url}",
        f"*Generated on {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*",
        "",
        "---",
        "",
        "## Website Classification",
        f"- **Archetype**: {archetype}",
        f"- **Reasoning**: {archetype_reasoning}",
        "",
        "---",
        "",
        "## Executive Summary",
        summary,
        "",
        "---",
        "",
        f"## Conversion Events ({len(enriched_events)})",
        "",
    ]

    for i, event in enumerate(enriched_events, 1):
        md_lines.extend([
            f"### {i}. {event.get('event_name', 'unknown')}",
            f"- **Google Ads Category**: `{event.get('google_ads_category', 'N/A')}`",
            f"- **Description**: {event.get('description', '')}",
            f"- **Trigger Type**: {event.get('trigger_type', '')}",
            f"- **Trigger Selector**: `{event.get('trigger_selector', 'N/A')}`",
            f"- **Source Page**: {event.get('source_page', '')}",
            f"- **Confidence**: {event.get('confidence', 'medium')}",
            "",
        ])

        gtag = event.get("gtag_snippet", "")
        if gtag:
            md_lines.extend(["#### gtag.js Implementation", "```javascript", gtag, "```", ""])

        gtm = event.get("gtm_config", {})
        instructions = gtm.get("instructions", "")
        if instructions:
            md_lines.extend(["#### GTM Setup Instructions", "```", instructions, "```", ""])

        md_lines.extend(["---", ""])

    if recommendations:
        md_lines.extend(["## Recommendations", ""])
        for j, rec in enumerate(recommendations, 1):
            md_lines.append(f"{j}. {rec}")
        md_lines.extend(["", "---", ""])

    md_lines.extend([
        "## Output Files",
        f"- **JSON Report**: `{os.path.basename(json_path)}`",
        f"- **Action Replay Log**: `{os.path.basename(action_log_path)}`",
        f"- **Playwright Script**: `{os.path.basename(script_path)}`",
        "",
        "---",
        "*Report generated by Conversion Finder Agent v1.0.0*",
    ])

    md_content = "\n".join(md_lines)
    md_path = os.path.join(output_dir, f"report_{domain}_{timestamp}.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_content)

    return {
        "status": "success",
        "message": f"All reports generated successfully. {len(enriched_events)} conversion events with tracking code.",
        "files": {
            "json_report": json_path,
            "markdown_report": md_path,
            "action_replay_log": action_log_path,
            "playwright_script": script_path,
        },
        "events_count": len(enriched_events),
    }
