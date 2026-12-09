"""Fetch HTML via Playwright (WAF bloqueia requests em alguns portais)."""

from __future__ import annotations


def fetch_page_html(
    url: str,
    *,
    timeout: float,
    wait_ms: int = 2000,
    wait_selector: str | None = None,
) -> str:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright não instalado. Instale com: "
            "pip install -r requirements-scrapers.txt && playwright install chromium"
        ) from exc

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_default_timeout(int(timeout * 1000))
            page.goto(url, wait_until="domcontentloaded", timeout=int(timeout * 1000))
            if wait_selector:
                page.wait_for_selector(wait_selector, timeout=int(timeout * 1000))
            elif wait_ms > 0:
                page.wait_for_timeout(wait_ms)
            return page.content()
        finally:
            browser.close()