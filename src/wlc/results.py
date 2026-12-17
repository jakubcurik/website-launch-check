"""Model výsledku kontroly. Všechny moduly vrací seznam Result."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SEVERITIES = ("critical", "optimal", "nice", "info")
STATUSES = ("pass", "fail", "warn", "skip", "manual", "error")
ROLES = ("dev", "seo", "analytics", "eshop", "pm")


@dataclass
class Result:
    """Výsledek jedné kontroly.

    id: ID z katalogu (seo.robots_blocks_all) nebo z profilu (wp.discourage_search).
    status: pass | fail | warn | skip | manual | error.
      - fail/warn: nález. warn = slabší nález nebo nejistý výsledek.
      - skip: kontrola se nespustila (profil ji vypnul, chybí podmínka). msg = důvod.
      - manual: automat ji neověří, msg = otázka pro člověka.
      - error: kontrola selhala technicky (timeout, chyba sítě). Nejde do nálezů.
    severity/role/method: když je prázdné, doplní je katalog nebo profil v audit.finalize().
    evidence: krátký důkaz (řádek, hodnota, URL). data: strojová data pro report.
    """

    id: str
    status: str
    msg: str = ""
    evidence: Any = ""
    severity: str = ""
    role: str = ""
    method: str = ""
    fix: str = ""
    note: str = ""
    source: str = ""
    data: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def r(id: str, status: str, msg: str = "", evidence: Any = "", **kw) -> Result:
    """Zkratka pro vytvoření výsledku."""
    return Result(id=id, status=status, msg=msg, evidence=evidence, **kw)


def save_results(path: Path, meta: dict, results: list[Result]) -> None:
    payload = {"meta": meta, "results": [x.to_dict() for x in results]}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def load_results(path: Path) -> tuple[dict, list[Result]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload.get("meta", {}), [Result(**x) for x in payload.get("results", [])]
