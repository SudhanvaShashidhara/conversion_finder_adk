"""Playwright-based website crawler tool for the Conversion Finder agent."""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from collections import deque
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urljoin, urlparse, urlunparse

import nest_asyncio

nest_asyncio.apply()

# CTA keyword patterns for identifying marketing-relevant elements
CTA_PATTERNS = re.compile(
    r"\b(sign\s*up|register|subscribe|get\s*started|start|try|free\s*trial|demo|book|schedule|"
    r"contact|buy|purchase|add\s*to\s*cart|checkout|download|join|donate|apply|request|quote|"
    r"learn\s*more|see\s*pricing|view\s*plans|get\s*quote|talk\s*to|speak\s*with|"
    r"call\s*us|email\s*us|get\s*in\s*touch|submit|send|enroll|order|shop\s*now|"
    r"claim|reserve|upgrade|activate|begin|explore|discover|watch|play)\b",
    re.IGNORECASE,
)

SOCIAL_DOMAINS = {
    "facebook.com": "Facebook",
    "fb.com": "Facebook",
    "twitter.com": "Twitter",
    "x.com": "Twitter",
    "linkedin.com": "LinkedIn",
    "instagram.com": "Instagram",
    "youtube.com": "YouTube",
    "tiktok.com": "TikTok",
    "pinterest.com": "Pinterest",
    "github.com": "GitHub",
    "reddit.com": "Reddit",
}

ASSET_EXTENSIONS = frozenset([
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".ico", ".webp",
    ".css", ".js", ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".mp4", ".mp3", ".avi", ".mov", ".webm", ".ogg",
    ".zip", ".tar", ".gz", ".rar",
    ".xml", ".rss", ".atom", ".json",
])

COOKIE_CONSENT_SELECTORS = [
    "button:has-text('Accept')",
    "button:has-text('Accept All')",
    "button:has-text('Accept Cookies')",
    "button:has-text('I Agree')",
    "button:has-text('Got it')",
    "button:has-text('OK')",
    "[id*='cookie'] button",
    "[class*='cookie'] button",
    "[id*='consent'] button",
    "[class*='consent'] button",
    "[id*='gdpr'] button",
]


def _get_output_dir() -> str:
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    output_dir = os.path.join(base, "output")
    os.makedirs(output_dir, exist_ok=True)
    return output_dir


def _sanitize_domain(url: str) -> str:
    host = urlparse(url).netloc or url
    return re.sub(r"[^a-zA-Z0-9\-]", "_", host)


def _normalize_url(url: str, base_url: str = "") -> str:
    """Normalize a URL: resolve relative, strip fragment/tracking params, lowercase host."""
    if not url:
        return ""
    if base_url:
        url = urljoin(base_url, url)
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return ""
    normalized = urlunparse((
        parsed.scheme.lower(),
        parsed.netloc.lower(),
        parsed.path.rstrip("/") or "/",
        parsed.params,
        "",
        "",
    ))
    if parsed.query:
        import urllib.parse
        params = urllib.parse.parse_qs(parsed.query)
        filtered = {
            k: v for k, v in params.items()
            if not k.startswith("utm_") and k not in ("fbclid", "gclid", "ref", "source")
        }
        if filtered:
            normalized += "?" + urllib.parse.urlencode(filtered, doseq=True)
    return normalized


def _is_asset_url(url: str) -> bool:
    path = urlparse(url).path.lower()
    return any(path.endswith(ext) for ext in ASSET_EXTENSIONS)


def _is_same_domain(url: str, base_domain: str) -> bool:
    parsed = urlparse(url)
    host = parsed.netloc.lower().split(":")[0]
    return host == base_domain or host == f"www.{base_domain}" or f"www.{host}" == base_domain


def _extract_domain(url: str) -> str:
    host = urlparse(url).netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return host


async def _dismiss_cookie_consent(page):
    """Try to dismiss cookie consent banners."""
    for selector in COOKIE_CONSENT_SELECTORS:
        try:
            btn = page.locator(selector).first
            if await btn.is_visible(timeout=500):
                await btn.click(timeout=2000)
                await page.wait_for_timeout(500)
                return True
        except Exception:
            continue
    return False


