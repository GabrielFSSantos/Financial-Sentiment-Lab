import json
from pathlib import Path

import pytest

from modules.common.paths import PROJECT_ROOT
from modules.datasets.official_corpus import verify_official_release


@pytest.mark.skipif(
    not (PROJECT_ROOT / "data/campaigns/sabesp_mestrado/datasets/releases/corpus_official_v2.csv").is_file(),
    reason="release v2 ausente",
)
def test_verify_v2_release() -> None:
    release = PROJECT_ROOT / "data/campaigns/sabesp_mestrado/datasets/releases"
    report = verify_official_release(release, corpus_version="v2")
    assert report["ok"] is True
    manifest = json.loads((release / "corpus_official_manifest_v2.json").read_text(encoding="utf-8"))
    assert manifest["corpus_official_version"] == "corpus_official_v2_20261202"
    assert manifest.get("active_campaign_pointer") is True
    assert manifest["status"] == "frozen"
    assert manifest.get("n_official") == 576