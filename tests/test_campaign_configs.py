from pathlib import Path

import yaml

from modules.common.paths import CONFIGS_DIR


def test_sabesp_campaign_yaml_present() -> None:
    for name in ("sabesp_mestrado", "sabesp_scraper_validation"):
        path = CONFIGS_DIR / "campaigns" / name / "campaign.yaml"
        assert path.is_file(), path
        meta = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert meta.get("promote_automatically") is False