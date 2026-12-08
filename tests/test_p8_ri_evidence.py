"""Evidência RI — conflitos de sidecar."""

from modules.datasets.p8_ri_evidence import link_ri_csv_row, load_ri_sidecar_index


def test_ri_sidecar_hash_conflict_not_silent(monkeypatch, tmp_path) -> None:
    import modules.datasets.p8_ri_evidence as ri_ev

    campaign = "sabesp_expansao_2026"
    run_a = "wave_ri_a"
    run_b = "wave_ri_b"
    sidecar = tmp_path / "outputs/campaigns/sabesp_expansao_2026/scrape/meta/runs"
    for run_id, sha in ((run_a, "aaa"), (run_b, "bbb")):
        path = sidecar / run_id / "sabesp_ri_document_meta.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            '{"record_id":"ri_doc_1","text_sha256":"%s","extraction":{"extraction_status":"complete"}}\n'
            % sha,
            encoding="utf-8",
        )

    def fake_default_sidecar_path(*, campaign: str, site_key: str, run_id: str) -> object:
        return sidecar / run_id / "sabesp_ri_document_meta.jsonl"

    monkeypatch.setattr(ri_ev, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(ri_ev, "default_sidecar_path", fake_default_sidecar_path)

    index = load_ri_sidecar_index(campaign_id=campaign, run_ids={run_a, run_b})
    assert index["ri_doc_1"].get("sidecar_identity_conflict") is True
    meta, link = link_ri_csv_row(
        record_id="ri_doc_1",
        run_id=run_a,
        sidecar_index=index,
        body_text_sha256="aaa",
    )
    assert link == "ri_sidecar_identity_conflict"
    assert meta is None