"""Rozpoznání platformy a doplňků podle signálů z profilů."""

from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urljoin

from . import profiles
from .http import Http, Resp
from .htmlutil import extract


def _signal_hit(sig: dict, home: Resp, generator: str, http: Http, origin: str) -> Optional[str]:
    typ = sig.get("type", "html")
    pat = sig.get("match", "")
    try:
        rx = re.compile(pat, re.I | re.S) if pat else None
    except re.error:
        return None
    if typ == "header":
        name = (sig.get("name") or "").lower()
        val = home.headers.get(name)
        if val is None:
            return None
        if rx is None or rx.search(val):
            return f"hlavička {sig.get('name')}: {val[:80]}"
        return None
    if typ == "html":
        if rx and home.text:
            m = rx.search(home.text)
            if m:
                return f"HTML: {m.group(0)[:80]}"
        return None
    if typ == "meta_generator":
        if rx and generator and rx.search(generator):
            return f"meta generator: {generator[:80]}"
        return None
    if typ == "cookie":
        names = home.cookies + [c.split("=")[0].strip() for c in home.headers.get("set-cookie", "").split(",")]
        if rx and any(rx.search(n) for n in names if n):
            return f"cookie {pat}"
        return None
    if typ == "probe":
        url = urljoin(origin + "/", sig.get("url", "/"))
        resp = http.get(url, follow=sig.get("follow_redirects", True), max_bytes=200_000)
        want = sig.get("status")
        if want is not None:
            wanted = want if isinstance(want, list) else [want]
            if resp.status not in wanted:
                return None
        elif not resp.ok:
            return None
        if rx is not None:
            loc = resp.headers.get("location", "")
            if not (rx.search(resp.text or "") or rx.search(loc)):
                return None
        return f"{sig.get('url')} → {resp.status}"
    return None


def score_signals(signals: list, home: Resp, generator: str, http: Http, origin: str) -> tuple[int, list[str]]:
    total, evidence = 0, []
    for sig in signals or []:
        hit = _signal_hit(sig, home, generator, http, origin)
        if hit:
            total += int(sig.get("weight", 10))
            evidence.append(hit)
    return total, evidence


def detect(home: Resp, http: Http, orgs: Optional[dict] = None) -> dict:
    """Vrátí {"platform", "score", "confidence", "evidence", "candidates", "addons", "other"}."""
    from urllib.parse import urlparse

    u = urlparse(home.final_url or home.url)
    origin = f"{u.scheme}://{u.netloc}"
    page = extract(home.text or "", home.final_url or home.url)
    profs = profiles.load_profiles("platform", orgs)
    cands = []
    for pid, prof in profs.items():
        score, ev = score_signals(prof.meta.get("detect", []), home, page.generator, http, origin)
        if score:
            cands.append({"platform": pid, "score": score, "evidence": ev})
    cands.sort(key=lambda c: -c["score"])
    result = {"platform": "generic", "score": 0, "confidence": "none", "evidence": [], "candidates": cands,
              "addons": [], "other": None}
    if cands:
        top = cands[0]
        second = cands[1]["score"] if len(cands) > 1 else 0
        result.update(platform=top["platform"], score=top["score"], evidence=top["evidence"])
        if top["score"] >= 100 and top["score"] - second >= 30:
            result["confidence"] = "high"
        elif top["score"] >= 40:
            result["confidence"] = "medium"
        else:
            result["confidence"] = "low"
        if top["score"] - second < 30 and second:
            result["confidence"] = "medium" if top["score"] >= 40 else "low"
        prof = profs[top["platform"]]
        for addon, signals in (prof.meta.get("addons") or {}).items():
            s, ev = score_signals(signals, home, page.generator, http, origin)
            if s >= 50:
                result["addons"].append(addon)
        if result["confidence"] == "low":
            result["platform"] = "generic"
    if result["platform"] == "generic":
        fp = profiles.load_data("fingerprints.yaml")
        other = fp.get("other_platforms", {}) if isinstance(fp, dict) else {}
        best = None
        for oid, spec in (other or {}).items():
            s, ev = score_signals(spec.get("signals", []), home, page.generator, http, origin)
            if s and (best is None or s > best["score"]):
                best = {"id": oid, "name": spec.get("name", oid), "score": s, "evidence": ev}
        result["other"] = best
    return result
