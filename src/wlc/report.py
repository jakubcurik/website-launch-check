"""Koncept markdown reportu z results.json. Claude ho doplní o komentář a screenshoty."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from .results import Result, load_results

ROLE_NAMES = {"dev": "Vývoj", "seo": "SEO", "analytics": "Analytika", "eshop": "E-shop", "pm": "Projektové řízení"}
SEV_ICON = {"critical": "🔴", "optimal": "🟡", "nice": "🔵", "info": "ℹ️"}
STATUS_ICON = {"fail": "❌", "warn": "⚠️", "pass": "✅", "manual": "❓", "skip": "➖", "error": "🛑"}
PHASE_NAMES = {"pre": "příprava", "launch": "den spuštění", "post": "po spuštění"}


def _line(x: Result) -> str:
    title = x.data.get("title", x.id)
    s = f"- {STATUS_ICON.get(x.status, '')} {SEV_ICON.get(x.severity, '')} **{title}** (`{x.id}`): {x.msg}"
    if x.evidence and x.status in ("fail", "warn"):
        ev = x.evidence if isinstance(x.evidence, str) else ", ".join(map(str, x.evidence))[:300]
        s += f" Důkaz: `{ev[:300]}`"
    for item in (x.data.get("items") or [])[1:8]:
        s += f"\n  - {item.get('msg', '')}"
    if x.data.get("count", 0) > 8:
        s += f"\n  - … a dalších {x.data['count'] - 8}. Celý seznam je v `results.json` a `links.csv`."
    if x.fix and x.status in ("fail", "warn"):
        s += f"\n  - Oprava: {x.fix}"
    return s


def build(results_path: Path) -> str:
    meta, results = load_results(results_path)
    by_role: dict[str, list[Result]] = defaultdict(list)
    for x in results:
        if x.status != "skip":
            by_role[x.role or "dev"].append(x)
    count = lambda st, sev=None: sum(1 for x in results if x.status == st and (sev is None or x.severity == sev))  # noqa: E731
    lines = [
        f"# Kontrola spuštění: {meta.get('host')}",
        "",
        f"- Datum: {meta.get('created', '')[:10]}",
        f"- Fáze: {PHASE_NAMES.get(meta.get('phase'), meta.get('phase'))}, prostředí: {meta.get('stage')}",
        f"- Platforma: {meta.get('platform')} ({meta.get('detection', {}).get('confidence', '')}), typ: {meta.get('type')}"
        + (f", doplňky: {', '.join(meta.get('addons') or [])}" if meta.get('addons') else ""),
        f"- Organizace: {meta.get('org')} ({meta.get('org_reason', '')})",
        f"- Vrstvy: {' → '.join(meta.get('layers', []))}",
        "",
        "## Souhrn",
        "",
        "| Role | 🔴 kritické | 🟡 k řešení | ❓ ověřit ručně | ✅ v pořádku |",
        "| :-- | --: | --: | --: | --: |",
    ]
    for role in ("dev", "seo", "analytics", "eshop", "pm"):
        rs = by_role.get(role, [])
        if not rs:
            continue
        crit = sum(1 for x in rs if x.status in ("fail", "warn") and x.severity == "critical")
        opt = sum(1 for x in rs if x.status in ("fail", "warn") and x.severity != "critical")
        man = sum(1 for x in rs if x.status == "manual")
        ok = sum(1 for x in rs if x.status == "pass")
        lines.append(f"| {ROLE_NAMES[role]} | {crit} | {opt} | {man} | {ok} |")
    lines += ["", "<!-- CLAUDE: sem doplň 3 nejdůležitější kroky: kdo, co, kde -->", ""]
    for role in ("dev", "seo", "analytics", "eshop", "pm"):
        rs = by_role.get(role, [])
        if not rs:
            continue
        lines += [f"## {ROLE_NAMES[role]}", ""]
        findings = [x for x in rs if x.status in ("fail", "warn")]
        manual = [x for x in rs if x.status == "manual"]
        errors = [x for x in rs if x.status == "error"]
        passed = [x for x in rs if x.status == "pass"]
        if findings:
            lines += ["### Nálezy", ""] + [_line(x) for x in findings] + [""]
        if manual:
            lines += ["### Ověř ručně", ""] + [f"- ❓ {x.msg} (`{x.id}`)" for x in manual] + [""]
        if errors:
            lines += ["### Nepodařilo se ověřit", ""] + [f"- 🛑 {x.msg} (`{x.id}`)" for x in errors] + [""]
        if passed:
            lines += ["### V pořádku", "", ", ".join(x.data.get("title", x.id) for x in passed) + ".", ""]
    skipped = [x for x in results if x.status == "skip"]
    if skipped:
        lines += ["## Nepoužité kontroly", ""] + [f"- `{x.id}`: {x.msg}" for x in skipped[:60]] + [""]
    lines += [f"Data běhu: `{meta.get('run_dir')}`", ""]
    return "\n".join(lines)
