"""Vrstvy kontrol: katalog (generic) → platforma → typ webu → organizace → volby.

Profil platformy a typu je markdown s YAML hlavičkou (docs/spec/00-architektura.md).
Organizace je složka s org.yaml a org.md (orgs/<id>/ v pluginu nebo cesta z WLC_ORG_DIRS).
Organizace může přidat i vlastní profily platforem do orgs/<id>/profiles/.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

from . import paths

FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", re.S)


def read_md(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    m = FRONTMATTER_RE.match(text)
    if not m:
        return {}, text
    return yaml.safe_load(m.group(1)) or {}, m.group(2)


def load_catalog() -> dict[str, dict]:
    data = yaml.safe_load((paths.DATA_DIR / "catalog.yaml").read_text(encoding="utf-8")) or {}
    for cid, spec in data.items():
        spec.setdefault("phases", ["post"])
        spec.setdefault("source", "generic")
    return data


def load_data(name: str) -> Any:
    """Datové soubory obecné vrstvy: cmp.yaml, trackers.yaml, staging.yaml, fingerprints.yaml."""
    p = paths.DATA_DIR / name
    if not p.is_file():
        return {}
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


@dataclass
class Profile:
    id: str
    meta: dict
    body: str
    path: Path
    kind: str  # platform | type


@dataclass
class Org:
    id: str
    name: str
    meta: dict
    dir: Path

    @property
    def instructions_path(self) -> Optional[Path]:
        p = self.dir / "org.md"
        return p if p.is_file() else None


def load_orgs() -> dict[str, Org]:
    out: dict[str, Org] = {}
    for d in paths.org_dirs():
        meta = yaml.safe_load((d / "org.yaml").read_text(encoding="utf-8")) or {}
        oid = meta.get("id") or d.name
        out[oid] = Org(id=oid, name=meta.get("name", oid), meta=meta, dir=d)
    return out


def load_profiles(kind: str, orgs: Optional[dict[str, Org]] = None) -> dict[str, Profile]:
    """Profily platforem (kind=platform) nebo typů (kind=type). Organizace mohou přidat platformy."""
    sub = "platforms" if kind == "platform" else "types"
    dirs = [paths.PROFILES_DIR / sub]
    if kind == "platform":
        for org in (orgs if orgs is not None else load_orgs()).values():
            dirs.append(org.dir / "profiles")
    out: dict[str, Profile] = {}
    for d in dirs:
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.md")):
            meta, body = read_md(f)
            pid = meta.get("id") or f.stem
            out[pid] = Profile(id=pid, meta=meta, body=body, path=f, kind=kind)
    return out


def _cond_ok(when: Optional[dict], facts: dict) -> bool:
    """Podmínka when: {type: eshop, stage: production, addon: woocommerce, phase: post, multilang: true}."""
    if not when:
        return True
    for k, v in when.items():
        if k == "addon":
            wanted = v if isinstance(v, list) else [v]
            if not set(wanted) & set(facts.get("addons", [])):
                return False
            continue
        if k == "not_addon":
            unwanted = v if isinstance(v, list) else [v]
            if set(unwanted) & set(facts.get("addons", [])):
                return False
            continue
        have = facts.get(k)
        wanted = v if isinstance(v, list) else [v]
        if have not in wanted:
            return False
    return True


@dataclass
class Plan:
    """Výsledné nastavení kontrol po složení vrstev."""

    checks: dict[str, dict] = field(default_factory=dict)  # id -> spec (role, severity, method, skip, fix, note, expect…)
    probes: list[dict] = field(default_factory=list)
    consent: dict = field(default_factory=dict)
    variables: dict = field(default_factory=dict)
    markers: dict = field(default_factory=dict)
    crawl: dict = field(default_factory=dict)
    staging_patterns: list[str] = field(default_factory=list)
    signature: dict = field(default_factory=dict)
    layers: list[str] = field(default_factory=list)
    instructions: list[str] = field(default_factory=list)  # cesty k textům pro Clauda (profil, org.md)


def _apply_layer(plan: Plan, meta: dict, source: str, facts: dict) -> None:
    for cid, ov in (meta.get("overrides") or {}).items():
        ov = dict(ov or {})
        if not _cond_ok(ov.pop("when", None), facts):
            continue
        base = plan.checks.setdefault(cid, {"role": "dev", "severity": "optimal", "method": "static",
                                            "phases": ["post"], "title": cid, "source": source})
        notes = [base.get("note")] if base.get("note") else []
        if ov.get("note"):
            notes.append(ov["note"])
        base.update(ov)
        if notes:
            base["note"] = " ".join(notes)
        base["source"] = source
    for cid, fix in (meta.get("fixes") or {}).items():
        if cid in plan.checks:
            plan.checks[cid]["fix"] = fix
            plan.checks[cid].setdefault("fix_source", source)
    for p in meta.get("probes") or []:
        p = dict(p)
        if not _cond_ok(p.get("when"), facts):
            continue
        p["source"] = source
        plan.probes = [x for x in plan.probes if x.get("id") != p.get("id")] + [p]
    for key in ("consent", "markers", "crawl", "signature"):
        val = meta.get(key)
        if isinstance(val, dict):
            target = getattr(plan, key)
            for k, v in val.items():
                if isinstance(v, list) and isinstance(target.get(k), list):
                    target[k] = target[k] + [x for x in v if x not in target[k]]
                else:
                    target[k] = v
    plan.variables.update(meta.get("variables") or {})
    plan.staging_patterns += [x for x in (meta.get("staging_patterns") or []) if x not in plan.staging_patterns]
    plan.layers.append(source)


def build_plan(platform: str, site_type: str, org_id: str, facts: dict,
               profiles: Optional[dict] = None, types: Optional[dict] = None,
               orgs: Optional[dict] = None) -> Plan:
    orgs = orgs if orgs is not None else load_orgs()
    profiles = profiles if profiles is not None else load_profiles("platform", orgs)
    types = types if types is not None else load_profiles("type")
    plan = Plan(checks=copy.deepcopy(load_catalog()))
    plan.layers.append("generic")
    staging = load_data("staging.yaml")
    plan.staging_patterns = list(staging.get("patterns", [])) if isinstance(staging, dict) else []
    # Platforma (s dědičností extends)
    chain = []
    cur = profiles.get(platform)
    while cur is not None and cur.id not in [c.id for c in chain]:
        chain.insert(0, cur)
        parent = cur.meta.get("extends")
        cur = profiles.get(parent) if parent and parent != "generic" else None
    for prof in chain:
        _apply_layer(plan, prof.meta, prof.id, facts)
        plan.instructions.append(str(prof.path))
    if site_type in types:
        _apply_layer(plan, types[site_type].meta, f"type:{site_type}", facts)
        plan.instructions.append(str(types[site_type].path))
    org = orgs.get(org_id)
    if org is not None:
        _apply_layer(plan, org.meta, f"org:{org.id}", facts)
        if org.instructions_path:
            plan.instructions.append(str(org.instructions_path))
    # Podmínky z katalogu
    for cid, spec in plan.checks.items():
        if not _cond_ok(spec.get("when"), facts):
            spec["skip"] = True
            spec.setdefault("reason", f"podmínka {spec.get('when')} neplatí")
        if spec.get("requires") == "signature" and not plan.signature:
            spec["skip"] = True
            spec.setdefault("reason", "organizace nemá pravidlo podpisu v patičce")
    return plan


def choose_org(explicit: Optional[str], cwd: Path, platform: str, orgs: dict[str, Org],
               default: Optional[str] = None) -> tuple[Optional[str], str]:
    """Vybere organizaci. Vrátí (id, důvod). None = je potřeba se zeptat.

    Pořadí: volba --org → složka (org.yaml detect.paths) → platforma (detect.platforms)
    → výchozí z nastavení pluginu → jediná nainstalovaná organizace kromě 'obecne' → 'obecne'.
    """
    if explicit:
        return explicit, "volba --org"
    cwd_s = str(cwd).replace("\\", "/").lower()
    by_path = [o.id for o in orgs.values()
               if any(re.search(p, cwd_s, re.I) for p in (o.meta.get("detect", {}) or {}).get("paths", []))]
    if len(by_path) == 1:
        return by_path[0], f"pracovní složka odpovídá organizaci {by_path[0]}"
    by_platform = [o.id for o in orgs.values()
                   if platform in ((o.meta.get("detect", {}) or {}).get("platforms", []))]
    if len(by_platform) == 1:
        return by_platform[0], f"platforma {platform} patří organizaci {by_platform[0]}"
    if default and default in orgs:
        return default, "výchozí organizace z nastavení pluginu"
    named = [o for o in orgs if o != "obecne"]
    if len(named) == 1:
        return named[0], "jediná nainstalovaná organizace"
    if len(named) > 1:
        return None, f"víc organizací ({', '.join(named)}), složka ani platforma nerozhodly"
    return "obecne", "žádná organizace není nainstalovaná"
