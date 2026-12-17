"""Cesty: kořen pluginu, data balíčku, složky organizací, stav projektu."""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
DATA_DIR = PACKAGE_DIR / "data"
PROFILES_DIR = DATA_DIR / "profiles"


def plugin_root() -> Path:
    """Kořen pluginu. Balíček leží v <root>/src/wlc."""
    env = os.environ.get("CLAUDE_PLUGIN_ROOT")
    if env:
        return Path(env)
    return PACKAGE_DIR.parent.parent


def org_dirs() -> list[Path]:
    """Složky organizací: <plugin>/orgs/* a cesty z WLC_ORG_DIRS (oddělené os.pathsep).

    Každá složka organizace obsahuje org.yaml. Externí cesta může ukazovat
    přímo na složku organizace, nebo na složku, která organizace obsahuje.
    """
    candidates: list[Path] = []
    base = plugin_root() / "orgs"
    if base.is_dir():
        candidates.extend(sorted(p for p in base.iterdir() if p.is_dir()))
    extra = os.environ.get("WLC_ORG_DIRS", "")
    for raw in [x for x in extra.split(os.pathsep) if x.strip()]:
        p = Path(raw.strip()).expanduser()
        if (p / "org.yaml").is_file():
            candidates.append(p)
        elif p.is_dir():
            candidates.extend(sorted(c for c in p.iterdir() if (c / "org.yaml").is_file()))
    seen: set[Path] = set()
    out = []
    for c in candidates:
        if (c / "org.yaml").is_file() and c.resolve() not in seen:
            seen.add(c.resolve())
            out.append(c)
    return out


def cache_root() -> Path:
    root = os.environ.get("WLC_CACHE_DIR")
    return Path(root).expanduser() if root else Path.home() / ".cache" / "website-launch-check"


def slug_domain(host: str) -> str:
    host = host.lower().strip()
    host = re.sub(r"^https?://", "", host).split("/")[0]
    if host.startswith("www."):
        host = host[4:]
    return re.sub(r"[^a-z0-9.-]", "_", host)


def state_dir(host: str) -> Path:
    d = cache_root() / slug_domain(host)
    d.mkdir(parents=True, exist_ok=True)
    return d


def new_run_dir(host: str, phase: str) -> Path:
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    d = state_dir(host) / "runs" / f"{stamp}_{phase}"
    d.mkdir(parents=True, exist_ok=True)
    return d
