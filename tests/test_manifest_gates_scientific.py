"""Gate científico — pertinência e escopo por fonte."""

from modules.scrapers.benchmark.manifest_gates import _evaluate_acceptance_set


def _manifest_block(**overrides):
    base = {
        "frozen": True,
        "reference_artifact": "docs/research_trail/benchmark_independent_freeze_cvm_20261210.json",
        "independence_proven": True,
    }
    base.update(overrides)
    return base


def test_extraction_without_pertinence_not_approved(tmp_path, monkeypatch):
    from modules.scrapers.benchmark import manifest_gates
    from modules.scrapers import PROJECT_ROOT

    freeze = PROJECT_ROOT / "docs/research_trail/benchmark_independent_freeze_cvm_20261210.json"
    if not freeze.is_file():
        return
    manifest = {
        "metrics": {
            "extraction": {"precision_min": 0.95, "recall_min": 0.95, "f1_min": 0.95},
            "pertinence": {"precision_min": 0.90, "recall_min": 0.90, "f1_min": 0.90},
            "critical_cases_pass_rate": 1.0,
        },
        "computed_acceptance_metrics": {
            "cvm_ipe": {
                "editorial_precision": 0.99,
                "editorial_recall": 0.99,
                "editorial_f1": 0.99,
            }
        },
    }
    ev = _evaluate_acceptance_set("cvm_ipe", _manifest_block(), manifest)
    assert ev["approved"] is False
    assert ev["reason"] == "pertinence_metrics_missing"


def test_global_scope_lists_fourteen_sources_when_configured():
    from modules.scrapers.benchmark.manifest_gates import run_scientific_gate

    scope = [
        "g1_economia",
        "infomoney",
        "money_times",
        "valor",
        "exame",
        "agencia_brasil",
        "midia_ninja",
        "agencia_publica",
        "sabesp_noticias",
        "sabesp_ri",
        "arsesp",
        "cetesb",
        "mp_sp",
        "cvm_ipe",
    ]
    manifest = {
        "global_approval_scope": {"sources": scope},
        "development_sets": {k: {"n_available": 0} for k in scope},
        "acceptance_sets": {"cvm_ipe": {"frozen": True, "reference_artifact": "missing.json"}},
        "metrics": {
            "extraction": {"precision_min": 0.95, "recall_min": 0.95, "f1_min": 0.95},
            "pertinence": {"precision_min": 0.90, "recall_min": 0.90, "f1_min": 0.90},
        },
        "computed_acceptance_metrics": {},
    }
    out = run_scientific_gate(manifest=manifest, inventory={"development": [], "acceptance_candidates": []}, integrity_ok=True)
    assert out["global_scope"]["scope_sources"] == sorted(scope)
    assert len(out["global_scope"]["scope_sources"]) == 14


def test_one_source_approved_does_not_imply_other():
    from modules.scrapers.benchmark.manifest_gates import run_scientific_gate

    manifest = {
        "acceptance_sets": {
            "cvm_ipe": _manifest_block(independence_proven=False),
            "exame": {"frozen": False},
        },
        "metrics": {
            "extraction": {"precision_min": 0.95, "recall_min": 0.95, "f1_min": 0.95},
            "pertinence": {"precision_min": 0.90, "recall_min": 0.90, "f1_min": 0.90},
        },
        "computed_acceptance_metrics": {},
    }
    out = run_scientific_gate(manifest=manifest, inventory={"development": [], "acceptance_candidates": []}, integrity_ok=True)
    assert out["approved"] is False
    assert "cvm_ipe" in out["required_frozen_sources"]