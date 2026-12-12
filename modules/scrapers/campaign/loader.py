"""Carrega campanha campaign_1 e aplica ao overlay de scrapers."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import yaml

from modules.scrapers import PROJECT_ROOT


@dataclass(frozen=True)
class CampaignSpec:
    campaign_id: str
    schema_version: str
    source_path: Path
    paths: Mapping[str, str]
    run_defaults: Mapping[str, Any]
    sites: tuple[str, ...]
    entities_config: Path | None
    discovery_queries: tuple[str, ...]
    discovery_query_policy: str
    sector_id: str

    @property
    def runs_root(self) -> Path:
        rel = self.paths.get("runs_root", "data/campaigns/_unknown/scrapers/runs")
        return PROJECT_ROOT / rel


def load_campaign(path: Path) -> CampaignSpec:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping):
        raise ValueError(f"Campanha inválida: {path}")
    schema = str(raw.get("schema_version", "")).strip()
    if schema != "campaign_1":
        raise ValueError(f"{path}: schema_version esperado campaign_1, obtido {schema!r}")
    campaign_id = str(raw.get("campaign_id", "")).strip()
    if not campaign_id:
        raise ValueError(f"{path}: campaign_id obrigatório")
    paths = dict(raw.get("paths") or {})
    run_defaults = dict(raw.get("run_defaults") or {})
    sites_raw = raw.get("sites") or []
    sites = tuple(str(s) for s in sites_raw) if isinstance(sites_raw, list) else ()

    entities_profile = raw.get("entities_profile") or {}
    entities_path: Path | None = None
    if isinstance(entities_profile, Mapping):
        src = str(entities_profile.get("config", "")).strip()
        if src:
            entities_path = PROJECT_ROOT / src

    discovery = raw.get("discovery") or {}
    queries: tuple[str, ...] = ()
    discovery_query_policy = "merge_append"
    if isinstance(discovery, Mapping):
        q = discovery.get("queries")
        if isinstance(q, list) and q:
            queries = tuple(str(x) for x in q)
        policy = str(discovery.get("query_policy") or "").strip()
        if policy:
            discovery_query_policy = policy

    sector = raw.get("sector") or {}
    sector_id = "default"
    if isinstance(sector, Mapping):
        sector_id = str(sector.get("id", "default"))

    return CampaignSpec(
        campaign_id=campaign_id,
        schema_version=schema,
        source_path=path.resolve(),
        paths=paths,
        run_defaults=run_defaults,
        sites=sites,
        entities_config=entities_path,
        discovery_queries=queries,
        discovery_query_policy=discovery_query_policy,
        sector_id=sector_id,
    )


def campaign_fingerprint(*, campaign: CampaignSpec, scrapers_config: Path) -> str:
    entity_bytes = b""
    if campaign.entities_config is not None and campaign.entities_config.is_file():
        entity_bytes = campaign.entities_config.read_bytes()
    parts = [
        campaign.source_path.read_bytes(),
        scrapers_config.read_bytes() if scrapers_config.is_file() else b"",
        entity_bytes,
        campaign.campaign_id.encode(),
        campaign.sector_id.encode(),
        ",".join(campaign.sites).encode(),
        ",".join(campaign.discovery_queries).encode(),
    ]
    return hashlib.sha256(b"|".join(parts)).hexdigest()


def apply_campaign_to_overlay(
    overlay: dict[str, Any],
    campaign: CampaignSpec,
) -> dict[str, Any]:
    defaults = dict(overlay.get("defaults") or {})
    if campaign.entities_config is not None:
        defaults["entities_config"] = str(
            campaign.entities_config.relative_to(PROJECT_ROOT)
            if campaign.entities_config.is_relative_to(PROJECT_ROOT)
            else campaign.entities_config
        )
    defaults["campaign_id"] = campaign.campaign_id
    defaults["sector_id"] = campaign.sector_id
    overlay["defaults"] = defaults

    if not campaign.discovery_queries:
        return overlay

    sites = overlay.get("sites")
    if not isinstance(sites, dict):
        return overlay
    for key, site in sites.items():
        if not isinstance(site, Mapping):
            continue
        scraping = dict(site.get("scraping") or {})
        site_queries = list(scraping.get("search_queries") or [])
        policy = campaign.discovery_query_policy or "merge_append"
        if scraping.get("preserve_site_queries_only"):
            merged_queries = site_queries or list(campaign.discovery_queries)
        elif policy in {"campaign_only", "campaign_target_only", "replace"}:
            merged_queries = list(campaign.discovery_queries)
        elif site_queries:
            merged_queries = list(
                dict.fromkeys(site_queries + [q for q in campaign.discovery_queries if q not in site_queries])
            )
        else:
            merged_queries = list(campaign.discovery_queries)
        scraping["search_queries"] = merged_queries
        site = dict(site)
        site["scraping"] = scraping
        sites[key] = site
    overlay["sites"] = sites
    return overlay


def write_run_manifest(
    run_root: Path,
    *,
    campaign: CampaignSpec,
    config_sha256: str,
    run_id: str,
    planned_sites: tuple[str, ...],
    since: str,
    until: str,
    matrix_sites: tuple[str, ...] | None = None,
    matrix_since: str | None = None,
    matrix_until: str | None = None,
    matrix_cells_planned: int | None = None,
    collection_round: str | None = None,
    campaign_revision: str | None = None,
    backlog_job_id: str | None = None,
    collection_attempt_id: str | None = None,
    run_purpose: str | None = None,
    git_commit: str | None = None,
    git_dirty: bool | None = None,
    adapter_versions: Mapping[str, Any] | None = None,
    acceptance_rules_version: str | None = None,
) -> Path:
    import json
    from datetime import datetime, timezone

    if git_commit is None or git_dirty is None:
        ident = git_execution_identity()
        if git_commit is None:
            git_commit = str(ident.get("git_commit") or "unknown")
        if git_dirty is None:
            git_dirty = bool(ident.get("git_dirty"))

    manifest = {
        "run_id": run_id,
        "campaign_id": campaign.campaign_id,
        "config_sha256": config_sha256,
        "campaign_path": str(campaign.source_path),
        "planned_sites": list(planned_sites),
        "since": since,
        "until": until,
        "matrix_sites": list(matrix_sites or planned_sites),
        "matrix_since": matrix_since or since,
        "matrix_until": matrix_until or until,
        "matrix_cells_planned": matrix_cells_planned,
        "collection_round": collection_round,
        "campaign_revision": campaign_revision,
        "backlog_job_id": backlog_job_id,
        "collection_attempt_id": collection_attempt_id,
        "run_purpose": run_purpose,
        "git_commit": git_commit,
        "git_dirty": git_dirty,
        "written_at": datetime.now(timezone.utc).isoformat(),
    }
    if adapter_versions is not None:
        manifest["adapter_versions"] = dict(adapter_versions)
    if acceptance_rules_version is not None:
        manifest["acceptance_rules_version"] = acceptance_rules_version
    path = run_root / "run_manifest.json"
    if path.is_file():
        try:
            prev = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(prev, dict):
                for key in ("matrix_sites", "matrix_since", "matrix_until", "matrix_cells_planned"):
                    if manifest.get(key) is None and prev.get(key) is not None:
                        manifest[key] = prev[key]
        except json.JSONDecodeError:
            pass
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return path


def _run_root_has_resume_artifacts(run_root: Path) -> bool:
    if not run_root.is_dir():
        return False
    markers = (
        run_root / "attempts.jsonl",
        run_root / "scrapers_overlay.yaml",
        run_root / ".scrape_state.json",
    )
    if any(p.is_file() for p in markers):
        return True
    url_attempts = run_root / "url_attempts"
    if url_attempts.is_dir() and any(url_attempts.iterdir()):
        return True
    raw = run_root / "raw"
    return raw.is_dir() and any(raw.iterdir())


def probe_run_manifest(run_root: Path) -> tuple[str, dict[str, Any] | None]:
    """Estado do manifesto: missing, missing_with_artifacts, corrupt, valid."""
    import json

    path = run_root / "run_manifest.json"
    if not path.is_file():
        if _run_root_has_resume_artifacts(run_root):
            return "missing_with_artifacts", None
        return "missing", None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return "corrupt", None
    if not isinstance(data, dict):
        return "corrupt", None
    return "valid", data


def read_run_manifest(run_root: Path) -> dict[str, Any] | None:
    status, manifest = probe_run_manifest(run_root)
    if status != "valid":
        return None
    return manifest


def patch_run_manifest_fields(
    run_root: Path,
    *,
    collection_round: str | None = None,
    campaign_revision: str | None = None,
    backlog_job_id: str | None = None,
) -> bool:
    """Preenche campos ausentes no manifesto sem apagar linhagem existente."""
    import json

    path = run_root / "run_manifest.json"
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    if not isinstance(data, dict):
        return False
    fields_added: dict[str, Any] = {}
    if collection_round and not data.get("collection_round"):
        data["collection_round"] = collection_round
        fields_added["collection_round"] = collection_round
    if campaign_revision and not data.get("campaign_revision"):
        data["campaign_revision"] = campaign_revision
        fields_added["campaign_revision"] = campaign_revision
    if backlog_job_id and not data.get("backlog_job_id"):
        data["backlog_job_id"] = backlog_job_id
        fields_added["backlog_job_id"] = backlog_job_id
    if not fields_added:
        return False
    from datetime import datetime, timezone

    prior_sha = hashlib.sha256(path.read_bytes()).hexdigest()
    attest: dict[str, Any] = {
        "patched_at": datetime.now(timezone.utc).isoformat(),
        "prior_manifest_sha256": prior_sha,
        "fields_added": fields_added,
        "source": "patch_run_manifest_fields",
    }
    history = data.get("manifest_patch_attestations")
    if not isinstance(history, list):
        history = []
    history.append(attest)
    data["manifest_patch_attestations"] = history[-20:]
    data["manifest_patched_at"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return True


def git_execution_identity(project_root: Path | None = None) -> dict[str, Any]:
    """Commit e sujeira da árvore no momento da execução."""
    import subprocess

    root = project_root or PROJECT_ROOT
    try:
        commit = (
            subprocess.check_output(
                ["git", "rev-parse", "HEAD"],
                cwd=root,
                text=True,
                stderr=subprocess.DEVNULL,
            )
            .strip()
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        commit = "unknown"
    dirty = False
    try:
        dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain"],
                cwd=root,
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        dirty = False
    return {"git_commit": commit, "git_dirty": dirty}


def resume_preflight_exit_code(
    run_root: Path,
    *,
    campaign_id: str,
    config_sha256: str,
    collection_round: str | None = None,
    campaign_revision: str | None = None,
) -> int | None:
    """None se OK; 4=config incompatível; 5=manifesto inválido/ausente com artefatos; 1=outros."""
    status, manifest = probe_run_manifest(run_root)
    if status == "corrupt":
        return 5
    if status == "missing_with_artifacts":
        return 5
    if status == "missing":
        return None
    assert manifest is not None
    if manifest.get("campaign_id") != campaign_id:
        return 1
    if manifest.get("config_sha256") != config_sha256:
        return 4
    if collection_round and manifest.get("collection_round") not in {None, collection_round}:
        return 1
    if campaign_revision and manifest.get("campaign_revision") not in {None, campaign_revision}:
        return 1
    return None


def assert_resume_compatible(
    run_root: Path,
    *,
    campaign_id: str,
    config_sha256: str,
    collection_round: str | None = None,
    campaign_revision: str | None = None,
) -> None:
    code = resume_preflight_exit_code(
        run_root,
        campaign_id=campaign_id,
        config_sha256=config_sha256,
        collection_round=collection_round,
        campaign_revision=campaign_revision,
    )
    if code is None:
        return
    if code == 4:
        raise SystemExit("run_manifest config_sha256 não confere com a configuração atual")
    if code == 5:
        st, _ = probe_run_manifest(run_root)
        raise SystemExit(f"run_manifest inválido ou ausente ({st}) com artefatos de run existentes")
    _, manifest = probe_run_manifest(run_root)
    cid = manifest.get("campaign_id") if manifest else None
    raise SystemExit(
        f"run_manifest campanha {cid!r} incompatível com {campaign_id!r}"
    )