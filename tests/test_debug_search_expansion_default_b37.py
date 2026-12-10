"""CLI debug-search — config expansão por default (B.37)."""

from __future__ import annotations

from modules.scrapers.cli.debug_search import build_parser


def test_debug_search_defaults_to_scrapers_expansion() -> None:
    parser = build_parser()
    args = parser.parse_args(
        ["--site", "agencia_brasil", "--since", "2022-05-02", "--until", "2022-06-30"]
    )
    assert args.config == "configs/scrapers_expansion.yaml"


def test_expansion_config_enables_ab_ap_ninja() -> None:
    from modules.scrapers import PROJECT_ROOT
    from modules.scrapers.config.loader import load_scrapers_configuration

    cfg = load_scrapers_configuration(
        project_root=PROJECT_ROOT,
        config_path=PROJECT_ROOT / "configs/scrapers_expansion.yaml",
    )
    for key in ("agencia_brasil", "agencia_publica", "midia_ninja"):
        sites = cfg.enabled_sites(site_key=key)
        assert sites, f"fonte desabilitada: {key}"