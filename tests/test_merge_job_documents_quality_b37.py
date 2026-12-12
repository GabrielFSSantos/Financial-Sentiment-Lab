"""Sucessão documental orientada por qualidade — B.37."""

from __future__ import annotations

from pathlib import Path

from modules.scrapers.schema.csv import write_csv
from modules.scrapers.recollection.inventory import _merge_job_documents


def test_partial_successor_does_not_replace_proven_predecessor(tmp_path: Path, monkeypatch) -> None:
    import modules.scrapers.recollection.inventory as inv

    campaign = "sabesp_expansao_2026"
    source = "money_times"
    run_old = "wave_test_old"
    run_new = "wave_test_new_succ_b37_20261210"

    def make_rows(title: str, body: str) -> list[dict[str, str]]:
        return [
            {
                "id": "mt_shared_1",
                "data": "2023-04-10",
                "empresa": "Sabesp",
                "setor": "",
                "ticker": "",
                "titulo": title,
                "noticia": body,
                "fonte": source,
                "url": "https://example.test/sabesp-piece",
            }
        ]

    def fake_resolve(*, campaign_id: str, run_id: str, source: str) -> Path:
        root = tmp_path / "data/campaigns" / campaign_id / "scrapers/runs" / run_id / "raw"
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{source}.csv"
        if run_id == run_old:
            write_csv(
                path,
                make_rows(
                    "Sabesp anuncia obras",
                    "A Sabesp anunciou investimentos relevantes em manutenção da rede.",
                ),
            )
        else:
            write_csv(path, make_rows("Sabesp", "Sabesp."))
        return path

    monkeypatch.setattr(inv, "resolve_run_csv", fake_resolve)
    monkeypatch.setattr(inv, "_CAMPAIGN", campaign)
    monkeypatch.setattr(
        inv,
        "_row_integrity_proven",
        lambda **kwargs: (
            ("journalistic_window_evidence_ok" if kwargs["run_id"] == run_old else "title_only_unproven"),
            "proof",
        ),
    )

    merged = _merge_job_documents(
        run_ids=[run_old, run_new],
        source=source,
        since="2023-04-01",
        until="2023-06-30",
        ri_index={},
        cvm_index={},
        regulator_index={},
        cms_portal_index={},
    )
    assert merged["distinct_dedupe_keys"] == 1
    doc = next(iter(merged["reconciled_documents"]))
    assert doc["run_id"] == run_old
    assert doc["terminal_disposition"] == "eligible_proven"


def test_proven_successor_replaces_basic_predecessor(tmp_path: Path, monkeypatch) -> None:
    import modules.scrapers.recollection.inventory as inv

    campaign = "sabesp_expansao_2026"
    source = "exame"
    run_old = "wave_test_old"
    run_new = "wave_test_new_succ_b37_20261210"

    row = {
        "id": "ex_shared",
        "data": "2023-05-01",
        "empresa": "Sabesp",
        "setor": "",
        "ticker": "",
        "titulo": "Sabesp",
        "noticia": "A Sabesp realizou obras de saneamento na região metropolitana.",
        "fonte": source,
        "url": "https://example.test/exame-sabesp",
    }

    def fake_resolve(*, campaign_id: str, run_id: str, source: str) -> Path:
        root = tmp_path / "data/campaigns" / campaign_id / "scrapers/runs" / run_id / "raw"
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{source}.csv"
        write_csv(path, [row])
        return path

    def fake_proven(**kwargs):
        if kwargs["run_id"] == run_new:
            return "journalistic_window_evidence_ok", "ok"
        return "structurally_ok", ""

    monkeypatch.setattr(inv, "resolve_run_csv", fake_resolve)
    monkeypatch.setattr(inv, "_CAMPAIGN", campaign)
    monkeypatch.setattr(inv, "_row_integrity_proven", fake_proven)

    merged = _merge_job_documents(
        run_ids=[run_old, run_new],
        source=source,
        since="2023-04-01",
        until="2023-06-30",
        ri_index={},
        cvm_index={},
        regulator_index={},
        cms_portal_index={},
    )
    doc = next(iter(merged["reconciled_documents"]))
    assert doc["run_id"] == run_new
    assert doc["integrity_proven"] == "journalistic_window_evidence_ok"