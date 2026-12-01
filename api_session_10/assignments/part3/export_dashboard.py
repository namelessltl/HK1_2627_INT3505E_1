"""Export the four-panel Grafana assignment dashboard to an actual browser PNG."""

import argparse
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grafana-url", default="http://127.0.0.1:3000")
    parser.add_argument("--channel", default="chrome", choices=["chrome", "msedge", "chromium"])
    parser.add_argument(
        "--output", type=Path, default=Path(__file__).with_name("dashboard.png")
    )
    args = parser.parse_args()
    base_url = args.grafana_url.rstrip("/")
    with urlopen(base_url + "/api/dashboards/uid/assignment-red", timeout=10) as response:
        dashboard = json.load(response)["dashboard"]
    panels = dashboard["panels"]
    if len(panels) != 4:
        parser.error("The assignment-red dashboard must contain exactly four panels.")

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        parser.error("Install requirements-export.txt before exporting the dashboard.")

    query = urlencode({"orgId": 1, "from": "now-15m", "to": "now", "kiosk": ""})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel, headless=True)
        try:
            page = browser.new_page(
                viewport={"width": 1600, "height": 1100},
                device_scale_factor=1,
                color_scheme="dark",
            )
            page.goto(
                base_url + "/d/assignment-red?" + query,
                wait_until="domcontentloaded",
                timeout=60000,
            )
            for panel in panels:
                page.get_by_text(panel["title"], exact=True).first.wait_for(
                    state="visible", timeout=60000
                )
            page.wait_for_function(
                """() => document.querySelectorAll('canvas').length >= 4
                    && !document.body.innerText.includes('No data')
                    && !document.body.innerText.includes('Query error')""",
                timeout=60000,
            )
            page.evaluate("document.fonts.ready")
            page.screenshot(path=str(args.output), full_page=True, animations="disabled")
        finally:
            browser.close()

    if args.output.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
        raise RuntimeError("Browser export did not produce a PNG image.")
    print(f"Saved four-panel Grafana dashboard: {args.output.resolve()}")


if __name__ == "__main__":
    main()
