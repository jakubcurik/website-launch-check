"""Příkazová řádka: wlc doctor | detect | audit | inventory | report | state."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from . import __version__, paths, profiles


def _out(obj) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


def cmd_doctor(args) -> int:
    report = {"version": __version__, "python": sys.version.split()[0], "checks": {}}
    ok = True
    for mod in ("requests", "lxml", "yaml", "dns", "PIL", "playwright", "scrapling"):
        try:
            __import__(mod)
            report["checks"][mod] = "ok"
        except Exception as e:  # noqa: BLE001
            report["checks"][mod] = f"chybí: {e}"
            ok = False
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch()
            b.close()
        report["checks"]["chromium"] = "ok"
    except Exception as e:  # noqa: BLE001
        report["checks"]["chromium"] = f"chybí: {str(e)[:120]}"
        if args.fix:
            subprocess.run([sys.executable, "-m", "playwright", "install", "chromium", "--only-shell"], check=False)
            report["checks"]["chromium"] = "nainstalováno, spusť doctor znovu"
        ok = False
    report["checks"]["psi_api_key"] = "ok" if os.environ.get("GOOGLE_PSI_API_KEY") else "chybí (PSI poběží s nízkým limitem)"
    report["orgs"] = {k: str(v.dir) for k, v in profiles.load_orgs().items()}
    report["platforms"] = sorted(profiles.load_profiles("platform").keys())
    report["cache"] = str(paths.cache_root())
    report["ok"] = ok
    _out(report)
    return 0 if ok else 1


def cmd_detect(args) -> int:
    from .audit import normalize_url
    from .detect import detect
    from .http import Http
    http = Http()
    home = http.get(normalize_url(args.url))
    res = detect(home, http)
    orgs = profiles.load_orgs()
    org_id, reason = profiles.choose_org(args.org, Path.cwd(), res["platform"], orgs, os.environ.get("WLC_DEFAULT_ORG"))
    res.update(final_url=home.final_url, status=home.status, org=org_id, org_reason=reason)
    _out(res)
    return 0


def cmd_audit(args) -> int:
    from .audit import run_audit
    opts = {
        "render": not args.no_render, "psi": args.psi, "crawl": args.crawl, "domain": args.domain,
        "crawl_max": args.crawl_max, "crawl_full": args.full, "concurrency": args.concurrency,
        "auth": args.auth, "staging_url": args.staging_url, "target_ip": args.target_ip,
        "target_cname": args.target_cname, "ca": args.ca,
        "product_url": args.product_url, "old_domains": args.old_domain or [],
        "render_pages": args.page or None,
    }
    if args.resolve:
        host, ip = args.resolve.split(":", 1)
        opts["resolve"] = {host: ip}
    opts = {k: v for k, v in opts.items() if v is not None}
    run_dir, meta, results = run_audit(
        args.url, phase=args.phase, stage=args.stage, site_type=args.type, platform=args.platform,
        org=args.org, default_org=os.environ.get("WLC_DEFAULT_ORG"), options=opts)
    summary = {
        "run_dir": str(run_dir), "results": str(run_dir / "results.json"),
        "platform": meta["platform"], "confidence": meta["detection"].get("confidence"),
        "org": meta["org"], "org_reason": meta["org_reason"], "type": meta["type"],
        "instructions": meta["instructions"],
        "counts": {s: sum(1 for x in results if x.status == s) for s in ("fail", "warn", "manual", "error", "pass", "skip")},
        "critical": [f"{x.id}: {x.msg}" for x in results if x.status in ("fail", "warn") and x.severity == "critical"][:15],
        "errors": [f"{x.id}: {x.msg}" for x in results if x.status == "error"][:10],
    }
    _out(summary)
    return 0


def cmd_inventory(args) -> int:
    from .audit import normalize_url
    from .context import AuditContext
    from .http import Http
    from . import crawl
    url = normalize_url(args.url)
    http = Http()
    home = http.get(url)
    ctx = AuditContext(url=url, phase="pre", http=http, home=home)
    target = args.for_domain or (home.final_url or url).split("/")[2]
    ctx.state_dir = paths.state_dir(target)
    ctx.run_dir = paths.new_run_dir(target, "inventory")
    urls = crawl.inventory(url, ctx, max_pages=args.max)
    _out({"count": len(urls), "file": str(ctx.state_dir / "old-urls.json")})
    return 0


def cmd_report(args) -> int:
    from .report import build
    path = Path(args.results)
    text = build(path)
    out = Path(args.out) if args.out else path.parent / "report-draft.md"
    out.write_text(text, encoding="utf-8")
    _out({"draft": str(out)})
    return 0


def cmd_state(args) -> int:
    d = paths.state_dir(args.domain)
    runs = sorted((d / "runs").glob("*")) if (d / "runs").is_dir() else []
    _out({"state_dir": str(d), "files": sorted(p.name for p in d.iterdir()),
          "runs": [p.name for p in runs[-10:]]})
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="wlc", description="Kontrola spuštění webu")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("doctor", help="ověří instalaci")
    p.add_argument("--fix", action="store_true", help="doinstaluje Chromium")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("detect", help="rozpozná platformu a organizaci")
    p.add_argument("url")
    p.add_argument("--org")
    p.set_defaults(func=cmd_detect)

    p = sub.add_parser("audit", help="spustí audit")
    p.add_argument("url")
    p.add_argument("--phase", choices=["pre", "launch", "post"], default="post")
    p.add_argument("--stage", choices=["production", "staging"], default="production")
    p.add_argument("--type", choices=["web", "eshop"])
    p.add_argument("--platform")
    p.add_argument("--org")
    p.add_argument("--no-render", action="store_true")
    p.add_argument("--psi", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--crawl", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--domain", action=argparse.BooleanOptionalAction, default=None)
    p.add_argument("--crawl-max", type=int)
    p.add_argument("--full", action="store_true", help="procházet celý web (strop 20 000 stránek)")
    p.add_argument("--concurrency", type=int)
    p.add_argument("--auth", help="user:heslo pro staging za HTTP Basic")
    p.add_argument("--staging-url")
    p.add_argument("--target-ip", help="IP cílového serveru (víc oddělených čárkou)")
    p.add_argument("--target-cname", help="cílový CNAME pro www")
    p.add_argument("--ca", help="certifikační autorita cílového serveru pro kontrolu CAA (výchozí letsencrypt.org)")
    p.add_argument("--resolve", help="host:ip, test cílového serveru před přepnutím DNS")
    p.add_argument("--product-url")
    p.add_argument("--old-domain", action="append")
    p.add_argument("--page", action="append", help="další stránka pro render")
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("inventory", help="inventář URL starého webu pro mapu 301")
    p.add_argument("url")
    p.add_argument("--for-domain", help="doména nového webu (kam uložit stav)")
    p.add_argument("--max", type=int, default=20000)
    p.set_defaults(func=cmd_inventory)

    p = sub.add_parser("report", help="koncept reportu z results.json")
    p.add_argument("results")
    p.add_argument("--out")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("state", help="stav projektu (složka, běhy)")
    p.add_argument("domain")
    p.set_defaults(func=cmd_state)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
