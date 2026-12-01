import hashlib
from pathlib import Path

import pytest

from modules.common.paths import PROJECT_ROOT
from modules.datasets.freeze_corpus import freeze_from_strict


@pytest.mark.skipif(
    not (PROJECT_ROOT / "data/water_utilities_corpus/articles_strict_sabesp.csv").is_file(),
    reason="strict csv missing",
)
def test_freeze_immutable_without_force(tmp_path: Path) -> None:
    strict = PROJECT_ROOT / "data/water_utilities_corpus/articles_strict_sabesp.csv"
    freeze_from_strict(strict, release_dir=tmp_path)
    import pytest

    with pytest.raises(RuntimeError, match="release já congelada"):
        freeze_from_strict(strict, release_dir=tmp_path, force=False)


def test_freeze_corpus_counts(tmp_path: Path) -> None:
    strict = PROJECT_ROOT / "data/water_utilities_corpus/articles_strict_sabesp.csv"
    manifest = freeze_from_strict(strict, release_dir=tmp_path)
    assert manifest["status"] == "frozen"
    assert manifest["n_strict"] == 1254
    assert manifest["n_official"] == manifest["layers"]["n_entity_eligible"]
    inv = tmp_path / "corpus_official_inventory.jsonl"
    assert inv.is_file()
    assert hashlib.sha256((tmp_path / "corpus_official_v1.csv").read_bytes()).hexdigest() == manifest[
        "artifact_csv_sha256"
    ]