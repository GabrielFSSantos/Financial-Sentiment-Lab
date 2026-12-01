"""Protocol lock P11."""

from __future__ import annotations

import json
from pathlib import Path

from modules.experiment.campaign.protocol_lock import (
    build_protocol_lock,
    verify_protocol_lock_integrity,
    write_protocol_lock,
)


def _seed_minimal_corpus(corpus: Path) -> None:
    corpus.mkdir(parents=True, exist_ok=True)
    (corpus / "articles_canonical.csv").write_text(
        "id,titulo,noticia,data\nn1,t,h,2024-01-01\n", encoding="utf-8"
    )
    manifest = {"sha256": "abc", "n_articles": 1}
    (corpus / "corpus_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    split = {"external_holdout": {"status": "none"}}
    (corpus / "split_manifest.json").write_text(json.dumps(split), encoding="utf-8")


def test_build_protocol_lock_synthetic(project_root: Path, tmp_path: Path) -> None:
    corpus = tmp_path / "corpus_p02"
    _seed_minimal_corpus(corpus)
    payload = build_protocol_lock(
        corpus_dir=corpus,
        protocol_path=project_root / "configs/campaigns/iti_v2/protocol.yaml",
        analysis_plan_path=project_root / "configs/campaigns/iti_v2/analysis_plan.yaml",
        project_root=project_root,
    )
    assert payload["hashes"]["protocol_sha256"]
    write_protocol_lock(corpus / "protocol_lock.json", payload)
    ok, errors = verify_protocol_lock_integrity(corpus, project_root=project_root)
    assert ok, errors


def test_build_protocol_lock_integrity_detects_tamper(
    project_root: Path, tmp_path: Path
) -> None:
    corpus = tmp_path / "corpus_p02"
    _seed_minimal_corpus(corpus)
    payload = build_protocol_lock(
        corpus_dir=corpus,
        protocol_path=project_root / "configs/campaigns/iti_v2/protocol.yaml",
        analysis_plan_path=project_root / "configs/campaigns/iti_v2/analysis_plan.yaml",
        project_root=project_root,
    )
    write_protocol_lock(corpus / "protocol_lock.json", payload)
    (corpus / "articles_canonical.csv").write_text("tampered\n", encoding="utf-8")
    ok, errors = verify_protocol_lock_integrity(corpus, project_root=project_root)
    assert not ok
    assert errors