async def _extract_page_data(page, url: str, status_code: int | None) -> dict:
    """Extract structured data from a loaded page."""
    title = await page.title() or ""

    meta_desc = None
    try:
        meta_el = await page.query_selector("meta[name='description']")
        if meta_el:
            meta_desc = await meta_el.get_attribute("content")
    except Exception:
        pass

    # Extract forms
    forms = []
    try:
        form_elements = await page.query_selector_all("form")
        for i, form_el in enumerate(form_elements):
            form_data = await page.evaluate("""(form) => {
                const fields = [];
                const inputs = form.querySelectorAll('input, select, textarea');
                inputs.forEach(inp => {
                    if (inp.type === 'hidden' && inp.name === '') return;
                    const label_el = inp.id ? document.querySelector(`label[for='${inp.id}']`) : null;
                    fields.push({
                        name: inp.name || null,
                        field_type: inp.tagName.toLowerCase() === 'select' ? 'select' :
                                    inp.tagName.toLowerCase() === 'textarea' ? 'textarea' :
                                    (inp.type || 'text'),
                        label: label_el ? label_el.textContent.trim() : null,
                        placeholder: inp.placeholder || null,
                        required: inp.required || inp.hasAttribute('required')
                    });
                });
                const submit_btn = form.querySelector('button[type="submit"], input[type="submit"], button:not([type])');
                return {
                    action: form.action || null,
                    method: (form.method || 'GET').toUpperCase(),
                    fields: fields,
                    submit_button_text: submit_btn ? (submit_btn.textContent || submit_btn.value || 'Submit').trim() : null,
                    form_id: form.id || null,
                    form_name: form.getAttribute('name') || null,
                };
            }""", form_el)
            form_data["page_url"] = url
            if form_data.get("form_id"):
                form_data["form_selector"] = f"form#{form_data['form_id']}"
            elif form_data.get("form_name"):
                form_data["form_selector"] = f"form[name='{form_data['form_name']}']"
            else:
                form_data["form_selector"] = f"form:nth-of-type({i + 1})"
            forms.append(form_data)
    except Exception:
        pass

    # Extract CTAs
    ctas = []
    try:
        cta_data = await page.evaluate("""() => {
            const results = [];
            const elements = document.querySelectorAll('a[href], button, [role="button"], input[type="submit"]');
            const seen_texts = new Set();
            elements.forEach(el => {
                const text = (el.textContent || el.value || '').trim().substring(0, 200);
                if (!text || text.length < 2 || text.length > 100) return;
                if (seen_texts.has(text.toLowerCase())) return;
                seen_texts.add(text.toLowerCase());
                const tag = el.tagName.toLowerCase();
                const href = el.href || el.getAttribute('href') || null;
                const id = el.id || '';
                const cls = (el.className && typeof el.className === 'string') ? el.className.split(' ').slice(0, 3).join('.') : '';
                let selector = tag;
                if (id) selector = `${tag}#${id}`;
                else if (cls) selector = `${tag}.${cls}`;
                if (href && tag === 'a' && href.length < 100) selector += `[href='${el.getAttribute('href')}']`;
                const is_button = tag === 'button' || el.getAttribute('role') === 'button' || tag === 'input';
                const is_external = href ? (new URL(href, window.location.origin).hostname !== window.location.hostname) : false;
                results.push({ text, href, selector, element_tag: tag, is_button, is_external });
            });
            return results;
        }""")
        for item in cta_data:
            item["page_url"] = url
            ctas.append(item)
    except Exception:
        pass

    # Filter CTAs to marketing-relevant ones
    filtered_ctas = []
    for cta in ctas:
        text = cta.get("text", "")
        href = cta.get("href", "") or ""
        if (
            CTA_PATTERNS.search(text)
            or cta.get("is_button", False)
            or cta.get("is_external", False)
            or href.startswith("mailto:")
            or href.startswith("tel:")
        ):
            filtered_ctas.append(cta)
    ctas = filtered_ctas[:30]

    # Extract contact info
    contact_info = {"emails": [], "phone_numbers": [], "social_links": [], "address_found": False}
    all_links = []
    try:
        page_text = await page.evaluate("() => document.body ? document.body.innerText : ''")
        emails = list(set(re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", page_text)))
        contact_info["emails"] = emails[:5]
        phones = list(set(re.findall(r"[\+]?[(]?[0-9]{1,4}[)]?[-\s\./0-9]{6,15}", page_text)))
        phones = [p.strip() for p in phones if len(re.sub(r"[^\d]", "", p)) >= 7]
        contact_info["phone_numbers"] = phones[:5]
        if re.search(r"\b\d{5}(-\d{4})?\b", page_text) or re.search(r"\bstreet\b|\bave\b|\bblvd\b|\bsuite\b|\bfloor\b", page_text, re.IGNORECASE):
            contact_info["address_found"] = True
    except Exception:
        pass

    # Social links + all links
    try:
        all_links = await page.evaluate("""() => {
            return Array.from(document.querySelectorAll('a[href]')).map(a => ({
                href: a.href, text: a.textContent.trim().substring(0, 100)
            }));
        }""")
        for link in all_links:
            href = link.get("href", "")
            for domain, platform in SOCIAL_DOMAINS.items():
                if domain in href:
                    contact_info["social_links"].append({"platform": platform, "url": href})
                    break
        seen_platforms = set()
        unique_social = []
        for sl in contact_info["social_links"]:
            if sl["platform"] not in seen_platforms:
                seen_platforms.add(sl["platform"])
                unique_social.append(sl)
        contact_info["social_links"] = unique_social
    except Exception:
        pass

    # Pricing/cart/checkout signals
    page_text_lower = (await page.evaluate("() => document.body ? document.body.innerText.toLowerCase() : ''"))
    current_path = urlparse(url).path.lower()
    has_pricing = bool(
        re.search(r"\bpric(e|ing)\b", page_text_lower)
        or "pricing" in current_path
        or re.search(r"\$\d+|\€\d+|/mo\b|/month\b|/year\b|/yr\b", page_text_lower)
    )
    has_cart = bool(re.search(r"\bcart\b|\bbag\b|\bbasket\b", page_text_lower) or "cart" in current_path)
    has_checkout = bool(re.search(r"\bcheckout\b|\bpayment\b|\bpay now\b", page_text_lower) or "checkout" in current_path)

    # Internal and external links
    internal_links = []
    outbound_links = []
    base_domain = _extract_domain(url)
    try:
        for link in all_links:
            href = link.get("href", "")
            if not href or href.startswith("#") or href.startswith("javascript:"):
                continue
            resolved = _normalize_url(href, url)
            if not resolved:
                continue
            if _is_same_domain(resolved, base_domain):
                internal_links.append(resolved)
            else:
                outbound_links.append(href)
        internal_links = list(set(internal_links))[:100]
        outbound_links = list(set(outbound_links))[:30]
    except Exception:
        pass

    return {
        "url": url,
        "title": title,
        "status_code": status_code,
        "meta_description": meta_desc,
        "forms": forms,
        "ctas": ctas,
        "contact_info": contact_info,
        "has_pricing": has_pricing,
        "has_cart": has_cart,
        "has_checkout": has_checkout,
        "outbound_links": outbound_links,
        "internal_links": internal_links,
    }


async def _async_crawl(url: str, max_pages: int) -> dict:
    """Core async crawling logic using Playwright."""
    from playwright.async_api import async_playwright

    start_time = time.time()
    base_domain = _extract_domain(url)
    start_url = _normalize_url(url)
    if not start_url:
        start_url = url

    visited: set[str] = set()
    queue: deque[str] = deque([start_url])
    pages: list[dict] = []
    interaction_log: list[dict] = []
    replay_lines: list[str] = []
    errors: list[str] = []

    def log_interaction(action: str, page_url: str, **kwargs):
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "action": action,
            "url": page_url,
            **kwargs,
        }
        interaction_log.append(entry)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1920, "height": 1080},
            ignore_https_errors=True,
        )
        context.set_default_navigation_timeout(30000)
        context.set_default_timeout(10000)
        page = await context.new_page()

        await page.route(
            re.compile(r"\.(png|jpg|jpeg|gif|svg|webp|ico|woff|woff2|ttf|eot|otf|mp4|mp3|avi|mov|webm)$", re.IGNORECASE),
            lambda route: route.abort(),
        )

        cookie_dismissed = False

        while queue and len(visited) < max_pages:
            current_url = queue.popleft()
            if current_url in visited:
                continue
            if not _is_same_domain(current_url, base_domain):
                continue
            if _is_asset_url(current_url):
                continue

            visited.add(current_url)
            log_interaction("page_load", current_url)
            replay_lines.append(f"    page.goto('{current_url}', wait_until='networkidle')")
            replay_lines.append(f"    page.wait_for_timeout(1000)")

            try:
                response = await page.goto(current_url, wait_until="networkidle", timeout=30000)
                status_code = response.status if response else None

                if status_code == 429:
                    log_interaction("rate_limited", current_url, details={"status": 429})
                    await asyncio.sleep(5)
                    response = await page.goto(current_url, wait_until="networkidle", timeout=30000)
                    status_code = response.status if response else None

                final_url = _normalize_url(page.url)
                if final_url and final_url != current_url:
                    log_interaction("redirect", current_url, details={"redirected_to": final_url})
                    visited.add(final_url)

                await page.wait_for_load_state("domcontentloaded")

                if not cookie_dismissed:
                    cookie_dismissed = await _dismiss_cookie_consent(page)
                    if cookie_dismissed:
                        log_interaction("cookie_consent_dismissed", current_url)

                try:
                    link_count = await page.evaluate("document.querySelectorAll('a').length")
                    if link_count == 0:
                        await page.wait_for_timeout(3000)
                except Exception:
                    pass

                page_data = await _extract_page_data(page, final_url or current_url, status_code)
                pages.append(page_data)

                for form in page_data.get("forms", []):
                    log_interaction(
                        "form_found", current_url,
                        selector=form.get("form_selector"),
                        element_type="form",
                        element_text=form.get("submit_button_text"),
                        details={"fields_count": len(form.get("fields", [])), "method": form.get("method")},
                    )

                for cta in page_data.get("ctas", []):
                    if CTA_PATTERNS.search(cta.get("text", "")):
                        log_interaction(
                            "cta_found", current_url,
                            selector=cta.get("selector"),
                            element_type=cta.get("element_tag"),
                            element_text=cta.get("text"),
                        )

                for link in page_data.get("internal_links", []):
                    if link not in visited:
                        queue.append(link)

                await asyncio.sleep(1.0)

            except Exception as e:
                error_msg = f"Error crawling {current_url}: {type(e).__name__}: {str(e)[:200]}"
                errors.append(error_msg)
                log_interaction("error", current_url, details={"error": str(e)[:200]})

        await browser.close()

    replay_script = _build_replay_script(start_url, replay_lines)
    duration = round(time.time() - start_time, 2)

    # Save FULL crawl data to file (for report generator to read later)
    output_dir = _get_output_dir()
    domain = _sanitize_domain(url)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    data_file = os.path.join(output_dir, f"crawl_data_{domain}_{timestamp}.json")

    full_data = {
        "base_url": url,
        "pages_crawled": len(pages),
        "pages": pages,
        "interaction_log": interaction_log,
        "replay_script": replay_script,
        "errors": errors,
        "crawl_duration_seconds": duration,
    }
    with open(data_file, "w", encoding="utf-8") as f:
        json.dump(full_data, f, indent=2, ensure_ascii=False)

    # Build COMPACT summary for the LLM (keeps token usage low)
    # Deduplicate forms across pages by submit_button_text + field types
    all_forms = []
    seen_form_keys = set()
    for pg in pages:
        for form in pg.get("forms", []):
            field_types = tuple(sorted(f.get("field_type", "") for f in form.get("fields", [])))
            key = (form.get("submit_button_text", ""), field_types)
            if key not in seen_form_keys:
                seen_form_keys.add(key)
                all_forms.append({
                    "submit_button": form.get("submit_button_text"),
                    "selector": form.get("form_selector"),
                    "fields": [{"type": f.get("field_type"), "name": f.get("name"), "label": f.get("label")} for f in form.get("fields", [])[:8]],
                    "page_url": form.get("page_url"),
                    "method": form.get("method"),
                })

    # Deduplicate CTAs across pages
    all_ctas = []
    seen_cta_texts = set()
    for pg in pages:
        for cta in pg.get("ctas", []):
            text_key = cta.get("text", "").lower().strip()
            if text_key and text_key not in seen_cta_texts and CTA_PATTERNS.search(cta.get("text", "")):
                seen_cta_texts.add(text_key)
                all_ctas.append({
                    "text": cta.get("text"),
                    "href": cta.get("href"),
                    "selector": cta.get("selector"),
                    "page_url": cta.get("page_url"),
                    "is_external": cta.get("is_external", False),
                })

    # Aggregate contact info
    all_emails = set()
    all_phones = set()
    all_social = {}
    has_address = False
    for pg in pages:
        ci = pg.get("contact_info", {})
        all_emails.update(ci.get("emails", []))
        all_phones.update(ci.get("phone_numbers", []))
        if ci.get("address_found"):
            has_address = True
        for sl in ci.get("social_links", []):
            if sl["platform"] not in all_social:
                all_social[sl["platform"]] = sl["url"]

    # Aggregate signals
    any_pricing = any(pg.get("has_pricing") for pg in pages)
    any_cart = any(pg.get("has_cart") for pg in pages)
    any_checkout = any(pg.get("has_checkout") for pg in pages)

    # Collect unique outbound domains
    outbound_domains = set()
    for pg in pages:
        for link in pg.get("outbound_links", []):
            try:
                outbound_domains.add(urlparse(link).netloc)
            except Exception:
                pass

    compact_summary = {
        "base_url": url,
        "pages_crawled": len(pages),
        "crawl_duration_seconds": duration,
        "crawl_data_file": data_file,
        "errors": errors[:5],
        "page_list": [{"url": pg["url"], "title": pg["title"]} for pg in pages],
        "unique_forms": all_forms[:15],
        "unique_ctas": all_ctas[:20],
        "contact_info": {
            "emails": list(all_emails)[:5],
            "phone_numbers": list(all_phones)[:5],
            "social_links": [{"platform": p, "url": u} for p, u in all_social.items()],
            "address_found": has_address,
        },
        "signals": {
            "has_pricing": any_pricing,
            "has_cart": any_cart,
            "has_checkout": any_checkout,
        },
        "outbound_domains": list(outbound_domains)[:15],
    }

    return compact_summary


