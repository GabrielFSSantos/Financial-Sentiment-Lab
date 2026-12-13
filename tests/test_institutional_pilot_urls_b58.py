"""Classificação de URLs do piloto institucional Arsesp B58 — sem rede."""

from __future__ import annotations

import json
from pathlib import Path

from modules.scrapers.recollection.institutional_pilot_urls import (
    classify_institutional_pilot_url,
    institutional_url_surface_kind,
)

_PILOT = (
    Path(__file__).resolve().parents[1]
    / "docs/research_trail/institutional_pilot_arsesp_b58final_20261212_184400.json"
)
_SINCE = "2023-01-01"
_UNTIL = "2023-03-31"


def test_listing_page_not_document():
    url = "https://www.arsesp.sp.gov.br/SitePages/informacoes-economico-financeiras/deliberacoes-eco-san.aspx"
    assert institutional_url_surface_kind(url) == "listing_page"
    row = classify_institutional_pilot_url(url=url, since=_SINCE, until=_UNTIL)
    assert row["disposition"] == "listing_page_not_document"
    assert row["strict_in_window"] is False


def test_undated_pdf_not_strict_in_window():
    url = "https://www.arsesp.sp.gov.br/LegislacaoArquivos/dl12702022.pdf"
    row = classify_institutional_pilot_url(url=url, since=_SINCE, until=_UNTIL)
    assert row["surface_kind"] == "document_artifact"
    assert row["strict_in_window"] is False
    assert row["disposition"] in {"dated_out_of_window", "reference_period_only_not_in_window", "undated_not_in_window"}


def test_legacy_pilot_had_sixteen_urls_none_strict_in_q1_2023():
    payload = json.loads(_PILOT.read_text(encoding="utf-8"))
    urls = payload.get("urls_in_window") or []
    assert len(urls) == 16
    strict = [
        classify_institutional_pilot_url(
            url=str(u.get("url")),
            since=_SINCE,
            until=_UNTIL,
            published=str(u.get("published") or ""),
        )
        for u in urls
    ]
    assert sum(1 for r in strict if r["strict_in_window"]) == 0
    assert sum(1 for r in strict if r["disposition"] == "listing_page_not_document") >= 1


def test_sidecar_link_prefers_raw_capture_when_same_run_entry_lacks_bytes():
    from modules.scrapers.benchmark.cvm_sidecar_evidence import link_csv_row_to_sidecar

    body_sha = "a" * 64
    index = {
        "rec_1": [
            {
                "text_sha256": body_sha,
                "_sidecar_run_id": "run_old",
                "extraction": {"extraction_status": "complete"},
            },
            {
                "text_sha256": body_sha,
                "raw_sha256": "b" * 64,
                "_sidecar_run_id": "run_pilot",
                "extraction": {"extraction_status": "complete", "content_type": "application/json"},
            },
        ]
    }
    meta, method = link_csv_row_to_sidecar(
        record_id="rec_1",
        run_id="run_old",
        sidecar_index=index,
        body_text_sha256=body_sha,
    )
    assert meta is not None
    assert meta.get("raw_sha256") == "b" * 64
    assert meta.get("_sidecar_run_id") == "run_pilot"
    assert method == "record_id_sidecar_other_run"


def test_persist_raw_bytes_json_snapshot_extension(tmp_path: Path) -> None:
    from modules.scrapers.core.cvm_ipe_catalog import persist_raw_bytes

    payload = b'{"ok": true}'
    stored = persist_raw_bytes(tmp_path, stable_id="cms_test", payload=payload, file_extension=".json")
    assert stored.path.suffix == ".json"
    assert stored.path.name.endswith(".json")
    assert "snapshots.json" in stored.path.as_posix()