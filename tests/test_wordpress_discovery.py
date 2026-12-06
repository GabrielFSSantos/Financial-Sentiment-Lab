from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

from modules.scrapers.core.search import discover_links_with_report
from modules.scrapers.schema.discovery import DiscoveryReport


def _mock_response(*, status: int, text: str, headers: dict | None = None):
    resp = MagicMock()
    resp.status_code = status
    resp.text = text
    resp.headers = headers or {}
    resp.encoding = "utf-8"
    resp.raise_for_status = MagicMock()
    return resp


def test_wordpress_last_page_from_headers():
    scraping = {
        "api_url": "https://example.com/wp-json/wp/v2/posts",
        "api_max_pages": 5,
        "api_per_page": 2,
    }
    pages = [
        _mock_response(
            status=200,
            text=json.dumps([{"id": 1, "link": "https://ex.com/a", "title": {"rendered": "A"}, "date": "2024-01-01"}]),
            headers={"X-WP-Total": "2", "X-WP-TotalPages": "1"},
        ),
    ]

    def fake_fetch(url, timeout, headers=None):
        return pages.pop(0)

    with patch("modules.scrapers.core.search.fetch_get", side_effect=fake_fetch):
        hits, report = discover_links_with_report(
            strategy="wordpress_api",
            queries=["sabesp"],
            scraping=scraping,
            timeout=5.0,
            since="2024-01-01",
            until="2024-01-31",
        )
    assert len(hits) == 1
    assert report.routes_exhausted is True
    assert report.query_pages[0]["stop"] == "last_page_confirmed"


def test_wordpress_first_page_error_marks_discovery_failed():
    scraping = {"api_url": "https://example.com/wp-json/wp/v2/posts", "api_max_pages": 3}

    def boom(url, timeout, headers=None):
        raise OSError("network down")

    with patch("modules.scrapers.core.search.fetch_get", side_effect=boom):
        hits, report = discover_links_with_report(
            strategy="wordpress_api",
            queries=["sabesp"],
            scraping=scraping,
            timeout=5.0,
        )
    assert hits == []
    assert report.discovery_failed is True
    assert report.routes_exhausted is False


def test_wordpress_max_pages_cap_not_exhausted():
    scraping = {
        "api_url": "https://example.com/wp-json/wp/v2/posts",
        "api_max_pages": 1,
        "api_per_page": 2,
    }
    body = json.dumps(
        [
            {"id": 1, "link": "https://ex.com/1", "title": {"rendered": "1"}, "date": "2024-01-01"},
            {"id": 2, "link": "https://ex.com/2", "title": {"rendered": "2"}, "date": "2024-01-02"},
        ]
    )
    with patch(
        "modules.scrapers.core.search.fetch_get",
        return_value=_mock_response(status=200, text=body, headers={"X-WP-Total": "10", "X-WP-TotalPages": "5"}),
    ):
        _hits, report = discover_links_with_report(
            strategy="wordpress_api",
            queries=["x"],
            scraping=scraping,
            timeout=5.0,
        )
    assert "api_max_pages=1" in report.limits_hit
    assert report.routes_exhausted is False