def _build_replay_script(start_url: str, replay_lines: list[str]) -> str:
    """Build a Playwright Python replay script."""
    lines = [
        '"""',
        f"Playwright replay script for {start_url}",
        f"Generated by Conversion Finder on {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        '"""',
        "from playwright.sync_api import sync_playwright",
        "",
        "",
        "def main():",
        "    with sync_playwright() as p:",
        "        browser = p.chromium.launch(headless=False)",
        "        page = browser.new_page()",
        "        page.set_viewport_size({'width': 1920, 'height': 1080})",
        "",
    ]
    lines.extend(replay_lines)
    lines.extend([
        "",
        "        browser.close()",
        "",
        "",
        'if __name__ == "__main__":',
        "    main()",
    ])
    return "\n".join(lines)


def crawl_website(url: str, max_pages: int = 25) -> dict:
    """Crawls a website using a headless browser and returns a compact summary.

    Visits up to max_pages pages via BFS. Extracts forms, CTAs, contact info,
    social links, and pricing/cart/checkout signals. Full crawl data is saved
    to a JSON file; a compact summary is returned for analysis.

    Args:
        url: The starting URL to crawl (include https://).
        max_pages: Maximum number of pages to crawl (default 25, max 25).

    Returns:
        A compact summary dictionary containing:
        - base_url, pages_crawled, crawl_duration_seconds
        - crawl_data_file: Path to full crawl data JSON file
        - page_list: URL and title of each page crawled
        - unique_forms: Deduplicated forms with fields and selectors
        - unique_ctas: Deduplicated CTA buttons/links with selectors
        - contact_info: Aggregated emails, phones, social links
        - signals: Whether pricing, cart, or checkout were detected
        - outbound_domains: External domains linked to
        - errors: Any crawl errors
    """
    max_pages = min(max_pages, 25)
    if not url.startswith("http"):
        url = "https://" + url
    return asyncio.run(_async_crawl(url, max_pages))
