"""GTM tag configuration and gtag.js snippet generators."""

from __future__ import annotations


def generate_gtag_snippet(
    event_name: str,
    conversion_category: str,
    trigger_type: str,
    trigger_selector: str | None = None,
    conversion_label: str = "REPLACE_WITH_LABEL",
    conversion_id: str = "AW-REPLACE_WITH_ID",
) -> str:
    """Generate a gtag.js event tracking code snippet."""
    send_to = f"{conversion_id}/{conversion_label}"

    if trigger_type == "form_submit" and trigger_selector:
        return f"""\
// Conversion: {event_name} ({conversion_category})
// Trigger: Form submission on '{trigger_selector}'
document.querySelector('{trigger_selector}').addEventListener('submit', function(e) {{
  gtag('event', 'conversion', {{
    'send_to': '{send_to}',
    'event_callback': function() {{
      // Optional: handle post-conversion logic
    }}
  }});
}});"""

    elif trigger_type == "button_click" and trigger_selector:
        return f"""\
// Conversion: {event_name} ({conversion_category})
// Trigger: Click on '{trigger_selector}'
document.querySelector('{trigger_selector}').addEventListener('click', function(e) {{
  gtag('event', 'conversion', {{
    'send_to': '{send_to}'
  }});
}});"""

    elif trigger_type == "page_view":
        return f"""\
// Conversion: {event_name} ({conversion_category})
// Trigger: Page view (fires on page load)
gtag('event', 'conversion', {{
  'send_to': '{send_to}'
}});"""

    elif trigger_type == "outbound_click" and trigger_selector:
        return f"""\
// Conversion: {event_name} ({conversion_category})
// Trigger: Outbound click on '{trigger_selector}'
document.querySelector('{trigger_selector}').addEventListener('click', function(e) {{
  gtag('event', 'conversion', {{
    'send_to': '{send_to}',
    'transport_type': 'beacon'
  }});
}});"""

    else:
        return f"""\
// Conversion: {event_name} ({conversion_category})
// Trigger: {trigger_type}
gtag('event', 'conversion', {{
  'send_to': '{send_to}'
}});"""


def _map_trigger_type_to_gtm(trigger_type: str) -> dict:
    """Map our trigger types to GTM trigger configurations."""
    if trigger_type == "form_submit":
        return {
            "type": "formSubmission",
            "name_suffix": "Form Submission",
        }
    elif trigger_type == "button_click":
        return {
            "type": "click",
            "name_suffix": "Click",
        }
    elif trigger_type == "page_view":
        return {
            "type": "pageview",
            "name_suffix": "Page View",
        }
    elif trigger_type == "outbound_click":
        return {
            "type": "click",
            "name_suffix": "Outbound Click",
        }
    return {
        "type": "customEvent",
        "name_suffix": "Custom Event",
    }


def generate_gtm_config(
    event_name: str,
    conversion_category: str,
    trigger_type: str,
    trigger_selector: str | None = None,
    trigger_url: str | None = None,
) -> dict:
    """Generate a GTM tag + trigger configuration dict."""
    trigger_info = _map_trigger_type_to_gtm(trigger_type)

    # Build trigger filter
    trigger_filter = {}
    if trigger_selector:
        trigger_filter["css_selector"] = trigger_selector
    if trigger_url:
        trigger_filter["page_url_contains"] = trigger_url

    # Build GTM setup instructions
    instructions = _build_gtm_instructions(
        event_name, conversion_category, trigger_type,
        trigger_selector, trigger_url, trigger_info,
    )

    return {
        "tag": {
            "name": f"Google Ads Conversion - {event_name}",
            "type": "awct",
            "parameters": {
                "conversionId": "REPLACE_WITH_CONVERSION_ID",
                "conversionLabel": "REPLACE_WITH_CONVERSION_LABEL",
                "conversionValue": "",
                "currencyCode": "USD",
            },
        },
        "trigger": {
            "name": f"Trigger - {event_name} ({trigger_info['name_suffix']})",
            "type": trigger_info["type"],
            "filter": trigger_filter,
        },
        "instructions": instructions,
    }


def _build_gtm_instructions(
    event_name: str,
    conversion_category: str,
    trigger_type: str,
    trigger_selector: str | None,
    trigger_url: str | None,
    trigger_info: dict,
) -> str:
    """Build human-readable GTM setup instructions."""
    steps = [
        f"=== GTM Setup for: {event_name} ({conversion_category}) ===",
        "",
        "TAG SETUP:",
        "1. In GTM, click 'New Tag'",
        f"2. Name it: 'Google Ads Conversion - {event_name}'",
        "3. Tag Type: 'Google Ads Conversion Tracking'",
        "4. Enter your Conversion ID and Conversion Label from Google Ads",
        "",
        "TRIGGER SETUP:",
        "5. Click 'Triggering' > 'New Trigger'",
        f"6. Name it: 'Trigger - {event_name}'",
    ]

    if trigger_type == "form_submit":
        steps.extend([
            "7. Trigger Type: 'Form Submission'",
            "8. Enable 'Wait for Tags' and 'Check Validation'",
        ])
        if trigger_selector:
            steps.append(f"9. Fire on: 'Some Forms' > CSS Selector matches '{trigger_selector}'")
        if trigger_url:
            steps.append(f"   AND Page URL contains '{trigger_url}'")
    elif trigger_type == "button_click":
        steps.extend([
            "7. Trigger Type: 'Click - All Elements'",
        ])
        if trigger_selector:
            steps.append(f"8. Fire on: 'Some Clicks' > Click Element matches CSS selector '{trigger_selector}'")
        if trigger_url:
            steps.append(f"   AND Page URL contains '{trigger_url}'")
    elif trigger_type == "page_view":
        steps.extend([
            "7. Trigger Type: 'Page View'",
        ])
        if trigger_url:
            steps.append(f"8. Fire on: 'Some Page Views' > Page URL contains '{trigger_url}'")
        else:
            steps.append("8. Fire on: 'All Page Views' (or filter by specific URL)")
    elif trigger_type == "outbound_click":
        steps.extend([
            "7. Trigger Type: 'Click - Just Links'",
            "8. Enable 'Wait for Tags'",
        ])
        if trigger_selector:
            steps.append(f"9. Fire on: 'Some Link Clicks' > Click Element matches CSS selector '{trigger_selector}'")

    steps.extend([
        "",
        "FINAL STEPS:",
        f"{'10' if len(steps) > 10 else '9'}. Save the trigger and tag",
        f"{'11' if len(steps) > 10 else '10'}. Preview and test using GTM Preview mode",
        f"{'12' if len(steps) > 10 else '11'}. Publish the container",
    ])

    return "\n".join(steps)
