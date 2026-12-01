"""Smoke test Playwright/Chromium antes da matriz de coleta."""

from __future__ import annotations

import os
import stat
from pathlib import Path


class PlaywrightRuntimeError(RuntimeError):
    pass


def _ensure_driver_executable() -> Path:
    try:
        import playwright
    except ImportError as exc:
        raise PlaywrightRuntimeError("playwright não instalado no venv") from exc
    node = Path(playwright.__file__).resolve().parent / "driver" / "node"
    if not node.is_file():
        raise PlaywrightRuntimeError(f"driver/node ausente: {node}")
    mode = node.stat().st_mode
    if not (mode & stat.S_IXUSR):
        try:
            node.chmod(mode | stat.S_IXUSR)
        except OSError as exc:
            raise PlaywrightRuntimeError(
                f"driver/node sem permissão de execução: {node} ({exc})"
            ) from exc
    return node


def run_playwright_smoke(*, url: str = "about:blank") -> None:
    """Falha rápido se Chromium não iniciar."""
    _ensure_driver_executable()
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(url, timeout=30_000)
        finally:
            browser.close()


def require_playwright_or_skip(sites: list[str], site_requires_playwright: dict[str, bool]) -> list[str]:
    """Retorna sites que dependem de Playwright; levanta se smoke falhar."""
    needs = [s for s in sites if site_requires_playwright.get(s, False)]
    if not needs:
        return []
    run_playwright_smoke()
    return needs