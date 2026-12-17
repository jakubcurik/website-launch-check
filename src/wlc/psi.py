"""PageSpeed Insights v5: Core Web Vitals na mobilu (kontrola) a na desktopu (data pro report).

Klíč API je volitelný: proměnná prostředí GOOGLE_PSI_API_KEY. Bez klíče má API nízký limit.
Laboratorní data (Lighthouse) dávají LCP, CLS, TBT a skóre. Data z terénu (CrUX) dávají
75. percentil LCP, CLS a INP. INP existuje jen v datech CrUX.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Optional

import requests

from .context import AuditContext
from .results import Result, r

PSI_ENDPOINT = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
TIMEOUT = 90
KEY_ENV = "GOOGLE_PSI_API_KEY"
CHECK_ID = "seo.cwv_mobile"

# Hranice Core Web Vitals: (dobré do, špatné nad)
LIMITS = {"lcp_ms": (2500, 4000), "cls": (0.1, 0.25), "inp_ms": (200, 500)}

FIELD_KEYS = {
    "lcp_ms": "LARGEST_CONTENTFUL_PAINT_MS",
    "cls": "CUMULATIVE_LAYOUT_SHIFT_SCORE",
    "inp_ms": "INTERACTION_TO_NEXT_PAINT",
}


def fetch_psi(url: str, strategy: str, key: Optional[str]) -> tuple[Optional[int], Optional[dict], str]:
    """Zavolá PSI. Vrátí (HTTP status, JSON, chyba sítě)."""
    params = {"url": url, "strategy": strategy, "category": "performance"}
    if key:
        params["key"] = key
    try:
        resp = requests.get(PSI_ENDPOINT, params=params, timeout=TIMEOUT)
    except requests.Timeout:
        return None, None, f"PageSpeed API neodpovědělo do {TIMEOUT} s."
    except requests.RequestException as e:
        return None, None, f"PageSpeed API je nedostupné: {type(e).__name__}."
    try:
        data = resp.json()
    except ValueError:
        data = None
    return resp.status_code, data, ""


def _num(v: Any) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def parse_psi(data: dict) -> dict:
    """Vytáhne laboratorní a terénní metriky. Chybějící hodnota je None, nikdy 0."""
    lab: dict[str, Any] = {}
    lr = data.get("lighthouseResult") or {}
    audits = lr.get("audits") or {}
    perf = (lr.get("categories") or {}).get("performance") or {}
    lab["score"] = _num(perf.get("score"))
    lab["lcp_ms"] = _num((audits.get("largest-contentful-paint") or {}).get("numericValue"))
    lab["cls"] = _num((audits.get("cumulative-layout-shift") or {}).get("numericValue"))
    lab["tbt_ms"] = _num((audits.get("total-blocking-time") or {}).get("numericValue"))
    lab["fcp_ms"] = _num((audits.get("first-contentful-paint") or {}).get("numericValue"))
    lab["available"] = bool(audits)

    field: dict[str, Any] = {"source": None, "category": None}
    le = data.get("loadingExperience") or {}
    metrics = le.get("metrics") or {}
    source = "origin" if le.get("origin_fallback") else "url"
    if not metrics:
        ole = data.get("originLoadingExperience") or {}
        metrics = ole.get("metrics") or {}
        source = "origin"
        le = ole
    for key, api_key in FIELD_KEYS.items():
        m = metrics.get(api_key) or {}
        p = _num(m.get("percentile"))
        if p is not None and key == "cls":
            p = p / 100  # CrUX uvádí CLS × 100
        field[key] = p
    if metrics:
        field["source"] = source
        field["category"] = le.get("overall_category")
    field["available"] = bool(metrics)
    return {"lab": lab, "field": field,
            "final_url": lr.get("finalDisplayedUrl") or lr.get("finalUrl") or data.get("id")}


def _api_error(status: Optional[int], data: Optional[dict], net_err: str, has_key: bool) -> str:
    if net_err:
        return net_err
    err = (data or {}).get("error") or {}
    message = str(err.get("message") or "")
    reasons = " ".join(str(e.get("reason", "")) for e in err.get("errors") or [])
    blob = f"{message} {reasons} {err.get('status', '')}".lower()
    if status == 429 or "quota" in blob or "ratelimit" in blob:
        if has_key:
            return (f"Klíč v {KEY_ENV} vyčerpal kvótu PageSpeed API. "
                    "Zkus to později, nebo zvyš kvótu v Google Cloud.")
        return (f"PageSpeed API odmítlo dotaz (HTTP {status}). Bez klíče je limit nízký. "
                f"Nastav klíč do proměnné {KEY_ENV}.")
    if "api key not valid" in blob or "api_key_invalid" in blob:
        return f"Klíč v {KEY_ENV} je neplatný. Zkontroluj ho v Google Cloud Console."
    if status == 403 and ("disabled" in blob or "has not been used" in blob or "permission" in blob):
        return f"Klíč v {KEY_ENV} nemá povolené PageSpeed Insights API. Zapni ho v Google Cloud Console."
    short = message.strip().splitlines()[0][:160] if message.strip() else ""
    return f"PageSpeed API vrátilo HTTP {status}." + (f" Zpráva: {short}" if short else "")


def _run_strategy(url: str, strategy: str, key: Optional[str]) -> dict:
    status, data, net_err = fetch_psi(url, strategy, key)
    if net_err or status != 200 or not isinstance(data, dict):
        return {"error": _api_error(status, data, net_err, bool(key)), "status": status}
    return parse_psi(data)


def _fmt_ms_s(ms: float) -> str:
    return f"{ms / 1000:.1f}".replace(".", ",") + " s"


def _fmt(key: str, v: float) -> str:
    if key == "lcp_ms":
        return _fmt_ms_s(v)
    if key == "cls":
        return f"{v:.2f}".replace(".", ",")
    return f"{int(round(v))} ms"


NAMES = {"lcp_ms": "LCP", "cls": "CLS", "inp_ms": "INP"}


def evaluate(parsed: dict) -> tuple[str, str, dict]:
    """Vyhodnotí mobil. Vrátí (status, msg, hodnoty)."""
    lab, field = parsed["lab"], parsed["field"]
    values: dict[str, tuple[float, str]] = {}
    for key in ("lcp_ms", "cls"):
        if field.get(key) is not None:
            values[key] = (field[key], "CrUX")
        elif lab.get(key) is not None:
            values[key] = (lab[key], "lab")
    if field.get("inp_ms") is not None:
        values["inp_ms"] = (field["inp_ms"], "CrUX")
    if not values:
        return "error", "PageSpeed nevrátil žádné měření.", {}

    parts = [f"{NAMES[k]} {_fmt(k, v)}" for k, (v, _src) in values.items()]
    msg = "Mobil: " + ", ".join(parts) + "."
    if lab.get("score") is not None:
        msg += f" Skóre {int(round(lab['score'] * 100))}."
    over, poor = [], False
    for k, (v, _src) in values.items():
        good, bad = LIMITS[k]
        if v > good:
            over.append(f"{NAMES[k]} je nad limitem {_fmt(k, good)}.")
            poor = poor or v > bad
    msg += " " + " ".join(over) if over else ""
    if not field.get("available"):
        msg += " Data CrUX chybí. LCP a CLS jsou z laboratorního testu. INP bez dat CrUX nejde změřit."
    else:
        if field.get("source") == "origin":
            msg += " Data CrUX jsou za celou doménu."
        if field.get("inp_ms") is None:
            msg += " INP v datech CrUX chybí."
    status = "fail" if poor else ("warn" if over else "pass")
    return status, msg.strip(), {k: {"value": v, "source": s} for k, (v, s) in values.items()}


def run_psi(ctx: AuditContext) -> list[Result]:
    if not ctx.enabled(CHECK_ID):
        return []
    if ctx.options.get("psi") is False:
        return [r(CHECK_ID, "skip", "Test PageSpeed je vypnutý volbou CLI.")]
    url = ctx.final_url
    key = os.environ.get(KEY_ENV) or None
    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_m = pool.submit(_run_strategy, url, "mobile", key)
        fut_d = pool.submit(_run_strategy, url, "desktop", key)
        mobile, desktop = fut_m.result(), fut_d.result()
    data = {"url": url, "mobile": mobile, "desktop": desktop, "api_key": bool(key)}
    ctx.shared["psi"] = data
    if "error" in mobile:
        return [r(CHECK_ID, "error", mobile["error"], data=data, source="psi")]
    status, msg, values = evaluate(mobile)
    data["mobile_eval"] = values
    if "error" not in desktop:
        _d_status, _d_msg, d_values = evaluate(desktop)
        data["desktop_eval"] = d_values
    ev = ", ".join(f"{NAMES[k]} {_fmt(k, v['value'])} ({v['source']})" for k, v in values.items())
    return [r(CHECK_ID, status, msg, evidence=ev, data=data, source="psi")]
