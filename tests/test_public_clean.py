"""Veřejná část repozitáře nesmí obsahovat údaje konkrétních organizací.

Zakázané výrazy se čtou z proměnné WLC_FORBIDDEN (oddělené čárkou) a ze souboru
tests/forbidden.local.txt (není v gitu). Fork organizace tak může test spustit
se svými výrazy a upstream neobsahuje žádné názvy firem.
Složka orgs/ (kromě orgs/obecne) se nekontroluje, patří forkům.
"""

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache", "node_modules", ".cache"}
TEXT_EXT = {".py", ".md", ".yaml", ".yml", ".json", ".toml", ".txt", ".csv", ".html"}


def _terms() -> list[str]:
    terms = [t.strip() for t in os.environ.get("WLC_FORBIDDEN", "").split(",") if t.strip()]
    local = ROOT / "tests" / "forbidden.local.txt"
    if local.is_file():
        terms += [t.strip() for t in local.read_text(encoding="utf-8").splitlines() if t.strip() and not t.startswith("#")]
    return terms


def _files():
    for p in ROOT.rglob("*"):
        if not p.is_file() or p.suffix not in TEXT_EXT:
            continue
        rel = p.relative_to(ROOT)
        parts = rel.parts
        if set(parts) & SKIP_DIRS:
            continue
        if parts[0] == "orgs" and len(parts) > 1 and parts[1] != "obecne":
            continue
        if rel.name in ("forbidden.local.txt", "test_public_clean.py", "uv.lock"):
            continue
        yield p, rel


def test_no_forbidden_terms():
    terms = _terms()
    if not terms:
        return
    rx = re.compile("|".join(re.escape(t) for t in terms), re.I)
    hits = []
    for p, rel in _files():
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            m = rx.search(line)
            if m:
                hits.append(f"{rel}:{i}: {m.group(0)}")
    assert not hits, "Zakázané výrazy ve veřejné části:\n" + "\n".join(hits[:50])
