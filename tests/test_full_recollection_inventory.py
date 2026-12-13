"""Inventário exclusivo da recoleta full_recollection_b11."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from modules.scrapers.campaign.target_pertinence import classify_campaign_row
from modules.scrapers.recollection.inventory import (
    _merge_job_documents,
    _row_in_window,
    _row_integrity_proven,
    build_full_recollection_inventory,
    build_summary,
    campaign_source_keys,
    job_has_stable_attempt_artifacts,
    job_in_inventory_view,
    terminal_disposition,
)
from modules.scrapers.schema.csv import CORPUS_COLUMNS, write_csv


def test_stable_queued_job_candidate_view() -> None:
    job = {
        "execution_state": "queued",
        "coverage_state": "discovery_incomplete",
        "operational_disposition": "needs_retry",
        "attempts": 1,
        "run_id": "wave_cand_full_recollection_b11_g1_economia_2022q2_20261207",
        "source": "g1_economia",
    }
    stable = job_has_stable_attempt_artifacts(job)
    assert stable
    assert job_in_inventory_view(job, "candidate", stable_queued=stable)
    assert job_in_inventory_view(job, "audited", stable_queued=stable)


def test_job_inventory_views() -> None:
    complete = {
        "execution_state": "exited",
        "coverage_state": "complete_for_defined_routes",
        "operational_disposition": "terminal_for_current_scope",
    }
    partial = {
        "execution_state": "exited",
        "coverage_state": "recovery_incomplete",
        "operational_disposition": "needs_recovery",
    }
    assert job_in_inventory_view(complete, "operational")
    assert job_in_inventory_view(complete, "candidate")
    assert job_in_inventory_view(partial, "candidate")
    assert not job_in_inventory_view(partial, "operational")


def test_campaign_has_fourteen_sources() -> None:
    assert len(campaign_source_keys()) == 14


def test_build_inventory_has_all_source_slots() -> None:
    payload = build_full_recollection_inventory(backlog_path=None, exclude_running=False)
    assert payload["schema_version"] == "full_recollection_inventory_v2"
    assert len(payload["sources_expected"]) == 14
    assert len(payload["by_source"]) == 14
    assert "global_metrics" in payload
    assert "inventory_views" in payload
    assert "audited" in payload["inventory_views"]
    assert "candidate" in payload["inventory_views"]
    assert "operational" in payload["inventory_views"]
    summary = build_summary(payload)
    assert summary["schema_version"] == "full_recollection_inventory_summary_v2"
    assert "inventory_sha256" in summary
    assert "global_universes_audited" in summary
    assert "totals_audited_view" in summary
    assert "denominator_note" in summary


def test_terminal_disposition_other_entity_not_quarantine() -> None:
    pert = classify_campaign_row(empresa="Copasa", body="Copasa lucrou no trimestre.")
    td = terminal_disposition(
        integrity_basic="structurally_ok",
        integrity_proven="journalistic_provisional_unverified_window",
        pertinence=pert,
    )
    assert td == "exclude_other_entity"


def test_row_in_window_invalid_date() -> None:
    ok, flag = _row_in_window(
        {"data": "not-a-date", "noticia": "x"},
        "2022-05-01",
        "2022-06-30",
    )
    assert not ok
    assert flag == "invalid_date"


def test_merge_job_documents_dedupes_across_runs(tmp_path: Path, monkeypatch) -> None:
    import modules.scrapers.recollection.inventory as inv

    campaign = "sabesp_expansao_2026"
    source = "money_times"
    run_a = "wave_test_run_a"
    run_b = "wave_test_run_b_succ_b16_20261208"
    rows = [
        {
            "id": "mt_shared_1",
            "data": "2023-04-10",
            "empresa": "Sabesp",
            "setor": "",
            "ticker": "",
            "titulo": "Sabesp anuncia obras",
            "noticia": "A Sabesp anunciou investimentos em manutenção da rede.",
            "fonte": source,
            "url": "https://example.test/a",
        }
    ]

    def fake_resolve(*, campaign_id: str, run_id: str, source: str) -> Path:
        root = tmp_path / "data/campaigns" / campaign_id / "scrapers/runs" / run_id / "raw"
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{source}.csv"
        write_csv(path, rows)
        return path

    monkeypatch.setattr(inv, "resolve_run_csv", fake_resolve)
    monkeypatch.setattr(inv, "_CAMPAIGN", campaign)

    merged = _merge_job_documents(
        run_ids=[run_a, run_b],
        source=source,
        since="2023-04-01",
        until="2023-06-30",
        ri_index={},
        cvm_index={},
        regulator_index={},
        cms_portal_index={},
    )
    assert merged["occurrences_all_runs"] == 2
    assert merged["distinct_dedupe_keys"] == 1
    assert merged["exclude_other_entity"] == 0


def test_merge_skips_out_of_window(tmp_path: Path, monkeypatch) -> None:
    import modules.scrapers.recollection.inventory as inv

    campaign = "sabesp_expansao_2026"
    source = "exame"
    run_id = "wave_test_exame"
    rows = [
        {
            "id": "ex_1",
            "data": "2021-01-01",
            "empresa": "Sabesp",
            "setor": "",
            "ticker": "",
            "titulo": "Antiga",
            "noticia": "A Sabesp em 2021.",
            "fonte": source,
            "url": "https://example.test/old",
        },
        {
            "id": "ex_2",
            "data": "2023-05-01",
            "empresa": "Sabesp",
            "setor": "",
            "ticker": "",
            "titulo": "Nova",
            "noticia": "A Sabesp investiu em obras de saneamento.",
            "fonte": source,
            "url": "https://example.test/new",
        },
    ]

    def fake_resolve(*, campaign_id: str, run_id: str, source: str) -> Path:
        root = tmp_path / "data/campaigns" / campaign_id / "scrapers/runs" / run_id / "raw"
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{source}.csv"
        write_csv(path, rows)
        return path

    monkeypatch.setattr(inv, "resolve_run_csv", fake_resolve)
    monkeypatch.setattr(inv, "_CAMPAIGN", campaign)

    merged = _merge_job_documents(
        run_ids=[run_id],
        source=source,
        since="2023-04-01",
        until="2023-06-30",
        ri_index={},
        cvm_index={},
        regulator_index={},
        cms_portal_index={},
    )
    assert merged["occurrences_all_runs"] == 1
    assert merged["rows_skipped_out_of_window"] == 1


def test_summary_does_not_sum_distinct_ids_globally() -> None:
    payload = build_full_recollection_inventory(backlog_path=None, exclude_running=False)
    summary = build_summary(payload)
    gm = summary.get("global_universes") or {}
    by = summary.get("by_source") or {}
    summed_ids = sum(int(r.get("distinct_ids") or 0) for r in by.values() if not r.get("jobs_not_applicable"))
    if summed_ids and gm.get("distinct_record_ids"):
        assert gm["distinct_record_ids"] <= summed_ids


def test_stable_artifacts_rejects_bad_manifest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import modules.scrapers.recollection.inventory as inv

    campaign = "sabesp_expansao_2026"
    source = "valor"
    run_id = "wave_test_stable_bad_manifest"
    run_root = tmp_path / "data/campaigns" / campaign / "scrapers/runs" / run_id
    scrape = tmp_path / "outputs/campaigns" / campaign / "scrape" / run_id
    run_root.mkdir(parents=True)
    scrape.mkdir(parents=True)
    (run_root / "run_manifest.json").write_text(
        json.dumps({"campaign_id": campaign, "run_id": "other_run"}),
        encoding="utf-8",
    )
    (scrape / "matrix_summary.json").write_text(json.dumps({"entries": []}), encoding="utf-8")
    raw = run_root / "raw"
    raw.mkdir()
    (raw / f"{source}.csv").write_text("id,url,title,date,empresa,ticker,setor,body\n", encoding="utf-8")

    def fake_resolve(*, campaign_id: str, run_id: str, source: str) -> Path:
        return raw / f"{source}.csv"

    monkeypatch.setattr(inv, "resolve_run_csv", fake_resolve)
    monkeypatch.setattr(inv, "PROJECT_ROOT", tmp_path)
    job = {
        "attempts": 1,
        "run_id": run_id,
        "source": source,
        "job_id": "valor::2022-Q4",
        "attempt_history": [{"phase": "finished"}],
    }
    assert not job_has_stable_attempt_artifacts(job)


def test_arsesp_regulator_not_journalistic_window_ok() -> None:
    from modules.scrapers.benchmark.cvm_sidecar_evidence import load_site_sidecar_index

    run_id = "wave_cand_full_recollection_b11_arsesp_2022q3_20261207"
    csv_path = (
        Path("data/campaigns/sabesp_expansao_2026/scrapers/runs")
        / run_id
        / "raw"
        / "arsesp.csv"
    )
    if not csv_path.is_file():
        pytest.skip("run Arsesp 2022-Q3 ausente neste clone")
    from modules.scrapers.schema.csv import read_csv

    rows = read_csv(csv_path)
    row = next(r for r in rows if str(r.get("id") or "").startswith("arsesp_"))
    regulator_index = load_site_sidecar_index(
        campaign_id="sabesp_expansao_2026",
        site_key="arsesp",
        run_ids={run_id},
    )
    structural, link = _row_integrity_proven(
        source="arsesp",
        run_id=run_id,
        row=row,
        ri_index={},
        cvm_index={},
        regulator_index=regulator_index,
    )
    assert structural in {
        "institutional_regulator_document_complete",
        "institutional_regulator_sidecar_incomplete",
    }
    assert link.startswith(
        ("record_id_sidecar_same_run", "record_id_sidecar_other_run")
    )
    assert "sidecar=" in link
    assert structural != "journalistic_window_evidence_ok"


def test_arsesp_regulator_rejects_url_heuristic_without_sidecar() -> None:
    row = {
        "id": "arsesp_test_no_sidecar",
        "titulo": "Deliberação Arsesp 1282/2021",
        "noticia": "ESTADO DE SÃO PAULO\nCompanhia de Saneamento Básico do Estado de São Paulo — Sabesp.",
        "url": "https://www.arsesp.sp.gov.br/site/Deliberacao/1282_2021.pdf",
        "data": "2022-07-01",
    }
    structural, link = _row_integrity_proven(
        source="arsesp",
        run_id="wave_test",
        row=row,
        ri_index={},
        cvm_index={},
        regulator_index={},
        cms_portal_index={},
    )
    assert structural == "institutional_regulator_unverified"
    assert link == "sidecar_missing"


def test_running_job_with_lineage_not_whole_job_skip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Job running na fila ainda entra no inventário se houver lineage audível."""
    import modules.scrapers.recollection.inventory as inv

    campaign = "sabesp_expansao_2026"
    source = "valor"
    run_id = "wave_test_running_overlay"
    rows = [
        {
            "id": "val_running_1",
            "data": "2024-04-10",
            "empresa": "Sabesp",
            "setor": "",
            "ticker": "",
            "titulo": "Sabesp na valor",
            "noticia": "A Sabesp comunicou investimento em manutenção da rede metropolitana.",
            "fonte": source,
            "url": "https://example.test/running-valor",
        }
    ]

    def fake_resolve(*, campaign_id: str, run_id: str, source: str) -> Path:
        root = tmp_path / "data/campaigns" / campaign_id / "scrapers/runs" / run_id / "raw"
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{source}.csv"
        write_csv(path, rows)
        return path

    def fake_iter_manifest_runs(*, collection_round: str = "full_recollection_b11"):
        from modules.scrapers.recollection.inventory import RunLineage

        return [
            RunLineage(
                run_id=run_id,
                job_id="valor::2024-Q2",
                source=source,
                campaign_revision="test",
                manifest_path="run_manifest.json",
            )
        ]

    backlog_path = tmp_path / "backlog.json"
    backlog_path.write_text(
        json.dumps(
            {
                "collection_round": "full_recollection_b11",
                "jobs": [
                    {
                        "job_id": "valor::2024-Q2",
                        "source": source,
                        "collection_round": "full_recollection_b11",
                        "execution_state": "running",
                        "coverage_state": "discovery_incomplete",
                        "since": "2024-04-01",
                        "until": "2024-06-30",
                        "interval_label": "2024-Q2",
                        "run_id": run_id,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    campaign_yaml = tmp_path / "configs/campaigns" / campaign / "campaign.yaml"
    campaign_yaml.parent.mkdir(parents=True)
    campaign_yaml.write_text(f"sources:\n  - {source}\n", encoding="utf-8")

    monkeypatch.setattr(inv, "resolve_run_csv", fake_resolve)
    monkeypatch.setattr(inv, "iter_manifest_runs", fake_iter_manifest_runs)
    monkeypatch.setattr(inv, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(inv, "_CAMPAIGN", campaign)
    monkeypatch.setattr(inv, "load_ri_sidecar_index", lambda **_: {})
    monkeypatch.setattr(inv, "load_cvm_sidecar_index", lambda **_: {})
    monkeypatch.setattr(inv, "load_regulator_sidecar_index", lambda **_: {})

    payload = build_full_recollection_inventory(
        backlog_path=backlog_path,
        exclude_running=True,
    )
    reports = [r for r in payload.get("jobs") or [] if r.get("job_id") == "valor::2024-Q2"]
    assert len(reports) == 1
    assert reports[0].get("active_backlog_overlay") is True
    assert reports[0].get("dedupe_merge")
    assert not reports[0].get("skipped")


def test_sabesp_list_incidental_pertinence() -> None:
    body = "Petrobras, Vale, Sabesp e Itaú aparecem na lista de destaques do dia."
    out = classify_campaign_row(empresa="Outro", body=body)
    assert out["pertinence_disposition"] in {"incidental_mention", "inconclusive"}
    assert out["target_view_eligible"] == "false"