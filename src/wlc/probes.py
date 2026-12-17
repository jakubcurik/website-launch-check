"""Kontroly navíc z profilů (probes). Jen GET a HEAD. Probes s kind: rendered vyhodnocuje render.py."""

from __future__ import annotations

import random
import re
import string
from urllib.parse import urljoin

from .context import AuditContext
from .results import Result, r


class _Missing(dict):
    def __missing__(self, key):
        raise KeyError(key)


def resolve_variables(ctx: AuditContext) -> dict:
    v = {
        "host": ctx.host,
        "origin": ctx.origin,
        "random": "wlc-" + "".join(random.choices(string.ascii_lowercase + string.digits, k=10)),
        "bare_host": ctx.host[4:] if ctx.host.startswith("www.") else ctx.host,
    }
    for name, spec in (ctx.plan.variables or {}).items():
        src = spec.get("from", "html")
        rx = spec.get("regex", "")
        text = ""
        if src == "html":
            text = ctx.home.text or ""
        elif src == "header":
            text = ctx.home.headers.get((spec.get("header") or "").lower(), "")
        elif src == "url":
            u = spec.get("url", "/")
            try:
                u = u.format_map(_Missing(v))
            except KeyError:
                continue
            text = ctx.http.get(urljoin(ctx.origin + "/", u), max_bytes=2_000_000).text or ""
        try:
            m = re.search(rx, text, re.I | re.S) if rx else None
        except re.error:
            m = None
        if m:
            v[name] = m.group(1) if m.groups() else m.group(0)
    v.update(ctx.options.get("variables") or {})
    ctx.variables = v
    return v


def _fmt(s: str, values: dict) -> str:
    try:
        return s.format_map(_Missing(values))
    except (KeyError, ValueError, IndexError):
        return s


def _eval_one(ctx: AuditContext, probe: dict, url: str, variables: dict) -> Result:
    pid = probe["id"]
    base = {"severity": probe.get("severity", ""), "role": probe.get("role", ""),
            "method": "probe", "fix": probe.get("fix", ""), "source": probe.get("source", "")}
    resp = ctx.http.get(url, follow=probe.get("follow_redirects", True), method=probe.get("method", "GET"),
                        max_bytes=probe.get("max_bytes", 2_000_000))
    vals = dict(variables, status=resp.status, url=url, match="")
    if resp.error and resp.status is None:
        return r(pid, "error", f"{url} nejde načíst. {resp.error[:120]}", url, **base)
    problems = []
    exp = probe.get("expect_status")
    if exp is not None:
        wanted = exp if isinstance(exp, list) else [exp]
        if resp.status not in wanted:
            problems.append(f"stav {resp.status}, očekáváno {', '.join(map(str, wanted))}")
    forb = probe.get("forbid_status")
    if forb is not None:
        bad = forb if isinstance(forb, list) else [forb]
        if resp.status in bad:
            problems.append(f"stav {resp.status}")
    body = resp.text or ""
    if probe.get("expect_regex"):
        if not re.search(_fmt(probe["expect_regex"], variables), body, re.I | re.M):
            problems.append("chybí očekávaný obsah")
    if probe.get("forbid_regex"):
        m = re.search(_fmt(probe["forbid_regex"], variables), body, re.I | re.M)
        if m:
            vals["match"] = m.group(0)[:120]
            problems.append(f"nalezeno „{vals['match']}“")
    for name, rx in (probe.get("expect_header") or {}).items():
        val = resp.headers.get(name.lower(), "")
        if not re.search(_fmt(rx, variables), val, re.I):
            problems.append(f"hlavička {name}: {val or 'chybí'}")
    for name, rx in (probe.get("forbid_header") or {}).items():
        val = resp.headers.get(name.lower(), "")
        if val and re.search(_fmt(rx, variables), val, re.I):
            vals["match"] = f"{name}: {val}"
            problems.append(f"hlavička {name}: {val}")
    msg_tpl = probe.get("msg") or f"Kontrola {pid} selhala."
    if problems:
        return r(pid, "fail", _fmt(msg_tpl, vals), f"{url}: " + "; ".join(problems), **base)
    ok_msg = probe.get("ok_msg") or f"V pořádku: {url} ({resp.status})."
    return r(pid, "pass", _fmt(ok_msg, vals), url, **base)


def run_probes(ctx: AuditContext) -> list[Result]:
    out: list[Result] = []
    variables = resolve_variables(ctx)
    for probe in ctx.plan.probes:
        if probe.get("kind", "http") != "http":
            continue
        pid = probe.get("id", "probe")
        phases = probe.get("phases")
        if phases and ctx.phase not in phases:
            continue
        if ctx.options.get("launch_only") and not probe.get("launch"):
            continue
        targets: list[str] = []
        fe = probe.get("for_each")
        if fe == "hreflang":
            targets = [u for _, u in (ctx.page.hreflang if ctx.page else [])]
        elif fe == "sitemap_children":
            targets = list(ctx.shared.get("sitemap_files", []))[1:] or list(ctx.shared.get("sitemap_files", []))
        else:
            raw = probe.get("url", "/")
            try:
                raw = raw.format_map(_Missing(variables))
            except KeyError as e:
                out.append(r(pid, "skip", f"Chybí proměnná {e} pro URL kontroly.", raw,
                             role=probe.get("role", ""), severity=probe.get("severity", ""), source=probe.get("source", "")))
                continue
            targets = [raw if raw.startswith("http") else urljoin(ctx.origin + "/", raw.lstrip("/"))]
        if not targets:
            out.append(r(pid, "skip", "Kontrola nemá co testovat (prázdný seznam URL).",
                         role=probe.get("role", ""), severity=probe.get("severity", ""), source=probe.get("source", "")))
            continue
        if fe and "{url}" in (probe.get("url") or ""):
            targets = [_fmt(probe["url"], dict(variables, url=t)) for t in targets]
        results = [_eval_one(ctx, probe, t, variables) for t in targets[:30]]
        fails = [x for x in results if x.status == "fail"]
        if len(results) == 1:
            out.append(results[0])
        elif fails:
            first = fails[0]
            first.msg = f"{first.msg} ({len(fails)} z {len(results)} URL)"
            first.data = {"failed": [x.evidence for x in fails[:10]]}
            out.append(first)
        else:
            res = results[0]
            res.msg = f"V pořádku pro {len(results)} URL."
            out.append(res)
    return out
