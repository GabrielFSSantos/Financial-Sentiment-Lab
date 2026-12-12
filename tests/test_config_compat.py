"""Atestação de compatibilidade de config por fonte (evita run sucessor indevido)."""

from __future__ import annotations

import json

from modules.scrapers.campaign import config_compat
from modules.scrapers.campaign.config_compat import (
    attested_compatible,
    build_attestation,
    scrapers_site_diff,
)
from modules.scrapers.scripts import historical_collection_backlog as backlog

_OLD = """
defaults:
  delay_seconds: 2
sites:
  a:
    scraping: {search_strategy: playwright_listing}
  b:
    scraping: {search_strategy: rss}
"""
_NEW_SITE_ONLY = _OLD.replace("playwright_listing", "sabesp_cms_api")
_NEW_DEFAULTS = _OLD.replace("delay_seconds: 2", "delay_seconds: 3")


def test_site_diff_detects_only_changed_site():
    assert scrapers_site_diff(_OLD, _NEW_SITE_ONLY) == {
        "changed_sites": ["a"],
        "non_site_sections_changed": False,
    }
    assert scrapers_site_diff(_OLD, _NEW_DEFAULTS)["non_site_sections_changed"] is True


def _att(att_id, frm, to, changed, non_site=False):
    return {
        "attestation_id": att_id,
        "from_config_sha256": frm,
        "to_config_sha256": to,
        "changed_sites": changed,
        "non_site_sections_changed": non_site,
    }


def test_attested_compatible_chain_and_exclusions():
    atts = [_att("x1", "s0", "s1", ["a"]), _att("x2", "s1", "s2", ["c"])]
    assert attested_compatible("s0", "s2", "b", atts) == ["x1", "x2"]
    assert attested_compatible("s0", "s2", "a", atts) is None
    assert attested_compatible("s0", "s1", "b", [_att("x3", "s0", "s1", ["a"], True)]) is None
    assert attested_compatible("s0", "s0", "b", atts) is None


def test_build_attestation_hashes_and_diff():
    att = build_attestation(
        attestation_id="t",
        from_config_sha256="f",
        to_config_sha256="g",
        old_text=_OLD,
        new_text=_NEW_SITE_ONLY,
        scrapers_config="configs/x.yaml",
        reason="r",
    )
    assert att["changed_sites"] == ["a"]
    assert len(att["from_scrapers_yaml_sha256"]) == 64


def test_prepare_job_carries_attested_config_without_fork(tmp_path, monkeypatch):
    run_root = tmp_path / "run"
    run_root.mkdir()
    (run_root / "run_manifest.json").write_text(
        json.dumps({"run_id": "r1", "config_sha256": "old"}), encoding="utf-8"
    )
    att_path = tmp_path / "att.json"
    att_path.write_text(
        json.dumps({"attestations": [_att("b58", "old", "new", ["sabesp_noticias"])]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(config_compat, "ATTESTATIONS_PATH", att_path)
    monkeypatch.setattr(backlog, "_job_config_sha256", lambda job: "new")
    monkeypatch.setattr(backlog, "_job_run_root", lambda job: run_root)

    job = {
        "job_id": "valor::2023-Q4",
        "source": "valor",
        "run_id": "r1",
        "execution_state": "queued",
        "coverage_state": "recovery_incomplete",
        "campaign_revision": "b50_20261210",
    }
    assert backlog.prepare_job_run_identity(job) is None
    assert job["run_id"] == "r1"
    assert job["campaign_revision"] == "b50_20261210"
    manifest = json.loads((run_root / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["config_sha256"] == "new"
    assert manifest["manifest_patch_attestations"][-1]["config_compat_attestations"] == ["b58"]


def test_prepare_job_still_forks_for_changed_source(tmp_path, monkeypatch):
    run_root = tmp_path / "run"
    run_root.mkdir()
    (run_root / "run_manifest.json").write_text(
        json.dumps({"run_id": "r1", "config_sha256": "old"}), encoding="utf-8"
    )
    att_path = tmp_path / "att.json"
    att_path.write_text(
        json.dumps({"attestations": [_att("b58", "old", "new", ["sabesp_noticias"])]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(config_compat, "ATTESTATIONS_PATH", att_path)
    monkeypatch.setattr(backlog, "_job_config_sha256", lambda job: "new")
    monkeypatch.setattr(backlog, "_job_run_root", lambda job: run_root)
    job = {
        "job_id": "sabesp_noticias::2023-Q2",
        "source": "sabesp_noticias",
        "run_id": "r1",
        "execution_state": "queued",
        "coverage_state": "pending",
    }
    assert backlog.prepare_job_run_identity(job) is None
    assert job["run_id"] != "r1"
    assert job["run_lineage"][-1]["reason"] == "config_sha256_incompatible"
