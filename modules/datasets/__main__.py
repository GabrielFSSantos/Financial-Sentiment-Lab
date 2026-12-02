"""CLI do módulo de datasets: fetch, check e validate."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from modules.datasets import PROJECT_ROOT
from modules.datasets.assets import (
    AssetFetchError,
    check_dataset_assets,
    fetch_enabled_datasets,
)
from modules.datasets.config.loader import (
    ConfigurationError,
    load_datasets_configuration,
)
from modules.datasets.loader import DatasetLoader, validate_dataset


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m modules.datasets",
        description="Gerencia download e validação de datasets.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    fetch_parser = subparsers.add_parser(
        "fetch",
        help="Baixa datasets enabled ausentes.",
    )
    fetch_parser.add_argument(
        "--dataset",
        action="append",
        dest="datasets",
        help="Baixa apenas o dataset informado (pode repetir).",
    )
    fetch_parser.add_argument(
        "--config",
        default="configs/datasets.yaml",
        help="Caminho para configs/datasets.yaml.",
    )

    check_parser = subparsers.add_parser(
        "check",
        help="Lista datasets enabled com source ausentes.",
    )
    check_parser.add_argument(
        "--config",
        default="configs/datasets.yaml",
        help="Caminho para configs/datasets.yaml.",
    )

    validate_parser = subparsers.add_parser(
        "validate",
        help="Valida formato e colunas mapeadas.",
    )
    validate_parser.add_argument(
        "--dataset",
        action="append",
        dest="datasets",
        help="Valida apenas o dataset informado (pode repetir).",
    )
    validate_parser.add_argument(
        "--config",
        default="configs/datasets.yaml",
        help="Caminho para configs/datasets.yaml.",
    )

    inventory_parser = subparsers.add_parser(
        "inventory",
        help="Gera corpus_manifest.json para um CSV de notícias (P02).",
    )
    inventory_parser.add_argument(
        "csv_path",
        help="Caminho do corpus CSV (ex.: data/water_utilities_corpus/articles_strict_sabesp.csv).",
    )
    inventory_parser.add_argument(
        "--output-dir",
        default="outputs/corpus_inventory",
        help="Diretório de saída do manifesto.",
    )

    prepare_parser = subparsers.add_parser(
        "prepare-corpus",
        help="Pipeline P02 completo (manifesto, dedup, cobertura, splits).",
    )
    prepare_parser.add_argument(
        "csv_path",
        help="Corpus CSV de entrada (somente leitura).",
    )
    prepare_parser.add_argument(
        "--output-dir",
        default="outputs/corpus_inventory/iti_v2_p02",
        help="Diretório de artefatos P02.",
    )

    holdout_parser = subparsers.add_parser(
        "select-holdout",
        help="Seleciona holdout temporal (sem retornos).",
    )
    holdout_parser.add_argument(
        "--corpus-dir",
        default="outputs/corpus_inventory/iti_v2_p02",
    )
    holdout_parser.add_argument("--holdout-weeks", type=int, default=12)

    audit_parser = subparsers.add_parser(
        "audit-corpus",
        help="Relatório de qualidade textual (CSV de notícias).",
    )
    audit_parser.add_argument(
        "csv_path",
        help="Corpus CSV (ex.: data/water_utilities_corpus/articles_strict_sabesp.csv).",
    )
    audit_parser.add_argument(
        "--output",
        default="data/water_utilities_corpus/corpus_quality_audit.csv",
        help="CSV de saída com flags por id.",
    )

    integral_parser = subparsers.add_parser(
        "audit-integral",
        help="Auditoria estrutural 1.254 + reconciliação triagem opcional.",
    )
    integral_parser.add_argument("csv_path", nargs="?", default="data/water_utilities_corpus/articles_strict_sabesp.csv")
    integral_parser.add_argument("--triagem", type=Path, default=None)
    integral_parser.add_argument(
        "--output-dir",
        default="outputs/corpus_inventory/corpus_integral",
    )

    reconcile_parser = subparsers.add_parser(
        "reconcile-corpus",
        help="Compara URLs strict histórico vs CSVs de recoleta.",
    )
    reconcile_parser.add_argument(
        "historical_csv",
        nargs="?",
        default="data/water_utilities_corpus/articles_strict_sabesp.csv",
    )
    reconcile_parser.add_argument(
        "--recollect-glob",
        default="data/runs/*/raw/*.csv",
    )
    reconcile_parser.add_argument(
        "--output",
        default="outputs/corpus_inventory/reconcile_latest.json",
    )

    funnel_parser = subparsers.add_parser(
        "layer-funnel",
        help="Contagens por camada (DR-033) para um CSV strict.",
    )
    funnel_parser.add_argument("csv_path", nargs="?", default="data/water_utilities_corpus/articles_strict_sabesp.csv")
    funnel_parser.add_argument("--exposure-registry", type=Path, required=False)

    freeze_parser = subparsers.add_parser(
        "freeze-corpus",
        help="Congela corpus oficial v1 a partir do strict histórico (DR-037).",
    )
    freeze_parser.add_argument(
        "csv_path",
        nargs="?",
        default="data/water_utilities_corpus/articles_strict_sabesp.csv",
    )
    freeze_parser.add_argument(
        "--release-dir",
        default="data/campaigns/sabesp_mestrado/datasets/releases",
    )
    freeze_parser.add_argument("--exposure-registry", type=Path, default=None)
    verify_parser = subparsers.add_parser(
        "verify-official-corpus",
        help="Verifica hashes da release congelada (sem reescrever).",
    )
    verify_parser.add_argument(
        "--release-dir",
        default="data/campaigns/sabesp_mestrado/datasets/releases",
    )
    verify_parser.add_argument(
        "--version",
        choices=("v1", "v2", "active"),
        default="active",
        help="v1/v2 manifest; active = ponteiro campaign (v1 até onda E).",
    )

    promote_parser = subparsers.add_parser(
        "promote-official-corpus",
        help="Promove build candidato aceito → release v2 (não altera campaign.yaml).",
    )
    promote_parser.add_argument("--build-id", default="20261202_final_exec")
    promote_parser.add_argument(
        "--corpus-version",
        default="corpus_official_v2_20261202",
    )
    promote_parser.add_argument(
        "--release-dir",
        default="data/campaigns/sabesp_mestrado/datasets/releases",
    )
    promote_parser.add_argument("--dry-run", action="store_true")

    candidate_parser = subparsers.add_parser(
        "build-candidate-corpus",
        help="Reconcilia recoleta e gera corpus candidato (sem promoção).",
    )
    candidate_parser.add_argument(
        "--historical",
        default="data/water_utilities_corpus/articles_strict_sabesp.csv",
    )
    candidate_parser.add_argument(
        "--official",
        default="",
        help="CSV oficial (obrigatório); padrão: resolve_official_corpus_csv.",
    )
    candidate_parser.add_argument("--campaign", default="sabesp_scraper_validation")
    candidate_parser.add_argument("--run-id", default="sabesp_validation_20261201")
    candidate_parser.add_argument(
        "--recollect-glob",
        default="",
        help="Padrão: raw/*.csv do run-id na campanha.",
    )
    candidate_parser.add_argument(
        "--out-dir",
        default="data/campaigns/sabesp_scraper_validation/datasets/candidates",
        help="Raiz; cada build usa subpasta --build-id.",
    )
    candidate_parser.add_argument(
        "--build-id",
        default="",
        help="Subpasta de saída; padrão: timestamp UTC + fase.",
    )
    candidate_parser.add_argument(
        "--phase",
        choices=("partial", "final"),
        default="partial",
    )
    candidate_parser.add_argument("--allow-overwrite", action="store_true")

    validate_matrix = subparsers.add_parser(
        "validate-matrix",
        help="Valida células, relatórios e matrix_summary da recoleta.",
    )
    validate_matrix.add_argument("--campaign", default="sabesp_scraper_validation")
    validate_matrix.add_argument("--run-id", default="sabesp_validation_20261201")

    recovery = subparsers.add_parser(
        "directed-recovery",
        help="Plano/recuperação dirigida (Exame title-only).",
    )
    recovery.add_argument("--limit", type=int, default=25)
    recovery.add_argument("--apply", action="store_true", help="Executa HTTP (rede).")
    recovery.add_argument(
        "--output",
        default="outputs/campaigns/sabesp_scraper_validation/directed_recovery/exame_recovery.json",
    )

    accept = subparsers.add_parser(
        "accept-candidate-build",
        help="Auditoria sanitizada do build candidato (aceitação).",
    )
    accept.add_argument("--build-id", default="20261202_final_exec")
    accept.add_argument(
        "--output",
        default="outputs/campaigns/sabesp_scraper_validation/candidate_acceptance.json",
    )

    return parser


def _cmd_fetch(args: argparse.Namespace) -> int:
    try:
        configuration = load_datasets_configuration(
            project_root=PROJECT_ROOT,
            config_path=args.config,
        )
        summary = fetch_enabled_datasets(
            configuration,
            dataset_keys=args.datasets,
        )
    except (ConfigurationError, AssetFetchError) as error:
        print(error, file=sys.stderr)
        return 1

    for report in summary.reports:
        print(
            f"[{report.status}] {report.asset_key}: "
            f"{report.target} — {report.message}"
        )

    print(
        f"Concluído: {summary.downloaded_count} baixado(s), "
        f"{summary.failed_count} falha(s)."
    )
    return 0 if summary.failed_count == 0 else 1


def _cmd_check(args: argparse.Namespace) -> int:
    try:
        configuration = load_datasets_configuration(
            project_root=PROJECT_ROOT,
            config_path=args.config,
        )
    except ConfigurationError as error:
        print(error, file=sys.stderr)
        return 1

    missing = check_dataset_assets(configuration)
    if not missing:
        print("Todos os datasets enabled com source estão presentes.")
        return 0

    print("Assets ausentes:")
    for item in missing:
        print(f"  - {item}")
    return 1


def _cmd_validate(args: argparse.Namespace) -> int:
    try:
        configuration = load_datasets_configuration(
            project_root=PROJECT_ROOT,
            config_path=args.config,
        )
    except ConfigurationError as error:
        print(error, file=sys.stderr)
        return 1

    selected = configuration.enabled_datasets
    if args.datasets:
        keys = set(args.datasets)
        selected = tuple(
            dataset
            for dataset in configuration.datasets
            if dataset.key in keys
        )
        missing = keys - {dataset.key for dataset in selected}
        if missing:
            print(
                f"Datasets não encontrados: {sorted(missing)}",
                file=sys.stderr,
            )
            return 1

    exit_code = 0

    for dataset in selected:
        try:
            report = validate_dataset(dataset)
            print(
                f"[OK] {report['dataset_key']}: "
                f"{len(report['columns'])} coluna(s) mapeada(s)"
            )
        except Exception as error:
            exit_code = 1
            print(f"[ERRO] {dataset.key}: {error}", file=sys.stderr)

    return exit_code


def _cmd_inventory(args: argparse.Namespace) -> int:
    from pathlib import Path

    from modules.datasets.corpus_inventory import build_corpus_manifest, write_inventory

    csv_path = Path(args.csv_path)
    if not csv_path.is_absolute():
        csv_path = PROJECT_ROOT / csv_path
    try:
        manifest = build_corpus_manifest(csv_path)
        out = write_inventory(PROJECT_ROOT / args.output_dir, manifest)
        print(f"Manifesto escrito em {out}")
        return 0
    except Exception as error:
        print(error, file=sys.stderr)
        return 1


def _cmd_prepare_corpus(args: argparse.Namespace) -> int:
    from pathlib import Path

    from modules.datasets.corpus_prepare import run_p02_prepare

    csv_path = Path(args.csv_path)
    if not csv_path.is_absolute():
        csv_path = PROJECT_ROOT / csv_path
    out_dir = PROJECT_ROOT / args.output_dir
    try:
        paths = run_p02_prepare(csv_path, out_dir)
        for name, path in paths.items():
            print(f"{name}: {path}")
        return 0
    except Exception as error:
        print(error, file=sys.stderr)
        return 1


def _cmd_audit_integral(args: argparse.Namespace) -> int:
    from modules.datasets.corpus_integral_audit import run_integral_audit

    csv_path = Path(args.csv_path)
    if not csv_path.is_absolute():
        csv_path = PROJECT_ROOT / csv_path
    out_dir = Path(args.output_dir)
    if not out_dir.is_absolute():
        out_dir = PROJECT_ROOT / out_dir
    triagem = args.triagem
    if triagem and not triagem.is_absolute():
        triagem = PROJECT_ROOT / triagem
    paths = run_integral_audit(csv_path, triagem_csv=triagem, output_dir=out_dir)
    for k, v in paths.items():
        print(f"{k}: {v}")
    return 0


def _cmd_audit_corpus(args: argparse.Namespace) -> int:
    from pathlib import Path

    from modules.datasets.corpus_quality import audit_csv_rows, read_csv_dicts, write_audit_report

    csv_path = Path(args.csv_path)
    if not csv_path.is_absolute():
        csv_path = PROJECT_ROOT / csv_path
    out = Path(args.output)
    if not out.is_absolute():
        out = PROJECT_ROOT / out
    rows = read_csv_dicts(csv_path)
    report = audit_csv_rows(rows, id_key="id")
    write_audit_report(out, report)
    n_bad = sum(1 for r in report if r.get("evaluable_for_annotation") == "False")
    print(f"Audit: {len(report)} linhas, {n_bad} não elegíveis para anotação → {out}")
    return 0


def _cmd_select_holdout(args: argparse.Namespace) -> int:
    from pathlib import Path

    from modules.datasets.holdout_selection import select_calendar_holdout

    corpus_dir = Path(args.corpus_dir)
    if not corpus_dir.is_absolute():
        corpus_dir = PROJECT_ROOT / corpus_dir
    canonical = corpus_dir / "articles_canonical.csv"
    try:
        split = select_calendar_holdout(
            canonical,
            corpus_dir,
            holdout_weeks=args.holdout_weeks,
        )
        print(json.dumps(split["external_holdout"], indent=2, ensure_ascii=False))
        return 0
    except Exception as error:
        print(error, file=sys.stderr)
        return 1


def _cmd_reconcile_corpus(args: argparse.Namespace) -> int:
    from pathlib import Path

    from modules.datasets.corpus_reconcile import write_reconcile_report

    hist = Path(args.historical_csv)
    if not hist.is_absolute():
        hist = PROJECT_ROOT / hist
    out = Path(args.output)
    if not out.is_absolute():
        out = PROJECT_ROOT / out
    report = write_reconcile_report(
        historical_csv=hist,
        recollect_glob=args.recollect_glob,
        out_path=out,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


def _cmd_validate_matrix(args: argparse.Namespace) -> int:
    from modules.datasets.matrix_validation import validate_matrix_run

    report = validate_matrix_run(campaign_id=args.campaign, run_id=args.run_id)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report.get("matrix_complete") else 1


def _cmd_accept_candidate_build(args: argparse.Namespace) -> int:
    from pathlib import Path

    from modules.datasets.candidate_acceptance import build_acceptance_report, write_acceptance_report

    out = Path(args.output)
    if not out.is_absolute():
        out = PROJECT_ROOT / out
    sidecar = out.parent / "acceptance_sidecar"
    report = build_acceptance_report(build_id=args.build_id, sidecar_dir=sidecar)
    write_acceptance_report(out, report)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report.get("ok") else 1


def _cmd_directed_recovery(args: argparse.Namespace) -> int:
    from pathlib import Path

    from modules.datasets.directed_recovery import (
        apply_recovery_attempts,
        plan_exame_recovery,
        write_recovery_manifest,
    )

    strict = PROJECT_ROOT / "data/water_utilities_corpus/articles_strict_sabesp.csv"
    plan = plan_exame_recovery(strict_csv=strict, limit=args.limit)
    if args.apply:
        plan = apply_recovery_attempts(plan)
    out = Path(args.output)
    if not out.is_absolute():
        out = PROJECT_ROOT / out
    write_recovery_manifest(out, plan)
    print(json.dumps(plan, indent=2, ensure_ascii=False))
    return 0


def _cmd_build_candidate_corpus(args: argparse.Namespace) -> int:
    from pathlib import Path

    from modules.datasets.candidate_builder import CandidateBuildOptions, build_candidate_artifacts
    from modules.datasets.candidate_closure import (
        assert_safe_for_final_build,
        default_run_root,
        new_build_id,
        resolve_output_dir,
    )
    from modules.datasets.official_corpus import resolve_official_corpus_csv

    hist = Path(args.historical)
    if not hist.is_absolute():
        hist = PROJECT_ROOT / hist
    if args.official:
        official = Path(args.official)
        if not official.is_absolute():
            official = PROJECT_ROOT / official
    else:
        official = resolve_official_corpus_csv(required=True)

    run_root = default_run_root(args.campaign, args.run_id)
    recollect_glob = args.recollect_glob or str(run_root / "raw/*.csv")

    recovery_manifest = PROJECT_ROOT / (
        f"outputs/campaigns/{args.campaign}/directed_recovery/exame_recovery.json"
    )
    entity_rel = run_root / "entity_relations.jsonl"

    if args.phase == "final":
        try:
            matrix_report = assert_safe_for_final_build(
                run_root,
                campaign_id=args.campaign,
                run_id=args.run_id,
            )
        except RuntimeError as err:
            print(err, file=sys.stderr)
            return 2
    else:
        from modules.datasets.matrix_validation import validate_matrix_run

        matrix_report = validate_matrix_run(campaign_id=args.campaign, run_id=args.run_id)

    build_id = args.build_id or new_build_id(phase=args.phase)
    out_root = Path(args.out_dir)
    if not out_root.is_absolute():
        out_root = PROJECT_ROOT / out_root
    try:
        out_dir = resolve_output_dir(out_root, build_id, allow_overwrite=args.allow_overwrite)
    except FileExistsError as err:
        print(err, file=sys.stderr)
        return 1

    manifest = build_candidate_artifacts(
        CandidateBuildOptions(
            historical_csv=hist,
            official_csv=official,
            recollect_glob=recollect_glob,
            out_dir=out_dir,
            phase=args.phase,
            campaign_id=args.campaign,
            run_id=args.run_id,
            build_id=build_id,
            allow_overwrite=args.allow_overwrite,
            matrix_validation=matrix_report,
            entity_relations_path=entity_rel if entity_rel.is_file() else None,
            directed_recovery_manifest=recovery_manifest if recovery_manifest.is_file() else None,
        )
    )
    manifest.setdefault("matrix_validation", matrix_report)
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


def _cmd_promote_official_corpus(args: argparse.Namespace) -> int:
    from modules.datasets.promote_official_corpus import promote_from_candidate

    release_dir = Path(args.release_dir)
    if not release_dir.is_absolute():
        release_dir = PROJECT_ROOT / release_dir
    report = promote_from_candidate(
        args.build_id,
        corpus_version=args.corpus_version,
        release_dir=release_dir,
        dry_run=args.dry_run,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report.get("ok") or report.get("dry_run") else 1


def _cmd_verify_official_corpus(args: argparse.Namespace) -> int:
    from modules.datasets.official_corpus import verify_official_release

    release_dir = Path(args.release_dir)
    if not release_dir.is_absolute():
        release_dir = PROJECT_ROOT / release_dir
    version = None if args.version == "active" else args.version
    report = verify_official_release(release_dir, corpus_version=version)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report.get("ok") else 1


def _cmd_freeze_corpus(args: argparse.Namespace) -> int:
    from modules.datasets.freeze_corpus import freeze_from_strict

    csv_path = Path(args.csv_path)
    if not csv_path.is_absolute():
        csv_path = PROJECT_ROOT / csv_path
    release_dir = Path(args.release_dir)
    if not release_dir.is_absolute():
        release_dir = PROJECT_ROOT / release_dir
    manifest = freeze_from_strict(
        csv_path,
        release_dir=release_dir,
        exposure_registry=args.exposure_registry,
    )
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


def _cmd_layer_funnel(args: argparse.Namespace) -> int:
    from pathlib import Path

    from modules.datasets.corpus_layers import build_layer_counts
    from modules.datasets.corpus_quality import read_csv_dicts
    from modules.datasets.exposure_policy import load_blocks_evaluation

    csv_path = Path(args.csv_path)
    if not csv_path.is_absolute():
        csv_path = PROJECT_ROOT / csv_path
    rows = read_csv_dicts(csv_path)
    blocks: frozenset[str] = frozenset()
    if args.exposure_registry and Path(args.exposure_registry).is_file():
        blocks = load_blocks_evaluation(Path(args.exposure_registry), required=False)
    hold_csv = PROJECT_ROOT / "outputs/corpus_inventory/iti_v2_p02/holdout_news_ids.csv"
    holdout: frozenset[str] = frozenset()
    if hold_csv.is_file():
        holdout = frozenset(
            r.get("id", r.get("news_id", ""))
            for r in read_csv_dicts(hold_csv)
            if r.get("id") or r.get("news_id")
        )
    counts = build_layer_counts(rows, blocks_only=blocks, holdout=holdout)
    print(json.dumps(counts.to_dict(), indent=2, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "fetch":
        return _cmd_fetch(args)
    if args.command == "check":
        return _cmd_check(args)
    if args.command == "validate":
        return _cmd_validate(args)
    if args.command == "inventory":
        return _cmd_inventory(args)
    if args.command == "prepare-corpus":
        return _cmd_prepare_corpus(args)
    if args.command == "select-holdout":
        return _cmd_select_holdout(args)
    if args.command == "audit-corpus":
        return _cmd_audit_corpus(args)
    if args.command == "audit-integral":
        return _cmd_audit_integral(args)
    if args.command == "reconcile-corpus":
        return _cmd_reconcile_corpus(args)
    if args.command == "layer-funnel":
        return _cmd_layer_funnel(args)
    if args.command == "freeze-corpus":
        return _cmd_freeze_corpus(args)
    if args.command == "verify-official-corpus":
        return _cmd_verify_official_corpus(args)
    if args.command == "build-candidate-corpus":
        return _cmd_build_candidate_corpus(args)
    if args.command == "validate-matrix":
        return _cmd_validate_matrix(args)
    if args.command == "directed-recovery":
        return _cmd_directed_recovery(args)
    if args.command == "accept-candidate-build":
        return _cmd_accept_candidate_build(args)
    if args.command == "promote-official-corpus":
        return _cmd_promote_official_corpus(args)

    parser.error(f"Comando desconhecido: {args.command}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
