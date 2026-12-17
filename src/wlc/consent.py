"""Vyhodnocení souhlasu: dekodér gcs a gcd, čtení google_tag_data.ics, tabulky z generic.md 3.5.

Čisté funkce bez Playwrightu. Render (render.py) zachytí stav před souhlasem a po něm
a předá ho do evaluate(). Stav jedné fáze má tvar:

    {"hits": [hit, ...],          # parse_google_hit() pro GA4 a Google Ads
     "ics": {...} | None,         # read_ics() nebo surový objekt z prohlížeče
     "dataLayer": [...],          # záznamy {"args": [...]} nebo {"obj": {...}}
     "cookies": ["_ga", ...],     # názvy cookies (nebo dicty s klíčem name)
     "google_tag": bool,          # stránka načetla GTM nebo gtag.js
     "clicked": bool, "method": str, "cmp": str}   # jen ve stavu po souhlasu
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Optional
from urllib.parse import parse_qs, urlparse

from .results import Result

# EHP: 27 států EU + Island, Lichtenštejnsko, Norsko.
EEA = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT",
    "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE", "IS", "LI", "NO",
}

CONSENT_TYPES = ("ad_storage", "analytics_storage", "ad_user_data", "ad_personalization")
ALL_CONSENT_TYPES = CONSENT_TYPES + ("functionality_storage", "personalization_storage", "security_storage")
GCD_INDEX = {"ad_storage": 2, "analytics_storage": 4, "ad_user_data": 6, "ad_personalization": 8}

# písmeno → (default, update); generic.md 3.3
GCD_LETTERS: dict[str, tuple[Optional[str], Optional[str]]] = {
    "l": (None, None),
    "m": (None, "denied"),
    "n": (None, "granted"),
    "p": ("denied", None),
    "q": ("denied", "denied"),
    "r": ("denied", "granted"),
    "t": ("granted", None),
    "u": ("granted", "denied"),
    "v": ("granted", "granted"),
}
DEFAULT_SET = set("pqrtuv")

CONSENT_IDS = ("analytics.consent_default_denied", "analytics.consent_mode_v2",
               "analytics.ga4_hit_sent", "analytics.duplicate_tags")
# Kontroly, které mimo EHP klesnou z fail na warn.
REGION_SENSITIVE = ("analytics.consent_default_denied", "analytics.consent_mode_v2")

# Cookies, které před souhlasem dokazují měření nebo reklamu.
PRE_CONSENT_COOKIES = {
    "_ga": "GA4", "_gid": "Google Analytics", "_gcl_au": "Google Ads", "_fbp": "Meta Pixel",
    "_clck": "Microsoft Clarity", "_ttp": "TikTok Pixel",
}

STATUS_RANK = {"pass": 0, "skip": 0, "manual": 1, "error": 2, "warn": 3, "fail": 4}


# ---------------------------------------------------------------------------
# Dekodéry
# ---------------------------------------------------------------------------

def decode_gcs(gcs: Optional[str]) -> dict:
    """gcs=G1xy → ad_storage (x) a analytics_storage (y). generic.md 3.1.

    Hodnoty stavu: granted, denied, unset ('-'). ok=False pro neznámý formát.
    """
    out: dict[str, Any] = {"raw": gcs, "present": bool(gcs), "ok": False,
                           "ad_storage": None, "analytics_storage": None}
    if not gcs:
        return out
    m = re.fullmatch(r"G1([01-])([01-])", gcs.strip())
    if not m:
        out["error"] = f"neznámý formát gcs={gcs}"
        return out
    conv = {"1": "granted", "0": "denied", "-": "unset"}
    out.update(ok=True, ad_storage=conv[m.group(1)], analytics_storage=conv[m.group(2)])
    return out


def decode_gcd_letter(ch: str) -> dict:
    """Jedno písmeno gcd → {letter, default, update, state, uncertain, ok}."""
    uncertain = ch.isupper()
    low = ch.lower()
    if low not in GCD_LETTERS:
        return {"letter": ch, "ok": False, "default": None, "update": None, "state": None,
                "uncertain": uncertain}
    d, u = GCD_LETTERS[low]
    state = u if u is not None else d
    return {"letter": low, "ok": True, "default": d, "update": u, "state": state or "unset",
            "uncertain": uncertain}


def decode_gcd(gcd: Optional[str]) -> dict:
    """gcd → stav 4 typů souhlasu. Písmena jsou na indexech 2, 4, 6, 8 (generic.md 3.2).

    Velké písmeno na těchto indexech převede na malé a označí výsledek jako nejistý.
    Neznámý znak vrátí ok=False a error.
    """
    out: dict[str, Any] = {"raw": gcd, "present": bool(gcd), "ok": False, "uncertain": False,
                           "types": {}, "error": ""}
    if not gcd:
        return out
    if len(gcd) < 9:
        out["error"] = f"gcd={gcd} je kratší než 9 znaků"
        return out
    for typ, idx in GCD_INDEX.items():
        info = decode_gcd_letter(gcd[idx])
        if not info["ok"]:
            out["error"] = f"neznámý znak '{gcd[idx]}' na indexu {idx} v gcd={gcd}"
            return out
        out["types"][typ] = info
        out["uncertain"] = out["uncertain"] or info["uncertain"]
    out["ok"] = True
    return out


def gcd_letters(dec: dict) -> dict[str, str]:
    return {t: v["letter"] for t, v in dec.get("types", {}).items()}


def read_ics(ics: Any) -> dict:
    """google_tag_data.ics → {present, types: {typ: {default, update, state}}, v2, flags}.

    default/update: granted, denied nebo None (chybí). Výsledný stav je update, jinak default.
    Klíče, které nejsou typ souhlasu (wait_for_update), ignoruje. generic.md 4.2.
    """
    out: dict[str, Any] = {"present": False, "types": {}, "v2": False, "has_default": False,
                           "update_only": [], "flags": {}}
    if not isinstance(ics, dict):
        return out
    entries = ics.get("entries")
    if entries is None and any(k in ics for k in ALL_CONSENT_TYPES):
        entries = ics
    if not isinstance(entries, dict):
        entries = {}
    out["present"] = True
    out["flags"] = {k: v for k, v in (ics.get("flags") or ics).items()
                    if k in ("usedDefault", "usedUpdate", "active", "usedDeclare", "usedImplicit",
                             "accessedDefault", "accessedAny", "wasSetLate", "waitPeriodTimedOut")}

    def conv(v):
        if v is True:
            return "granted"
        if v is False:
            return "denied"
        return None

    for typ, e in entries.items():
        if typ not in ALL_CONSENT_TYPES or not isinstance(e, dict):
            continue
        d, u = conv(e.get("default")), conv(e.get("update"))
        out["types"][typ] = {"default": d, "update": u, "state": u or d}
        if d is not None:
            out["has_default"] = True
        elif u is not None and typ in CONSENT_TYPES:
            out["update_only"].append(typ)
    t = out["types"]
    out["v2"] = bool(t.get("ad_user_data", {}).get("default") and t.get("ad_personalization", {}).get("default"))
    return out


def datalayer_consent(dl: Iterable) -> list[dict]:
    """Volání gtag('consent', default|update, {...}) z dataLayer (záznamy {"args": [...]})."""
    out = []
    for e in dl or []:
        args = e.get("args") if isinstance(e, dict) else None
        if isinstance(args, list) and len(args) >= 3 and args[0] == "consent" and isinstance(args[2], dict):
            out.append({"cmd": args[1], "params": args[2]})
    return out


def datalayer_events(dl: Iterable) -> list[str]:
    """Názvy událostí v dataLayer: {"event": X} i gtag('event', X)."""
    out = []
    for e in dl or []:
        if not isinstance(e, dict):
            continue
        if isinstance(e.get("args"), list):
            a = e["args"]
            if len(a) >= 2 and a[0] == "event" and isinstance(a[1], str):
                out.append(a[1])
        obj = e.get("obj") if "obj" in e else (e if "args" not in e else None)
        if isinstance(obj, dict) and isinstance(obj.get("event"), str):
            out.append(obj["event"])
    return out


# ---------------------------------------------------------------------------
# Požadavky Google
# ---------------------------------------------------------------------------

ADS_RE = re.compile(
    r"googleads\.g\.doubleclick\.net/pagead/viewthroughconversion/\d+"
    r"|google\.[a-z.]+/pagead/1p-user-list/\d+"
    r"|google\.com/rmkt/collect/\d+"
    r"|google\.com/ccm/collect|pagead2\.googlesyndication\.com/ccm/collect"
    r"|googleadservices\.com/pagead/conversion", re.I)
GOOGLE_TAG_RE = re.compile(r"/gtm\.js\?(.*&)?id=GTM-|/gtag/js\?(.*&)?id=(G|AW|GT|DC)-", re.I)


def _qs(s: str) -> dict:
    return {k: v[0] for k, v in parse_qs(s, keep_blank_values=True).items()}


def parse_google_hit(url: str, post_data: Optional[str] = None) -> Optional[dict]:
    """Požadavek → hit GA4 nebo Google Ads se gcs, gcd a událostmi. Jinak None.

    GA4: cesta /g/collect a tid=G- na libovolném hostu. Dávka POST má události v těle po řádcích.
    """
    u = urlparse(url)
    q = _qs(u.query)
    path = u.path or ""
    if "/g/collect" in path and q.get("tid", "").upper().startswith("G-"):
        events = []
        if q.get("en"):
            events.append(q["en"])
        if post_data:
            for line in str(post_data).splitlines():
                lq = _qs(line.strip())
                if lq.get("en"):
                    events.append(lq["en"])
        return {"kind": "ga4", "tid": q.get("tid"), "gcs": q.get("gcs"), "gcd": q.get("gcd"),
                "events": events, "host": u.hostname or "",
                "signals_copy": (u.hostname or "").endswith("stats.g.doubleclick.net"),
                "url": url[:400]}
    if ADS_RE.search(url):
        m = re.search(r"/(\d{6,})/?", path)
        tid = q.get("tid") or (f"AW-{m.group(1)}" if m else "")
        return {"kind": "ads", "tid": tid, "gcs": q.get("gcs"), "gcd": q.get("gcd"),
                "events": [], "host": u.hostname or "", "url": url[:400]}
    return None


# ---------------------------------------------------------------------------
# Vyhodnocení
# ---------------------------------------------------------------------------

def _enabled(ctx, cid: str) -> bool:
    return ctx is None or ctx.enabled(cid)


def _spec_expect(ctx, cid: str):
    spec = getattr(ctx, "spec", None) if ctx is not None else None
    if not callable(spec):
        return None
    return (spec(cid) or {}).get("expect")


def _hit_label(hit: dict) -> str:
    return "GA4" if hit.get("kind") == "ga4" else "Google Ads"


def _consent_hits(state: dict) -> tuple[list[dict], str]:
    """Hity pro vyhodnocení: GA4, a když chybí, Google Ads (generic.md 3.5)."""
    hits = [h for h in state.get("hits") or [] if h.get("kind") == "ga4" and not h.get("signals_copy")]
    if hits:
        return hits, "ga4"
    hits = [h for h in state.get("hits") or [] if h.get("kind") == "ads" and h.get("gcd")]
    return hits, ("ads" if hits else "")


def _worst(items: list[tuple]) -> tuple:
    return max(items, key=lambda x: STATUS_RANK.get(x[0], 0))


def _types_with(letters: dict, chars: str) -> list[str]:
    return [t for t, l in letters.items() if l in chars]


def judge_before_hit(hit: dict) -> dict:
    """Jeden hit před souhlasem → {default_denied: (status, msg), mode_v2: (status, msg) | None}."""
    label = _hit_label(hit)
    gcs = decode_gcs(hit.get("gcs"))
    gcd = decode_gcd(hit.get("gcd"))
    out: dict[str, Any] = {"default_denied": ("pass", ""), "mode_v2": None, "uncertain": gcd.get("uncertain")}
    if gcd["present"] and not gcd["ok"]:
        out["default_denied"] = ("error", f"Parametr gcd={hit.get('gcd')} nejde přečíst. Ověř stav v Tag Assistantu.")
        return out
    if gcs["present"] and not gcs["ok"]:
        out["default_denied"] = ("error", f"Parametr gcs={hit.get('gcs')} nejde přečíst. Ověř stav v Tag Assistantu.")
        return out
    letters = gcd_letters(gcd)
    all_l = (not gcd["present"]) or all(l == "l" for l in letters.values())
    if not gcs["present"] and all_l:
        out["default_denied"] = ("fail", f"Hit {label} před souhlasem nemá gcs a gcd={hit.get('gcd') or 'chybí'}. "
                                         "Consent Mode neběží.")
        out["mode_v2"] = ("fail", f"Hit {label} nenese stav souhlasu. Consent Mode neběží.")
        return out
    found = []
    if gcs["ok"] and hit.get("gcs") in ("G101", "G110", "G111"):
        found.append(("fail", f"Před souhlasem odešel hit {label} s gcs={hit['gcs']}. Web měří bez souhlasu."))
    t_types = _types_with(letters, "tv")
    if t_types:
        found.append(("fail", f"Výchozí stav souhlasu je granted pro {', '.join(t_types)} (hit {label}, gcd={hit['gcd']})."))
    rn_types = _types_with(letters, "rn")
    if rn_types:
        found.append(("fail", f"Souhlas je granted bez kliknutí pro {', '.join(rn_types)} (hit {label}, gcd={hit['gcd']}). "
                              "Ověř, že render použil běžný user agent."))
    u_types = _types_with(letters, "u")
    if u_types:
        found.append(("warn", f"Výchozí stav je granted a lišta ho hned změnila na denied ({', '.join(u_types)}). "
                              "První hity mohly měřit bez souhlasu."))
    core = [letters.get("ad_storage"), letters.get("analytics_storage")]
    if gcs["ok"] and "unset" in (gcs["ad_storage"], gcs["analytics_storage"]) or (gcd["ok"] and "l" in core and any(c in DEFAULT_SET for c in core)):
        found.append(("warn", f"Hit {label} má nenastavený typ souhlasu (gcs={hit.get('gcs')}, gcd={hit.get('gcd')})."))
    if found:
        out["default_denied"] = _worst(found)
    elif hit.get("gcs") == "G100" and gcd["ok"] and all(l == "p" for l in letters.values()):
        out["default_denied"] = ("pass", f"Před souhlasem odešel hit {label} s gcs=G100 a gcd={hit['gcd']}. Vše je denied.")
    else:
        desc = f"gcs={hit.get('gcs') or 'chybí'}, gcd={hit.get('gcd') or 'chybí'}"
        out["default_denied"] = ("pass", f"Před souhlasem odešel hit {label} se stavem denied ({desc}).")
    # Consent Mode v2 z písmen gcd
    if gcd["ok"]:
        v2 = [letters["ad_user_data"], letters["ad_personalization"]]
        if all(c in DEFAULT_SET for c in v2):
            out["mode_v2"] = ("pass", f"gcd={hit['gcd']} má výchozí stav pro ad_user_data i ad_personalization.")
        elif any(c in DEFAULT_SET for c in core) and "l" in v2:
            out["mode_v2"] = ("fail", f"gcd={hit['gcd']} nemá ad_user_data nebo ad_personalization. Web má Consent Mode v1.")
        elif any(c in "mn" for c in core + v2):
            out["mode_v2"] = ("warn", f"gcd={hit['gcd']}: lišta posílá jen update bez výchozího stavu.")
    return out


def judge_after_hit(hit: dict) -> dict:
    """Hit po souhlasu → {hit_sent: (status, msg), mode_v2: (status, msg) | None}."""
    label = _hit_label(hit)
    gcs = decode_gcs(hit.get("gcs"))
    gcd = decode_gcd(hit.get("gcd"))
    out: dict[str, Any] = {"hit_sent": None, "mode_v2": None, "uncertain": gcd.get("uncertain")}
    if (gcd["present"] and not gcd["ok"]) or (gcs["present"] and not gcs["ok"]):
        out["hit_sent"] = ("error", f"Parametry gcs={hit.get('gcs')} a gcd={hit.get('gcd')} nejdou přečíst.")
        return out
    letters = gcd_letters(gcd)
    core = {t: letters.get(t) for t in ("ad_storage", "analytics_storage") if letters.get(t)}
    denied_core = [t for t, l in core.items() if l in "pqmu"]
    desc = f"gcs={hit.get('gcs') or 'chybí'}, gcd={hit.get('gcd') or 'chybí'}"
    if gcs["ok"] and gcs["analytics_storage"] == "denied" or "analytics_storage" in denied_core:
        out["hit_sent"] = ("fail", f"Po souhlasu odešel hit {label} s {desc}. Lišta neposlala granted. "
                                   "Ověř na screenshotu, že klik proběhl.")
    elif denied_core:
        out["hit_sent"] = ("warn", f"Po přijetí všeho zůstal {', '.join(denied_core)} denied ({desc}).")
    elif not gcs["present"] and not gcd["present"]:
        out["hit_sent"] = ("pass", f"Po souhlasu odešel hit {label} {hit.get('tid') or ''} bez parametrů Consent Mode.".replace("  ", " "))
    else:
        out["hit_sent"] = ("pass", f"Po souhlasu odešel hit {label} {hit.get('tid') or ''} s {desc}.".replace("  ", " "))
    found = []
    if gcs["ok"] and "unset" in (gcs["ad_storage"], gcs["analytics_storage"]):
        found.append(("warn", f"Po souhlasu má hit gcs={hit['gcs']}. Lišta nenastavuje některý typ souhlasu."))
    if gcd["ok"]:
        n_types = _types_with(letters, "n")
        if n_types:
            found.append(("warn", f"Lišta posílá jen update bez výchozího stavu ({', '.join(n_types)}, gcd={hit['gcd']})."))
        v2 = [letters["ad_user_data"], letters["ad_personalization"]]
        if "l" in v2 and any(c in DEFAULT_SET or c in "mn" for c in core.values()):
            found.append(("fail", f"Po souhlasu gcd={hit['gcd']} nemá ad_user_data nebo ad_personalization. Web má Consent Mode v1."))
        if not found and all(c in DEFAULT_SET for c in v2):
            found.append(("pass", f"gcd={hit['gcd']} má výchozí stav pro ad_user_data i ad_personalization."))
    if found:
        out["mode_v2"] = _worst(found)
    return out


def _cookie_names(state: dict) -> list[str]:
    out = []
    for c in state.get("cookies") or []:
        out.append(c.get("name", "") if isinstance(c, dict) else str(c))
    return out


def _ics_mode_v2(ics: dict) -> Optional[tuple]:
    if not ics.get("present"):
        return None
    t = ics["types"]
    if ics["v2"]:
        return ("pass", "google_tag_data.ics má výchozí stav pro ad_user_data i ad_personalization.")
    core_default = any(t.get(x, {}).get("default") for x in ("ad_storage", "analytics_storage"))
    if core_default:
        return ("fail", "Výchozí stav souhlasu chybí pro ad_user_data nebo ad_personalization. Web má Consent Mode v1.")
    if ics["update_only"]:
        return ("warn", f"Lišta posílá jen update bez výchozího stavu ({', '.join(ics['update_only'])}).")
    if not t:
        return ("fail", "Google tag nemá žádný stav souhlasu. Consent Mode neběží.")
    return None


def _region_note(ctx) -> tuple[Optional[str], str]:
    geo = (ctx.shared.get("geo") if ctx is not None else None) or {}
    loc = (geo.get("loc") or "").upper()
    if not loc:
        return None, "Zemi výstupní IP se nepodařilo zjistit."
    if loc in EEA:
        return loc, ""
    return loc, (f"Render běžel z IP v zemi {loc}, mimo EHP. "
                 "Výchozí stav souhlasu se liší podle regionu. Ověř audit z IP v Česku.")


def evaluate(before: dict, after: dict, ctx=None) -> list[Result]:
    """Tabulky generic.md 3.5 → výsledky 4 kontrol souhlasu pro jednu stránku."""
    before = before or {}
    after = after or {}
    results: list[Result] = []
    loc, region_note = _region_note(ctx)
    outside_eea = bool(loc) and loc not in EEA

    b_hits, b_src = _consent_hits(before)
    a_hits, a_src = _consent_hits(after)
    ics_b = read_ics(before.get("ics"))
    ics_a = read_ics(after.get("ics"))
    google_tag = bool(before.get("google_tag") or after.get("google_tag") or b_hits or a_hits
                      or ics_b["present"] or ics_a["present"])
    clicked = bool(after.get("clicked"))
    cmp_found = bool(after.get("cmp") or before.get("cmp"))
    uncertain = False

    # --- analytics.consent_default_denied -------------------------------------------------
    dd: list[tuple] = []
    v2: list[tuple] = []
    for h in b_hits:
        j = judge_before_hit(h)
        uncertain = uncertain or bool(j.get("uncertain"))
        dd.append(j["default_denied"])
        if j["mode_v2"]:
            v2.append(j["mode_v2"])
    pre_cookies = [n for n in _cookie_names(before) if n in PRE_CONSENT_COOKIES or n.startswith("_ga_")]
    if pre_cookies:
        tools = sorted({PRE_CONSENT_COOKIES.get(n, "GA4") for n in pre_cookies})
        dd.append(("fail", f"Před souhlasem vznikly cookies {', '.join(sorted(pre_cookies)[:5])}. "
                           f"Měří {', '.join(tools)} bez souhlasu."))
    if not b_hits and not pre_cookies:
        ics_b_granted = [t for t, v in ics_b["types"].items() if t in CONSENT_TYPES and v.get("default") == "granted"]
        if ics_b_granted:
            dd.append(("fail", f"Výchozí stav v google_tag_data.ics je granted pro {', '.join(ics_b_granted)}."))
        else:
            dd.append(("pass", "Před souhlasem neodešel žádný hit GA4 ani Google Ads. Basic, nebo tag čeká na souhlas."))
    st, msg = _worst(dd) if dd else ("pass", "")
    dd_note = ""
    exp = _spec_expect(ctx, "analytics.consent_default_denied")
    if isinstance(exp, dict) and exp.get("gcs") and b_src == "ga4":
        first = b_hits[0].get("gcs")
        if first == exp["gcs"]:
            dd_note = f"Profil čeká gcs={exp['gcs']} a první hit ho má."
        else:
            dd_note = f"Profil čeká gcs={exp['gcs']}, první hit má gcs={first or 'chybí'}."
            if st == "pass":
                st, msg = "warn", f"První hit GA4 před souhlasem má gcs={first or 'chybí'}. Profil čeká {exp['gcs']}."
    if _enabled(ctx, "analytics.consent_default_denied"):
        results.append(Result(id="analytics.consent_default_denied", status=st, msg=msg, note=dd_note,
                              evidence=_evidence(b_hits), method="rendered",
                              data={"hits_before": b_hits, "source": b_src or "none", "cookies_before": pre_cookies}))

    # --- analytics.consent_mode_v2 ---------------------------------------------------------
    for h in a_hits:
        j = judge_after_hit(h)
        uncertain = uncertain or bool(j.get("uncertain"))
        if j["mode_v2"]:
            v2.append(j["mode_v2"])
    ics_sig = _ics_mode_v2(ics_b) or _ics_mode_v2(ics_a)
    if ics_sig:
        v2.append(ics_sig)
    dl_cons = datalayer_consent((before.get("dataLayer") or []) + (after.get("dataLayer") or []))
    dl_default = [c for c in dl_cons if c["cmd"] == "default"]
    if not v2 and dl_default:
        keys = set().union(*[set(c["params"]) for c in dl_default])
        if {"ad_user_data", "ad_personalization"} <= keys:
            v2.append(("pass", "dataLayer obsahuje consent default s ad_user_data a ad_personalization."))
        else:
            v2.append(("fail", "consent default v dataLayer nemá ad_user_data a ad_personalization. Web má Consent Mode v1."))
    if v2:
        positives = [x for x in v2 if x[0] == "pass"]
        bad = [x for x in v2 if x[0] != "pass"]
        st, msg = _worst(bad) if bad else positives[0]
    elif not google_tag:
        st, msg = "skip", "Web nenačetl Google tag. Consent Mode nejde ověřit."
    else:
        st, msg = "warn", "Google tag se načetl, ale neposlal hit ani stav souhlasu. Ověř v Tag Assistantu."
    if _enabled(ctx, "analytics.consent_mode_v2"):
        results.append(Result(id="analytics.consent_mode_v2", status=st, msg=msg, method="rendered",
                              evidence="; ".join(sorted({x[1] for x in v2}))[:400] if v2 else "",
                              data={"ics_before": ics_b, "ics_after": ics_a, "datalayer_consent": dl_cons}))

    # --- analytics.ga4_hit_sent ------------------------------------------------------------
    ga4_after = [h for h in (after.get("hits") or []) if h.get("kind") == "ga4" and not h.get("signals_copy")]
    ga4_before = [h for h in (before.get("hits") or []) if h.get("kind") == "ga4" and not h.get("signals_copy")]
    if not clicked and cmp_found:
        st, msg = "error", f"Audit nepotvrdil lištu {after.get('cmp') or before.get('cmp')}. Hit po souhlasu nejde ověřit."
        hs_hits = ga4_after
    elif not clicked:
        hs_hits = ga4_before + ga4_after
        if hs_hits:
            st, msg = "pass", f"Hit GA4 {hs_hits[0].get('tid')} odešel. Audit nenašel lištu, souhlas neudělil."
        elif google_tag:
            st, msg = "fail", "Stránka má Google tag, ale neodešel žádný hit GA4."
        else:
            st, msg = "skip", "Web nemá GA4 ani GTM."
    elif ga4_after:
        judged = [judge_after_hit(h)["hit_sent"] for h in ga4_after]
        # Hit odeslaný z fronty těsně po kliknutí může nést ještě stav denied. Rozhoduje,
        # jestli po souhlasu odešel aspoň jeden hit s granted.
        granted = [j for j in judged if j[0] == "pass"]
        st, msg = granted[-1] if granted else _worst(judged)
        hs_hits = ga4_after
    else:
        hs_hits = []
        if google_tag:
            note = " Odešel jen hit Google Ads." if a_src == "ads" else ""
            st, msg = "fail", "Po souhlasu neodešel žádný hit GA4." + note
        else:
            st, msg = "skip", "Web nemá GA4 ani GTM."
    if _enabled(ctx, "analytics.ga4_hit_sent"):
        results.append(Result(id="analytics.ga4_hit_sent", status=st, msg=msg, method="rendered",
                              evidence=_evidence(hs_hits),
                              data={"hits_after": ga4_after, "clicked": clicked,
                                    "consent_method": after.get("method", "")}))

    # --- analytics.duplicate_tags ----------------------------------------------------------
    if _enabled(ctx, "analytics.duplicate_tags"):
        results.append(_duplicates(before, after))

    # --- region a nejistota ----------------------------------------------------------------
    for res in results:
        notes = []
        if uncertain and res.id in ("analytics.consent_default_denied", "analytics.consent_mode_v2", "analytics.ga4_hit_sent"):
            notes.append("gcd má velké písmeno na místě typu souhlasu. Google jeho význam nedokumentuje.")
        if res.id in REGION_SENSITIVE and region_note:
            notes.append(region_note)
            if outside_eea and res.status == "fail":
                res.status = "warn"
        if notes:
            res.note = " ".join(([res.note] if res.note else []) + notes)
    return results


def _evidence(hits: list[dict]) -> str:
    parts = []
    for h in hits[:3]:
        parts.append(f"{h.get('kind')} {h.get('tid') or ''} gcs={h.get('gcs') or '-'} gcd={h.get('gcd') or '-'}")
    return "; ".join(parts)


def _duplicates(before: dict, after: dict) -> Result:
    """Stejné GA4 ID s víc page_view. Kopie pro Google signály (stats.g.doubleclick.net) se nepočítá."""
    counts: dict[str, dict[str, int]] = {}
    ids = set()
    for phase, state in (("before", before), ("after", after)):
        for h in state.get("hits") or []:
            if h.get("kind") != "ga4" or h.get("signals_copy"):
                continue
            ids.add(h.get("tid"))
            pv = sum(1 for e in h.get("events") or [] if e == "page_view")
            if pv:
                counts.setdefault(h.get("tid"), {"before": 0, "after": 0})[phase] += pv
    data = {"page_views": counts, "ga4_ids": sorted(x for x in ids if x)}
    if not ids:
        return Result(id="analytics.duplicate_tags", status="skip", method="rendered",
                      msg="Stránka neposlala žádný hit GA4.", data=data)
    dup = {t: c for t, c in counts.items() if c["before"] > 1 or c["after"] > 1}
    if dup:
        t, c = next(iter(dup.items()))
        n = max(c["before"], c["after"])
        return Result(id="analytics.duplicate_tags", status="fail", method="rendered",
                      msg=f"GA4 {t} poslal {n}× page_view při jednom načtení. Web měří dvakrát.",
                      evidence=str(dup), data=data)
    both = {t: c for t, c in counts.items() if c["before"] and c["after"]}
    if both:
        t = next(iter(both))
        return Result(id="analytics.duplicate_tags", status="warn", method="rendered",
                      msg=f"GA4 {t} poslal page_view před souhlasem i po něm. Ověř v Tag Assistantu, jestli neměří dvakrát.",
                      evidence=str(both), data=data)
    extra = f" Stránka měří do {len(data['ga4_ids'])} GA4 ID." if len(data["ga4_ids"]) > 1 else ""
    return Result(id="analytics.duplicate_tags", status="pass", method="rendered",
                  msg="Každé GA4 ID poslalo nejvýš 1 page_view." + extra, data=data)


def merge(results_per_page: list[tuple[str, list[Result]]]) -> list[Result]:
    """Spojí výsledky stejné kontroly z víc stránek. Vyhraje nejhorší stav, důkaz uvede stránku."""
    by_id: dict[str, Result] = {}
    pages: dict[str, list] = {}
    for page, res in results_per_page:
        for x in res:
            pages.setdefault(x.id, []).append({"page": page, "status": x.status, "msg": x.msg})
            cur = by_id.get(x.id)
            if cur is None or STATUS_RANK.get(x.status, 0) > STATUS_RANK.get(cur.status, 0):
                if cur is None or x.status != "skip":
                    x.evidence = f"{page}: {x.evidence}" if x.evidence else page
                    by_id[x.id] = x
    for cid, r in by_id.items():
        if len(pages[cid]) > 1:
            r.data = dict(r.data or {})
            r.data["pages"] = pages[cid]
    return list(by_id.values())
