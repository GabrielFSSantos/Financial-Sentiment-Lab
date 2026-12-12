"""Compatibilidade de configuração por fonte entre fingerprints globais da campanha.

O ``config_sha256`` do run cobre o YAML de scrapers inteiro. Uma mudança restrita a
uma fonte não deve forçar run sucessor nas demais. Atestações versionadas registram
o par (fingerprint anterior → atual), as fontes alteradas e a prova do diff; sem
atestação aplicável, o comportamento conservador (run sucessor) permanece.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo

import yaml

from modules.scrapers import PROJECT_ROOT

ATTESTATIONS_PATH = (
    PROJECT_ROOT / "configs/campaigns/sabesp_expansao_2026/config_compat_attestations.json"
)
_SCHEMA = "config_compat_attestations_v1"


def scrapers_site_diff(old_text: str, new_text: str) -> dict[str, Any]:
    """Fontes cujo bloco em ``sites`` mudou e se algo fora de ``sites`` mudou."""
    old = yaml.safe_load(old_text) or {}
    new = yaml.safe_load(new_text) or {}
    old_sites = old.get("sites") or {}
    new_sites = new.get("sites") or {}
    changed = sorted(
        key
        for key in set(old_sites) | set(new_sites)
        if old_sites.get(key) != new_sites.get(key)
    )
    old_rest = {k: v for k, v in old.items() if k != "sites"}
    new_rest = {k: v for k, v in new.items() if k != "sites"}
    return {"changed_sites": changed, "non_site_sections_changed": old_rest != new_rest}


def load_attestations(path: Path | None = None) -> list[dict[str, Any]]:
    target = path or ATTESTATIONS_PATH
    if not target.is_file():
        return []
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    items = data.get("attestations") if isinstance(data, dict) else None
    return [a for a in (items or []) if isinstance(a, dict)]


def attested_compatible(
    prior_sha: str,
    current_sha: str,
    source: str,
    attestations: list[Mapping[str, Any]] | None = None,
) -> list[str] | None:
    """IDs da cadeia de atestações prior→current que não tocam ``source``; ``None`` se não houver."""
    if not prior_sha or not current_sha or prior_sha == current_sha:
        return None
    edges: dict[str, list[Mapping[str, Any]]] = {}
    for att in attestations if attestations is not None else load_attestations():
        if att.get("non_site_sections_changed"):
            continue
        if source in (att.get("changed_sites") or []):
            continue
        frm = str(att.get("from_config_sha256") or "")
        if frm:
            edges.setdefault(frm, []).append(att)
    frontier: list[tuple[str, list[str]]] = [(prior_sha, [])]
    visited = {prior_sha}
    while frontier:
        sha, chain = frontier.pop(0)
        for att in edges.get(sha, []):
            nxt = str(att.get("to_config_sha256") or "")
            ids = [*chain, str(att.get("attestation_id") or "")]
            if nxt == current_sha:
                return ids
            if nxt and nxt not in visited:
                visited.add(nxt)
                frontier.append((nxt, ids))
    return None


def build_attestation(
    *,
    attestation_id: str,
    from_config_sha256: str,
    to_config_sha256: str,
    old_text: str,
    new_text: str,
    scrapers_config: str,
    reason: str,
) -> dict[str, Any]:
    diff = scrapers_site_diff(old_text, new_text)
    return {
        "attestation_id": attestation_id,
        "from_config_sha256": from_config_sha256,
        "to_config_sha256": to_config_sha256,
        "scrapers_config": scrapers_config,
        "from_scrapers_yaml_sha256": hashlib.sha256(old_text.encode()).hexdigest(),
        "to_scrapers_yaml_sha256": hashlib.sha256(new_text.encode()).hexdigest(),
        "changed_sites": diff["changed_sites"],
        "non_site_sections_changed": diff["non_site_sections_changed"],
        "reason": reason,
        "created_at": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
    }


def append_attestation(att: Mapping[str, Any], path: Path | None = None) -> Path:
    target = path or ATTESTATIONS_PATH
    items = load_attestations(target)
    if any(a.get("attestation_id") == att.get("attestation_id") for a in items):
        raise SystemExit(f"atestação já registrada: {att.get('attestation_id')}")
    items.append(dict(att))
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(
        json.dumps({"schema_version": _SCHEMA, "attestations": items}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    tmp.replace(target)
    return target


def main() -> int:
    """Registra atestação comparando o YAML anterior (arquivo) com um YAML candidato."""
    from modules.scrapers.campaign.loader import campaign_fingerprint, load_campaign

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--campaign", default="configs/campaigns/sabesp_expansao_2026/campaign.yaml")
    parser.add_argument("--old-scrapers", required=True, help="YAML anterior (ex.: git show HEAD:…)")
    parser.add_argument("--new-scrapers", required=True, help="YAML candidato")
    parser.add_argument("--attestation-id", required=True)
    parser.add_argument("--reason", required=True)
    args = parser.parse_args()
    campaign = load_campaign(PROJECT_ROOT / args.campaign)
    scrapers_rel = str(campaign.run_defaults.get("scrapers_config", "configs/scrapers_expansion.yaml"))
    old_path, new_path = Path(args.old_scrapers), Path(args.new_scrapers)
    att = build_attestation(
        attestation_id=args.attestation_id,
        from_config_sha256=campaign_fingerprint(campaign=campaign, scrapers_config=old_path),
        to_config_sha256=campaign_fingerprint(campaign=campaign, scrapers_config=new_path),
        old_text=old_path.read_text(encoding="utf-8"),
        new_text=new_path.read_text(encoding="utf-8"),
        scrapers_config=scrapers_rel,
        reason=args.reason,
    )
    if att["non_site_sections_changed"]:
        raise SystemExit("seções fora de `sites` mudaram; atestação por fonte não se aplica")
    append_attestation(att)
    print(json.dumps(att, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
