"""Statické kontroly: home, robots.txt, sitemapa, meta, přesměrování, měření v HTML.

Každá funkce check_* dostane AuditContext a vrátí list[Result].
"""

from __future__ import annotations

import json
import random
import re
import string
from collections import Counter
from urllib.parse import urljoin, urlparse

from .context import AuditContext
from .htmlutil import extract, same_site
from .results import Result, r

GA4_RE = re.compile(r"\bG-[A-Z0-9]{8,12}\b")
GTM_RE = re.compile(r"\bGTM-[A-Z0-9]{5,9}\b")
UA_RE = re.compile(r"\bUA-\d{4,10}-\d{1,4}\b")
LOC_RE = re.compile(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]\s]+)", re.I)


def _rand() -> str:
    return "wlc-" + "".join(random.choices(string.ascii_lowercase + string.digits, k=12))


def _staging_hit(ctx: AuditContext, url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if not host or same_site(url, ctx.final_url):
        return False
    return any(re.search(p, host, re.I) for p in ctx.plan.staging_patterns)


# ---------------------------------------------------------------- dostupnost

def check_home(ctx: AuditContext) -> list[Result]:
    out: list[Result] = []
    h = ctx.home
    if ctx.enabled("dev.home_status"):
        if h.error:
            out.append(r("dev.home_status", "fail", f"Web nejde načíst. {h.error[:160]}", h.url))
        elif h.status and h.status >= 400:
            out.append(r("dev.home_status", "fail", f"Home vrací HTTP {h.status}.", h.final_url))
        else:
            out.append(r("dev.home_status", "pass", f"Home vrací HTTP {h.status}.", h.final_url))
    if ctx.enabled("dev.maintenance_mode"):
        hits = []
        if h.status == 503:
            hits.append("HTTP 503")
        for kind, pats in (ctx.plan.markers or {}).items():
            for p in pats or []:
                try:
                    if h.text and re.search(p, h.text, re.I):
                        hits.append(f"{kind}: {p}")
                except re.error:
                    continue
        if hits:
            out.append(r("dev.maintenance_mode", "fail",
                         "Web není veřejně dostupný. Je v údržbě, v režimu „Již brzy“ nebo za heslem.",
                         "; ".join(hits[:3])))
        else:
            out.append(r("dev.maintenance_mode", "pass", "Web není v údržbě ani za heslem."))
    if ctx.enabled("dev.redirect_chain_home"):
        hops = len(h.history)
        chain = " → ".join([x[0] for x in h.history] + [h.final_url])
        if hops > 1:
            out.append(r("dev.redirect_chain_home", "fail", f"Home má {hops} přesměrování za sebou.", chain))
        else:
            out.append(r("dev.redirect_chain_home", "pass", f"Home má {hops} přesměrování.", chain))
    return out


def check_https_and_hosts(ctx: AuditContext) -> list[Result]:
    out: list[Result] = []
    host = ctx.host
    if ctx.enabled("dev.https_enforced"):
        resp = ctx.http.get(f"http://{host}/", follow=False, max_bytes=20_000)
        loc = resp.headers.get("location", "")
        if resp.error:
            out.append(r("dev.https_enforced", "error", f"HTTP verzi nejde načíst. {resp.error[:120]}"))
        elif resp.status in (301, 302, 303, 307, 308) and loc.startswith("https://"):
            st = "pass" if resp.status in (301, 308) else "warn"
            msg = (f"HTTP přesměruje na HTTPS stavem {resp.status}." if st == "pass"
                   else f"HTTP přesměruje na HTTPS dočasně ({resp.status}). Má být 301 nebo 308.")
            out.append(r("dev.https_enforced", st, msg, f"http://{host}/ → {loc}"))
        else:
            out.append(r("dev.https_enforced", "fail",
                         f"HTTP verze vrací {resp.status} bez přesměrování na HTTPS.", f"http://{host}/"))
    if ctx.enabled("seo.www_redirect"):
        bare = host[4:] if host.startswith("www.") else host
        other = bare if host.startswith("www.") else "www." + host
        resp = ctx.http.get(f"https://{other}/", follow=False, max_bytes=20_000)
        loc = resp.headers.get("location", "")
        if resp.error:
            if "getaddrinfo" in resp.error or "Name or service" in resp.error or "NameResolution" in resp.error:
                out.append(r("seo.www_redirect", "warn", f"Varianta {other} nemá DNS záznam. Zvaž přesměrování.", other))
            else:
                out.append(r("seo.www_redirect", "error", f"Variantu {other} nejde načíst. {resp.error[:120]}", other))
        elif resp.status in (301, 308) and urlparse(loc).hostname == host:
            out.append(r("seo.www_redirect", "pass", f"{other} přesměruje 301 na {host}.", f"{other} → {loc}"))
        elif resp.status in (302, 307) and urlparse(loc).hostname == host:
            out.append(r("seo.www_redirect", "warn", f"{other} přesměruje dočasně ({resp.status}). Má být 301.", loc))
        else:
            out.append(r("seo.www_redirect", "fail",
                         f"Obě varianty {host} a {other} vrací obsah. Jedna má přesměrovat 301 na druhou.",
                         f"https://{other}/ → {resp.status}"))
    if ctx.enabled("dev.cloudflare"):
        cf = "cf-ray" in ctx.home.headers or ctx.home.headers.get("server", "").lower() == "cloudflare"
        if not cf:
            out.append(r("dev.cloudflare", "skip", "Web neběží přes Cloudflare."))
        elif ctx.home.error and "redirect" in ctx.home.error.lower():
            out.append(r("dev.cloudflare", "fail",
                         "Web za Cloudflare má smyčku přesměrování. Nejčastěji je v Cloudflare režim SSL „Flexible“.",
                         ctx.home.error[:160]))
        else:
            out.append(r("dev.cloudflare", "pass", "Web běží přes Cloudflare bez smyčky přesměrování."))
    return out


def check_404(ctx: AuditContext) -> list[Result]:
    out: list[Result] = []
    if not (ctx.enabled("dev.status_404") or ctx.enabled("dev.custom_404")):
        return out
    path = ctx.spec("dev.status_404").get("expect_path") or f"/{_rand()}"
    url = urljoin(ctx.origin + "/", path.lstrip("/"))
    resp = ctx.http.get(url, follow=True, max_bytes=500_000)
    if ctx.enabled("dev.status_404"):
        if resp.status == 404 or resp.status == 410:
            out.append(r("dev.status_404", "pass", f"Neexistující URL vrací {resp.status}.", url))
        elif resp.error:
            out.append(r("dev.status_404", "error", f"Test 404 selhal. {resp.error[:120]}", url))
        else:
            out.append(r("dev.status_404", "fail",
                         f"Neexistující URL vrací {resp.status} místo 404. Vyhledávače ji můžou indexovat (soft 404).",
                         f"{url} → {resp.final_url} ({resp.status})"))
    if ctx.enabled("dev.custom_404") and resp.status in (404, 410) and resp.text is not None:
        page404 = extract(resp.text, resp.final_url or url)
        home_css = {x["url"] for x in ctx.page.resources if x["kind"] == "css"} if ctx.page else set()
        css404 = {x["url"] for x in page404.resources if x["kind"] == "css"}
        default_server = re.search(r"<title>\s*(404 Not Found|Not Found|Error 404)\s*</title>", resp.text or "", re.I)
        if home_css and css404 & home_css and not default_server:
            out.append(r("dev.custom_404", "pass", "Stránka 404 používá layout webu.", url))
        elif len(resp.text or "") < 600 or default_server:
            out.append(r("dev.custom_404", "fail", "Stránka 404 je výchozí stránka serveru, ne stránka webu.", url))
        else:
            out.append(r("dev.custom_404", "warn",
                         "Stránka 404 nemá stejné CSS jako home. Zkontroluj ji na screenshotu.", url))
    return out


# ---------------------------------------------------------------- robots a sitemapa

def _fetch_sitemaps(ctx: AuditContext, hints: list[str]) -> tuple[str, list[str], list[str]]:
    """Vrátí (url hlavní sitemapy, všechny URL stránek, soubory sitemap)."""
    candidates = hints + [urljoin(ctx.origin + "/", p) for p in ("sitemap.xml", "sitemap_index.xml")]
    seen_files: list[str] = []
    for start in candidates:
        resp = ctx.http.get(start, max_bytes=20_000_000)
        if not resp.ok or not re.search(r"<(urlset|sitemapindex)\b", resp.text or "", re.I):
            continue
        urls: list[str] = []
        queue = [(start, resp.text)]
        while queue and len(seen_files) < 60 and len(urls) < 50_000:
            fu, text = queue.pop(0)
            seen_files.append(fu)
            locs = LOC_RE.findall(text or "")
            if re.search(r"<sitemapindex\b", text or "", re.I):
                for child in locs[:50]:
                    cr = ctx.http.get(child, max_bytes=20_000_000)
                    if cr.ok:
                        queue.append((child, cr.text))
                    else:
                        ctx.shared.setdefault("sitemap_broken", []).append((child, cr.status))
            else:
                urls.extend(locs)
        return start, urls, seen_files
    return "", [], []


def check_robots_sitemap(ctx: AuditContext) -> list[Result]:
    out: list[Result] = []
    robots_url = urljoin(ctx.origin + "/", "robots.txt")
    rb = ctx.http.get(robots_url, max_bytes=500_000)
    text = rb.text if rb.ok else ""
    ctx.shared["robots_txt"] = text
    if ctx.enabled("seo.robots_present"):
        if rb.ok and "html" not in rb.content_type:
            out.append(r("seo.robots_present", "pass", "robots.txt existuje.", robots_url))
        else:
            out.append(r("seo.robots_present", "fail", f"robots.txt vrací {rb.status or rb.error[:80]}.", robots_url))
    if ctx.enabled("seo.robots_blocks_all"):
        blocked, line_no = False, 0
        groups = re.split(r"(?im)^(?=user-agent:)", text)
        for g in groups:
            agents = re.findall(r"(?im)^user-agent:\s*(.+?)\s*$", g)
            if "*" in [a.strip() for a in agents]:
                m = re.search(r"(?im)^\s*disallow:\s*/\s*(#.*)?$", g)
                if m:
                    blocked = True
                    line_no = text[: text.find(m.group(0))].count("\n") + 1
        if blocked:
            out.append(r("seo.robots_blocks_all", "fail",
                         "robots.txt zakazuje celý web pro všechny roboty (Disallow: /).",
                         f"robots.txt, řádek {line_no}"))
        else:
            out.append(r("seo.robots_blocks_all", "pass", "robots.txt neblokuje celý web."))
    hints = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", text)
    sm_exp = ctx.spec("seo.sitemap_present").get("expect") or {}
    if isinstance(sm_exp, dict):
        hints += [urljoin(ctx.origin + "/", u.lstrip("/")) for u in sm_exp.get("urls", [])]
    if ctx.enabled("seo.robots_sitemap_ref"):
        if hints:
            out.append(r("seo.robots_sitemap_ref", "pass", f"robots.txt odkazuje na {len(hints)} sitemap.", hints[:3]))
        else:
            out.append(r("seo.robots_sitemap_ref", "fail", "robots.txt neobsahuje řádek Sitemap:.", robots_url))
    main, urls, files = _fetch_sitemaps(ctx, hints)
    ctx.shared["sitemap_urls"] = urls
    ctx.shared["sitemap_files"] = files
    if ctx.enabled("seo.sitemap_present"):
        if main and urls:
            out.append(r("seo.sitemap_present", "pass",
                         f"Sitemapa má {len(urls)} URL v {len(files)} souborech.", main))
        elif main:
            out.append(r("seo.sitemap_present", "fail", "Sitemapa existuje, ale neobsahuje žádné URL.", main))
        else:
            out.append(r("seo.sitemap_present", "fail",
                         "Sitemapa nebyla nalezena (robots.txt, /sitemap.xml, /sitemap_index.xml).", ctx.origin))
    if ctx.enabled("seo.sitemap_host_match") and urls:
        bad = [u for u in urls if not same_site(u, ctx.final_url) or not u.startswith("https://")]
        hosts = Counter(urlparse(u).netloc for u in bad)
        if bad:
            out.append(r("seo.sitemap_host_match", "fail",
                         f"{len(bad)} z {len(urls)} URL v sitemapě není na https://{ctx.host}.",
                         ", ".join(f"{h} ({c})" for h, c in hosts.most_common(3)),
                         data={"sample": bad[:10]}))
        else:
            out.append(r("seo.sitemap_host_match", "pass", f"Všech {len(urls)} URL v sitemapě je na https://{ctx.host}."))
    return out


# ---------------------------------------------------------------- meta a obsah home

def check_meta(ctx: AuditContext) -> list[Result]:
    out: list[Result] = []
    p, h = ctx.page, ctx.home
    if p is None:
        return out
    if ctx.enabled("seo.meta_noindex"):
        xrt = h.headers.get("x-robots-tag", "")
        sources = []
        if "noindex" in (p.robots or "").lower():
            sources.append(f"meta robots: {p.robots}")
        if "noindex" in xrt.lower():
            sources.append(f"X-Robots-Tag: {xrt}")
        if sources:
            st = "pass" if ctx.stage == "staging" else "fail"
            msg = ("Staging má noindex. Je to správně." if st == "pass"
                   else "Home má noindex. Vyhledávače web nezaindexují.")
            out.append(r("seo.meta_noindex", st, msg, "; ".join(sources)))
        elif ctx.stage == "staging":
            out.append(r("seo.meta_noindex", "warn", "Staging nemá noindex. Ověř, že je za heslem nebo blokovaný.", h.final_url))
        else:
            out.append(r("seo.meta_noindex", "pass", "Home nemá noindex.", p.robots or "bez meta robots"))
    if ctx.enabled("seo.title"):
        n = len(p.title)
        if not p.title:
            out.append(r("seo.title", "fail", "Home nemá <title>."))
        elif n < 10 or n > 70:
            out.append(r("seo.title", "warn", f"Title má {n} znaků. Doporučená délka je 30 až 60.", p.title))
        else:
            out.append(r("seo.title", "pass", f"Title má {n} znaků.", p.title))
    if ctx.enabled("seo.meta_description"):
        if p.description:
            out.append(r("seo.meta_description", "pass", f"Description má {len(p.description)} znaků.", p.description[:160]))
        else:
            out.append(r("seo.meta_description", "fail", "Home nemá meta description."))
    if ctx.enabled("seo.h1_single"):
        if len(p.h1) == 1:
            out.append(r("seo.h1_single", "pass", "Home má jednu H1.", p.h1[0]))
        elif not p.h1:
            out.append(r("seo.h1_single", "fail", "Home nemá H1."))
        else:
            out.append(r("seo.h1_single", "warn", f"Home má {len(p.h1)} nadpisů H1.", " | ".join(p.h1[:3])))
    if ctx.enabled("seo.canonical_present"):
        if p.canonical:
            out.append(r("seo.canonical_present", "pass", "Home má canonical.", p.canonical))
        else:
            out.append(r("seo.canonical_present", "fail", "Home nemá canonical."))
    if ctx.enabled("seo.canonical_host_match") and p.canonical:
        cu = urlparse(p.canonical)
        c_exp = ctx.spec("seo.canonical_host_match").get("expect") or {}
        c_forbid = c_exp.get("forbid_regex") if isinstance(c_exp, dict) else None
        if c_forbid and re.search(c_forbid, p.canonical, re.I):
            out.append(r("seo.canonical_host_match", "fail", "Canonical má chybný tvar.", p.canonical))
        elif _staging_hit(ctx, p.canonical):
            out.append(r("seo.canonical_host_match", "fail", f"Canonical míří na staging {cu.netloc}.", p.canonical))
        elif cu.hostname != ctx.host or cu.scheme != "https":
            out.append(r("seo.canonical_host_match", "fail",
                         f"Canonical míří na {cu.scheme}://{cu.netloc}, web běží na https://{ctx.host}.", p.canonical))
        else:
            out.append(r("seo.canonical_host_match", "pass", "Canonical míří na produkční host.", p.canonical))
    if ctx.enabled("seo.lang_attr"):
        out.append(r("seo.lang_attr", "pass" if p.lang else "fail",
                     f"<html lang=\"{p.lang}\">." if p.lang else "Chybí atribut lang na <html>."))
    if ctx.enabled("seo.og_tags"):
        missing = [k for k in ("og:title", "og:description", "og:image") if not p.og.get(k)]
        if missing:
            out.append(r("seo.og_tags", "fail", f"Chybí {', '.join(missing)}. Sdílení na sítích bude bez náhledu.", ""))
        else:
            out.append(r("seo.og_tags", "pass", "OG tagy title, description a image existují.", p.og.get("og:image")))
    if ctx.enabled("seo.schema_present"):
        types = p.jsonld_types + p.microdata_types + p.rdfa_types
        if p.jsonld_errors:
            out.append(r("seo.schema_present", "fail", "JSON-LD nejde parsovat.", p.jsonld_errors[0]))
        elif types:
            out.append(r("seo.schema_present", "pass", f"Strukturovaná data: {', '.join(sorted(set(types))[:8])}.", ""))
        else:
            out.append(r("seo.schema_present", "fail", "Home nemá strukturovaná data."))
    if ctx.enabled("seo.images_alt") and p.img_total:
        if p.img_no_alt:
            out.append(r("seo.images_alt", "warn", f"{p.img_no_alt} z {p.img_total} obrázků nemá atribut alt."))
        else:
            out.append(r("seo.images_alt", "pass", f"Všech {p.img_total} obrázků má alt."))
    if ctx.enabled("dev.viewport_meta"):
        if "width=device-width" in (p.viewport or "").replace(" ", ""):
            out.append(r("dev.viewport_meta", "pass", "Meta viewport je nastavený.", p.viewport))
        else:
            out.append(r("dev.viewport_meta", "fail", "Chybí meta viewport s width=device-width. Mobil bude rozbitý.", p.viewport))
    if ctx.enabled("dev.favicon"):
        ok = p.favicon or ctx.http.get(urljoin(ctx.origin + "/", "favicon.ico"), max_bytes=50_000).ok
        out.append(r("dev.favicon", "pass" if ok else "fail", "Favicon existuje." if ok else "Web nemá favicon."))
    if ctx.enabled("dev.security_headers"):
        hs = ctx.home.headers
        miss = [x for x in ("strict-transport-security", "x-content-type-options") if x not in hs]
        hsts = hs.get("strict-transport-security", "")
        if "max-age=0" in hsts.replace(" ", ""):
            miss.append("HSTS má max-age=0")
        out.append(r("dev.security_headers", "warn" if miss else "pass",
                     ("Chybí: " + ", ".join(miss) + ".") if miss else "HSTS a X-Content-Type-Options jsou nastavené."))
    if ctx.enabled("dev.staging_leak"):
        urls = [p.canonical, p.og.get("og:image", "")] + [l["abs"] for l in p.links] + [x["url"] for x in p.resources]
        urls += [u for u, _ in p.hreflang]
        leaks = sorted({urlparse(u).netloc for u in urls if u and _staging_hit(ctx, u)})
        exp = ctx.spec("dev.staging_leak").get("expect") or {}
        if isinstance(exp, dict) and exp.get("forbid_regex"):
            allow = exp.get("allow_regex")
            for m in re.finditer(exp["forbid_regex"], ctx.home.text or "", re.I):
                ctx_text = (ctx.home.text or "")[m.start(): m.end() + 80]
                if allow and re.search(allow, ctx_text, re.I):
                    continue
                leaks.append(m.group(0)[:80])
            leaks = sorted(set(leaks))
        if leaks:
            out.append(r("dev.staging_leak", "fail", f"Home odkazuje na staging: {', '.join(leaks[:5])}.", leaks))
        else:
            out.append(r("dev.staging_leak", "pass", "Home neodkazuje na žádný staging."))
    if ctx.enabled("seo.hreflang_valid"):
        out.extend(_check_hreflang(ctx))
    return out


def _check_hreflang(ctx: AuditContext) -> list[Result]:
    p = ctx.page
    if not p.hreflang:
        ctx.multilang = False
        return [r("seo.hreflang_valid", "skip", "Web nemá hreflang. Kontrola platí jen pro vícejazyčné weby.")]
    ctx.multilang = True
    problems = []
    langs = {l.lower(): u for l, u in p.hreflang}
    self_ok = any(u.rstrip("/") == ctx.final_url.rstrip("/") for u in langs.values())
    if not self_ok:
        problems.append("chybí odkaz sám na sebe")
    if "x-default" not in langs:
        problems.append("chybí x-default")
    for lang, u in list(langs.items())[:10]:
        if lang == "x-default" or u.rstrip("/") == ctx.final_url.rstrip("/"):
            continue
        resp = ctx.http.get(u, max_bytes=2_000_000)
        if not resp.ok:
            problems.append(f"{lang}: {u} vrací {resp.status}")
            continue
        other = extract(resp.text, resp.final_url)
        back = [x for _, x in other.hreflang if x.rstrip("/") == ctx.final_url.rstrip("/")]
        if not back:
            problems.append(f"{lang}: chybí zpětný odkaz")
    if not problems:
        return [r("seo.hreflang_valid", "pass", f"hreflang je v pořádku pro {len(langs)} jazyků.")]
    only_xdefault = problems == ["chybí x-default"]
    return [r("seo.hreflang_valid", "warn" if only_xdefault else "fail",
              "hreflang má chyby: " + "; ".join(problems[:5]) + ".", "",
              data={"hreflang": p.hreflang})]


# ---------------------------------------------------------------- měření ve statickém HTML

def check_analytics_static(ctx: AuditContext) -> list[Result]:
    out: list[Result] = []
    html = ctx.home.text or ""
    ga4 = sorted(set(GA4_RE.findall(html)))
    gtm = sorted(set(GTM_RE.findall(html)))
    ua_exp = ctx.spec("analytics.ua_legacy").get("expect") or {}
    ua_rx = re.compile(ua_exp["forbid_regex"]) if isinstance(ua_exp, dict) and ua_exp.get("forbid_regex") else UA_RE
    ua = sorted(set(m.group(0) for m in ua_rx.finditer(html)))
    ctx.shared["ga4_ids"], ctx.shared["gtm_ids"] = ga4, gtm
    if ctx.enabled("analytics.measurement_present"):
        expect = ctx.spec("analytics.measurement_present").get("expect")
        if isinstance(expect, dict) and expect.get("regex"):
            m = re.search(expect["regex"], html)
            st = "pass" if m else "fail"
            out.append(r("analytics.measurement_present", st,
                         "Měření je nastavené." if m else "Měřicí kód chybí.", m.group(0)[:80] if m else ""))
        elif ga4 or gtm:
            out.append(r("analytics.measurement_present", "pass",
                         f"Na stránce je {', '.join(gtm + ga4)}.", ""))
        else:
            out.append(r("analytics.measurement_present", "warn",
                         "Ve statickém HTML není GA4 ani GTM. Render ověří, jestli se nenačtou přes JS.", ""))
    if ctx.enabled("analytics.ga4_in_html"):
        out.append(r("analytics.ga4_in_html", "pass" if ga4 else "skip",
                     f"GA4 ID v HTML: {', '.join(ga4)}." if ga4 else "GA4 ID v HTML není, nejspíš je v GTM."))
    if ctx.enabled("analytics.ua_legacy"):
        out.append(r("analytics.ua_legacy", "fail" if ua else "pass",
                     f"Stránka obsahuje starý kód Universal Analytics {', '.join(ua)}. Smaž ho." if ua
                     else "Starý kód UA na stránce není."))
    return out


def check_product_schema(ctx: AuditContext) -> list[Result]:
    if not ctx.enabled("eshop.product_schema"):
        return []
    url = ctx.options.get("product_url") or _guess_product(ctx)
    if not url:
        return [r("eshop.product_schema", "manual", "Nenašel jsem produktovou stránku. Pošli URL produktu (--product-url).")]
    ctx.shared["product_url"] = url
    resp = ctx.http.get(url, max_bytes=5_000_000)
    pg = extract(resp.text, resp.final_url or url)
    types = set(pg.jsonld_types + pg.microdata_types + pg.rdfa_types)
    if "Product" in types and ("Offer" in types or "AggregateOffer" in types):
        return [r("eshop.product_schema", "pass", "Produkt má Product a Offer.", url)]
    if "Product" in types:
        return [r("eshop.product_schema", "warn", "Produkt má Product, ale chybí Offer s cenou.", url)]
    return [r("eshop.product_schema", "fail", "Produktová stránka nemá strukturovaná data Product.", url)]


def _guess_product(ctx: AuditContext) -> str:
    cands = [u for u in ctx.shared.get("sitemap_urls", []) if re.search(r"/(produkt|product|p|detail)/|-p\d+|/[^/]+-\d{3,}/?$", u)]
    if cands:
        return cands[0]
    for l in (ctx.page.links if ctx.page else []):
        if re.search(r"/(produkt|product)/", l.get("abs") or ""):
            return l["abs"]
    return ""


# ---------------------------------------------------------------- staging, cílový server, staré URL

def check_targets(ctx: AuditContext) -> list[Result]:
    out: list[Result] = []
    staging = ctx.options.get("staging_url")
    if ctx.enabled("pre.staging_protected"):
        if not staging:
            out.append(r("pre.staging_protected", "manual", "Zadej URL stagingu (--staging-url), ověřím, že nejde indexovat."))
        else:
            resp = ctx.http.get(staging, max_bytes=2_000_000)
            pg = extract(resp.text, resp.final_url or staging)
            rb = ctx.http.get(urljoin(staging, "/robots.txt"), max_bytes=100_000)
            protected = (resp.status in (401, 403) or "noindex" in (pg.robots or "").lower()
                         or "noindex" in resp.headers.get("x-robots-tag", "").lower()
                         or re.search(r"(?im)^\s*disallow:\s*/\s*$", rb.text or ""))
            out.append(r("pre.staging_protected", "pass" if protected else "fail",
                         "Staging nejde indexovat." if protected else "Staging jde indexovat. Přidej noindex nebo heslo.",
                         staging))
    if ctx.enabled("launch.staging_redirect"):
        if not staging and ctx.phase != "launch":
            out.append(r("launch.staging_redirect", "skip", "URL stagingu není zadaná (--staging-url)."))
        elif not staging:
            out.append(r("launch.staging_redirect", "manual", "Zadej URL stagingu (--staging-url), ověřím přesměrování na produkci."))
        else:
            resp = ctx.http.get(staging, follow=False, max_bytes=20_000)
            loc = resp.headers.get("location", "")
            ok = resp.status in (301, 308) and same_site(loc, ctx.final_url)
            out.append(r("launch.staging_redirect", "pass" if ok else "fail",
                         f"Staging přesměruje 301 na {loc}." if ok
                         else f"Staging vrací {resp.status} a nepřesměruje na produkci.", staging))
    if ctx.enabled("pre.target_ready"):
        ip = (ctx.options.get("target_ip") or "").split(",")[0].strip()
        if not ip:
            out.append(r("pre.target_ready", "manual", "Zadej IP cílového serveru (--target-ip), otestuji web před přepnutím DNS."))
        else:
            from .http import Http, resolve
            with resolve({ctx.host: ip, (ctx.host[4:] if ctx.host.startswith("www.") else "www." + ctx.host): ip}):
                resp = Http().get(ctx.final_url, max_bytes=2_000_000, use_cache=False)
            pg = extract(resp.text, ctx.final_url)
            if resp.error:
                out.append(r("pre.target_ready", "fail", f"Cílový server {ip} neodpovídá pro {ctx.host}. {resp.error[:120]}"))
            elif resp.ok:
                out.append(r("pre.target_ready", "pass",
                             f"Cílový server {ip} vrací pro {ctx.host} stránku „{pg.title[:60]}“.", ip))
            else:
                out.append(r("pre.target_ready", "fail", f"Cílový server {ip} vrací pro {ctx.host} HTTP {resp.status}.", ip))
    out.extend(_check_old_urls(ctx))
    return out


def _load_old(ctx: AuditContext) -> tuple[list[str], dict]:
    urls: list[str] = []
    f = ctx.state_dir / "old-urls.json"
    if f.is_file():
        try:
            urls = json.loads(f.read_text(encoding="utf-8")).get("urls", [])
        except Exception:  # noqa: BLE001
            urls = []
    mapping: dict[str, str] = {}
    mf = ctx.state_dir / "redirect-map.csv"
    if mf.is_file():
        import csv
        with mf.open(encoding="utf-8") as fh:
            for row in csv.reader(fh):
                if len(row) >= 2 and row[0].startswith("http"):
                    mapping[row[0].strip()] = row[1].strip()
    return urls, mapping


def _check_old_urls(ctx: AuditContext) -> list[Result]:
    out: list[Result] = []
    ids = [i for i in ("pre.redirect_map", "launch.old_urls_redirect", "post.old_urls_all") if ctx.enabled(i)]
    if not ids:
        return out
    urls, mapping = _load_old(ctx)
    if not urls:
        for i in ids:
            out.append(r(i, "skip", "Chybí inventář starých URL (old-urls.json). Vytvoř ho ve fázi pre příkazem inventory."))
        return out
    if "pre.redirect_map" in ids:
        missing = [u for u in urls if u not in mapping]
        if not mapping:
            out.append(r("pre.redirect_map", "manual",
                         f"Starý web má {len(urls)} URL. Chybí mapa přesměrování redirect-map.csv (stará URL, nová URL)."))
        elif missing:
            out.append(r("pre.redirect_map", "fail", f"{len(missing)} z {len(urls)} starých URL nemá cíl v mapě 301.",
                         data={"sample": missing[:20]}))
        else:
            out.append(r("pre.redirect_map", "pass", f"Všech {len(urls)} starých URL má cíl v mapě 301."))
    for cid, sample in (("launch.old_urls_redirect", 50), ("post.old_urls_all", 2000)):
        if cid not in ids:
            continue
        test = urls if len(urls) <= sample else random.sample(urls, sample)
        bad = []
        for u in test:
            resp = ctx.http.get(u, follow=True, max_bytes=50_000)
            first = resp.history[0][1] if resp.history else resp.status
            target = mapping.get(u)
            if resp.status != 200:
                bad.append((u, first, resp.status))
            elif resp.history and first not in (301, 308):
                bad.append((u, first, "dočasné přesměrování"))
            elif target and resp.final_url.rstrip("/") != target.rstrip("/"):
                bad.append((u, first, f"cíl {resp.final_url}, mapa {target}"))
            elif not resp.history and not same_site(u, ctx.final_url):
                bad.append((u, resp.status, "bez přesměrování"))
        if bad:
            out.append(r(cid, "fail", f"{len(bad)} z {len(test)} testovaných starých URL nevede 301 na platnou stránku.",
                         data={"sample": [list(x) for x in bad[:20]]}))
        else:
            out.append(r(cid, "pass", f"Všech {len(test)} testovaných starých URL vede 301 na platnou stránku."))
    return out


def check_trailing_slash(ctx: AuditContext) -> list[Result]:
    if not ctx.enabled("seo.trailing_slash"):
        return []
    sample = [u for u in ctx.shared.get("sitemap_urls", []) if urlparse(u).path.strip("/") and "?" not in u][:3]
    if not sample:
        return [r("seo.trailing_slash", "skip", "V sitemapě není vhodná podstránka pro test lomítka.")]
    problems, ok = [], []
    for u in sample:
        path = urlparse(u).path
        if re.search(r"\.[a-z0-9]{2,5}$", path, re.I):
            continue
        alt = u[:-1] if u.endswith("/") else u + "/"
        resp = ctx.http.get(alt, follow=False, max_bytes=500_000)
        loc = resp.headers.get("location", "")
        if resp.status in (301, 308):
            ok.append(f"{alt} → {loc}")
        elif resp.status == 200:
            can = extract(resp.text, alt).canonical
            if can and can.rstrip("/") == u.rstrip("/") and can != alt:
                ok.append(f"{alt}: 200 s canonical na {can}")
            else:
                problems.append(f"{alt}: 200 bez přesměrování a bez canonical")
        elif resp.status in (302, 307):
            problems.append(f"{alt}: dočasné přesměrování {resp.status}")
        elif resp.status == 404:
            ok.append(f"{alt}: 404")
    if not ok and not problems:
        return [r("seo.trailing_slash", "skip", "URL ze sitemapy mají příponu souboru, test lomítka nemá smysl.")]
    if problems:
        return [r("seo.trailing_slash", "fail",
                  "URL s lomítkem i bez něj vrací obsah. Vznikají duplicitní stránky.", "; ".join(problems))]
    return [r("seo.trailing_slash", "pass", "Lomítko na konci URL je konzistentní.", "; ".join(ok[:2]))]


def check_feeds(ctx: AuditContext) -> list[Result]:
    if not ctx.enabled("eshop.feeds"):
        return []
    exp = ctx.spec("eshop.feeds").get("expect") or {}
    if not isinstance(exp, dict) or not exp.get("url"):
        return []
    url = urljoin(ctx.origin + "/", exp["url"].lstrip("/"))
    resp = ctx.http.get(url, max_bytes=262_144)
    rx = exp.get("expect_regex")
    if not resp.ok:
        return [r("eshop.feeds", "fail", f"Feed vrací {resp.status}.", url)]
    if rx and not re.search(rx, resp.text or ""):
        return [r("eshop.feeds", "fail", "Feed nemá očekávaný obsah. Může se ještě generovat.", url)]
    foreign = [h for h in set(urlparse(u).netloc for u in re.findall(r"https?://[^\s<\"']+", resp.text or "")[:500])
               if any(re.search(p, h, re.I) for p in ctx.plan.staging_patterns)]
    if foreign:
        return [r("eshop.feeds", "fail", f"Feed obsahuje URL stagingu: {', '.join(foreign[:3])}.", url)]
    return [r("eshop.feeds", "pass", "Feed vrací produkty s produkčními URL.", url)]


ALL_CHECKS = [check_home, check_https_and_hosts, check_404, check_robots_sitemap, check_meta,
              check_trailing_slash, check_analytics_static, check_product_schema, check_feeds, check_targets]
