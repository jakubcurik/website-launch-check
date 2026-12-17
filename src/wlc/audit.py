"""Orchestrace auditu: home → detekce → plán → moduly → doplnění z plánu → results.json."""

from __future__ import annotations

import importlib
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Optional

from . import checks, paths, probes, profiles
from .context import AuditContext
from .detect import detect
from .htmlutil import extract
from .http import Http, set_resolve
from .results import Result, r, save_results

SEV_ORDER = {"critical": 0, "optimal": 1, "nice": 2, "info": 3}


def normalize_url(url: str) -> str:
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    if url.count("/") < 3:
        url += "/"
    return url


def _run_module(ctx: AuditContext, module: str, func: str, label: str) -> list[Result]:
    t0 = time.monotonic()
    try:
        mod = importlib.import_module(f"wlc.{module}")
        res = getattr(mod, func)(ctx)
    except Exception as e:  # noqa: BLE001
        (ctx.run_dir / f"error-{module}.txt").write_text(traceback.format_exc(), encoding="utf-8")
        res = [r(f"wlc.{module}", "error", f"Modul {label} selhal: {type(e).__name__}: {str(e)[:160]}",
                 role="dev", severity="info", method="internal")]
    ctx.shared.setdefault("timing", {})[module] = round(time.monotonic() - t0, 1)
    return res


def manual_results(ctx: AuditContext, done: set[str]) -> list[Result]:
    out = []
    for cid, spec in ctx.plan.checks.items():
        if cid in done or spec.get("method") != "manual" or not ctx.enabled(cid):
            continue
        q = spec.get("question") or spec.get("title", cid)
        try:
            q = q.format(ga4_ids=", ".join(ctx.shared.get("ga4_ids", [])) or "(nezjištěno)")
        except (KeyError, IndexError, ValueError):
            pass
        out.append(r(cid, "manual", q))
    return out


def aggregate(results: list[Result], limit: int = 3) -> list[Result]:
    """Víc než `limit` nálezů se stejným ID sloučí do jednoho. Report pak není zahlcený."""
    groups: dict[str, list[Result]] = {}
    for x in results:
        if x.status in ("fail", "warn"):
            groups.setdefault(x.id, []).append(x)
    merged_ids = {k for k, v in groups.items() if len(v) > limit}
    out = [x for x in results if not (x.id in merged_ids and x.status in ("fail", "warn"))]
    for cid in merged_ids:
        items = groups[cid]
        sev_rank = {"critical": 0, "optimal": 1, "nice": 2, "info": 3, "": 4}
        items.sort(key=lambda x: (0 if x.status == "fail" else 1, sev_rank.get(x.severity, 4)))
        top = items[0]
        out.append(Result(
            id=cid, status=top.status, severity=top.severity, role=top.role, method=top.method,
            fix=top.fix, note=top.note, source=top.source,
            msg=f"{len(items)} nálezů. Nejzávažnější: {top.msg}",
            evidence=top.evidence,
            data={"items": [{"msg": x.msg, "evidence": x.evidence, "severity": x.severity} for x in items[:50]],
                  "count": len(items)}))
    return out


def finalize(ctx: AuditContext, results: list[Result]) -> list[Result]:
    results = aggregate(results)
    seen = set()
    for res in results:
        spec = ctx.plan.checks.get(res.id, {})
        res.role = res.role or spec.get("role", "dev")
        res.severity = res.severity or spec.get("severity", "optimal")
        res.method = res.method or spec.get("method", "")
        res.fix = res.fix or spec.get("fix", "")
        res.note = res.note or spec.get("note", "")
        if spec.get("expect") and res.status in ("fail", "warn", "manual"):
            res.data.setdefault("profile_expect", spec["expect"])
        res.source = res.source or spec.get("source", "generic")
        if "title" not in res.data and spec.get("title"):
            res.data["title"] = spec["title"]
        seen.add(res.id)
    for cid, spec in ctx.plan.checks.items():
        if cid not in seen and spec.get("skip") and ctx.phase in spec.get("phases", ["post"]):
            results.append(Result(id=cid, status="skip", msg=spec.get("reason") or "Profil kontrolu vypnul.",
                                  role=spec.get("role", "dev"), severity=spec.get("severity", "optimal"),
                                  method=spec.get("method", ""), source=spec.get("source", ""),
                                  data={"title": spec.get("title", cid)}))
    status_rank = {"fail": 0, "warn": 1, "error": 2, "manual": 3, "pass": 4, "skip": 5}
    results.sort(key=lambda x: (status_rank.get(x.status, 9), SEV_ORDER.get(x.severity, 9), x.role, x.id))
    return results


