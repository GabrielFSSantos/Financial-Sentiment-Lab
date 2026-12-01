import pytest

from modules.scrapers.runtime.playwright_preflight import run_playwright_smoke


@pytest.mark.network
def test_playwright_smoke_about_blank() -> None:
    run_playwright_smoke()