def run_audit(url: str, *, phase: str = "post", stage: str = "production", site_type: Optional[str] = None,
              platform: Optional[str] = None, org: Optional[str] = None, default_org: Optional[str] = None,
              cwd: Optional[Path] = None, options: Optional[dict] = None) -> tuple[Path, dict, list[Result]]:
    options = dict(options or {})
    url = normalize_url(url)
    if options.get("resolve"):
        set_resolve(options["resolve"])
    auth = tuple(options["auth"].split(":", 1)) if options.get("auth") else None
    http = Http(auth=auth)
    home = http.get(url, max_bytes=10_000_000)
    host = (home.final_url or url).split("/")[2]
    orgs = profiles.load_orgs()
    det = detect(home, http, orgs) if not platform else {"platform": platform, "confidence": "given",
                                                       "evidence": ["volba --platform"], "addons": [], "candidates": []}
    plat = platform or det["platform"]
    org_id, org_reason = profiles.choose_org(org, cwd or Path.cwd(), plat, orgs, default_org)
    if org_id is None:
        org_id = "obecne"
        org_reason += " Použita obecná organizace, zeptej se uživatele."
    stype = site_type or ("eshop" if det.get("addons") and "woocommerce" in det.get("addons", []) or plat == "shoptet"
                          else "web")
    ctx = AuditContext(url=url, phase=phase, stage=stage, site_type=stype, platform=plat,
                       addons=det.get("addons", []), org=org_id, http=http, options=options, home=home)
    ctx.page = extract(home.text or "", home.final_url or url)
    ctx.multilang = bool(ctx.page.hreflang)
    ctx.plan = profiles.build_plan(plat, stype, org_id, ctx.facts(), orgs=orgs)
    ctx.state_dir = paths.state_dir(host)
    ctx.run_dir = paths.new_run_dir(host, phase)
    if phase == "launch":
        ctx.options.setdefault("launch_only", True)

    results: list[Result] = []
    for fn in checks.ALL_CHECKS:
        try:
            results.extend(fn(ctx))
        except Exception as e:  # noqa: BLE001
            results.append(r(f"wlc.checks.{fn.__name__}", "error", f"{fn.__name__} selhal: {e}", role="dev", severity="info"))
    results.extend(probes.run_probes(ctx))
    if options.get("domain", phase in ("pre", "launch")):
        results.extend(_run_module(ctx, "domain", "run_domain", "doména a DNS"))
    if options.get("render", True):
        results.extend(_run_module(ctx, "render", "run_render", "render"))
    if options.get("crawl", phase in ("pre", "post")):
        if phase == "launch":
            ctx.options.setdefault("launch_quick", True)
        results.extend(_run_module(ctx, "crawl", "run_crawl", "procházení webu"))
    if options.get("psi", phase == "post"):
        results.extend(_run_module(ctx, "psi", "run_psi", "PageSpeed"))
    results.extend(manual_results(ctx, {x.id for x in results}))
    results = finalize(ctx, results)

    meta = {
        "url": url, "final_url": ctx.final_url, "host": ctx.host, "phase": phase, "stage": stage,
        "type": stype, "platform": plat, "detection": det, "addons": ctx.addons,
        "org": org_id, "org_reason": org_reason, "layers": ctx.plan.layers,
        "instructions": ctx.plan.instructions, "run_dir": str(ctx.run_dir), "state_dir": str(ctx.state_dir),
        "created": datetime.now().isoformat(timespec="seconds"), "geo": ctx.shared.get("geo"),
        "timing": ctx.shared.get("timing"), "ga4_ids": ctx.shared.get("ga4_ids"),
        "gtm_ids": ctx.shared.get("gtm_ids"), "multilang": ctx.multilang,
        "options": {k: v for k, v in options.items() if k not in ("auth",)},
    }
    save_results(ctx.run_dir / "results.json", meta, results)
    return ctx.run_dir, meta, results
