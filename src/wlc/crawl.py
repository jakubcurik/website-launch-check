"""Procházení webu a kontrola odkazů (docs/spec/02-prochazeni-webu.md).

Procházení dělá Scrapling (Spider + FetcherSession na curl_cffi, SitemapSpider pro sitemapy).
Vlastní kód jen směruje odkazy a vyhodnocuje posbíraná data.

Veřejné funkce:
- run_crawl(ctx) -> list[Result]: projde web ctx.final_url a vrátí výsledky kontrol links.*,
  content.*, seo.sitemap_urls_ok, dev.no_5xx_sample, seo.title_unique a seo.description_unique.
- inventory(url, ctx, max_pages) -> list[str]: inventář URL starého webu pro mapu 301.
- collect_sitemap_urls(url, ctx) -> list[str]: všechny URL ze sitemap webu.
"""

from __future__ import annotations

import base64
import csv
import json
import logging
import re
import socket
import time
import warnings
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit, urlunsplit

import anyio
import requests
from protego import Protego
from scrapling.fetchers import FetcherSession
from scrapling.spiders import Request, SitemapSpider, Spider

from . import profiles
from .context import AuditContext
from .htmlutil import extract
from .http import AUDIT_UA
from .results import Result, r

# --------------------------------------------------------------------------- konstanty

KNOWN_IDS = (
    "seo.sitemap_urls_ok", "dev.no_5xx_sample", "seo.title_unique", "seo.description_unique",
    "links.internal_broken", "links.internal_redirect", "links.redirect_chain", "links.to_noindex",
    "links.anchor_missing", "links.placeholder", "links.old_domain", "links.old_url_unmapped",
    "links.foreign_platform_path", "links.staging", "links.http_own", "links.resource_broken",
    "links.resource_mixed", "links.resource_external_upload", "links.external_broken",
    "links.external_blocked", "links.orphan", "links.not_in_sitemap", "links.depth",
    "content.placeholder_text", "content.test_contacts",
)
# Kontroly, které data z procházení jen čtou (spustí procházení, ale výsledek vrací jiný modul).
CONSUMER_IDS = ("seo.h1_single",)

DEFAULT_EXCLUDE = [
    r"(?i)log-?out|odhlasit|odhlaseni",
    r"(?i)add[-_]to[-_]cart",
    r"(?i)/action/",
    r"(?i)[?&]akce=",
    r"(?i)\bcart\b",
    r"(?i)\bcheckout\b",
    r"(?i)/wp-admin",
    r"(?i)/admin(?:/|$|\?)",
]
DEFAULT_FACETS = {"sort", "order", "orderby", "filter", "filters", "limit", "per_page"}
PAGE_PARAMS = {"page", "p", "paged", "pg", "strana", "stranka"}
MAX_PAGINATION = 20

FILE_EXT = {
    "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "odt", "ods", "rtf", "csv", "txt",
    "zip", "rar", "7z", "gz", "tar", "jpg", "jpeg", "png", "gif", "webp", "avif", "svg",
    "ico", "bmp", "tif", "tiff", "mp4", "webm", "mov", "avi", "mp3", "wav", "ogg", "m4a",
    "css", "js", "mjs", "json", "xml", "ics", "woff", "woff2", "ttf", "otf", "eot", "apk",
    "exe", "dmg", "epub",
}
NAVLIKE = {"nav", "header", "footer"}
AREA_RANK = {"nav": 0, "header": 1, "footer": 2, "main": 3, "other": 4}
AREA_CZ = {"nav": "v menu", "header": "v hlavičce", "footer": "v patičce", "main": "v obsahu",
           "other": "mimo hlavní části stránky"}
KIND_CZ = {"a": "Odkaz", "img": "Obrázek", "css": "Soubor CSS", "js": "Skript", "media": "Video nebo zvuk",
           "iframe": "Rámec iframe", "preload": "Přednačtený soubor", "file": "Soubor", "jsonld": "URL v JSON-LD",
           "canonical": "Canonical", "og:image": "Obrázek og:image", "hreflang": "Hreflang",
           "redirect": "Přesměrování"}
CHECKED_RESOURCE_KINDS = {"img", "css", "js", "media", "preload", "iframe", "file"}

PLACEHOLDER_PATTERNS = [
    ("lorem ipsum", re.compile(r"lorem\s+ipsum", re.I)),
    ("dolor sit amet", re.compile(r"dolor\s+sit\s+amet", re.I)),
    ("TODO", re.compile(r"\bTODO\b")),
    ("XXX", re.compile(r"\bXXX\b")),
    ("test test", re.compile(r"\btest\s+test\b", re.I)),
    ("[doplnit]", re.compile(r"\[\s*doplnit[^\]]*\]|(?-i:\bDOPLNIT\b)|\bdoplnit\s+(?:text|obsah|popis|údaje)\b", re.I)),
    ("example.com", re.compile(r"\bexample\.(?:com|org|net)\b", re.I)),
]
TEST_EMAIL_DOMAINS = {"example.com", "example.org", "example.net", "test.com", "test.cz", "mailinator.com",
                      "yopmail.com", "localhost", "domain.com", "domena.cz", "email.cz.test"}
TEST_EMAIL_LOCAL_RE = re.compile(r"^(?:test|testing|tester|asdf|foo|bar)\d*$", re.I)
TEST_PHONES = {"123456789", "987654321"}
PHONE_RE = re.compile(r"(?<![\d+])(?:\+|00)?(?:420[\s\u00a0]?)?\d{3}[\s\u00a0]?\d{3}[\s\u00a0]?\d{3}(?!\d)")
ID_RE = re.compile(r"""\b(?:id|name)\s*=\s*["']([^"']+)["']""", re.I)
EMPTY_HREF_RE = re.compile(r"""<a\b[^>]*\bhref\s*=\s*(?:""|'')""", re.I)
META_CHARSET_RE = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?([A-Za-z0-9_-]+)""", re.I)

CDN_HOSTS = [
    r"cloudfront\.net$", r"cloudinary\.com$", r"imgix\.net$", r"akamaized\.net$", r"akamaihd\.net$",
    r"fastly\.net$", r"googleusercontent\.com$", r"gstatic\.com$", r"ggpht\.com$", r"ytimg\.com$",
    r"(^|\.)wp\.com$", r"jsdelivr\.net$", r"unpkg\.com$", r"cdnjs\.cloudflare\.com$", r"b-cdn\.net$",
    r"website-files\.com$", r"shoptet\.cz$", r"myshoptet\.com$", r"vimeocdn\.com$", r"fbcdn\.net$",
    r"cdninstagram\.com$", r"twimg\.com$", r"ctfassets\.net$", r"sanity\.io$", r"storyblok\.com$",
    r"amazonaws\.com$", r"azureedge\.net$", r"bunny\.net$", r"googleapis\.com$",
]

MAX_RESULTS_PER_ID = 25
MAX_SOURCES = 5
MAX_HTML_BYTES = 5_000_000
EXTERNAL_TIMEOUT = 10

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- pomocné funkce

def norm_url(u: str) -> str:
    """Normalizuje URL: malý host, bez výchozího portu a fragmentu. Jen http(s), jinak ''."""
    try:
        s = urlsplit((u or "").strip())
        scheme = s.scheme.lower()
        if scheme not in ("http", "https"):
            return ""
        host = (s.hostname or "").lower()
        if not host:
            return ""
        port = s.port
    except ValueError:
        return ""
    default = 80 if scheme == "http" else 443
    netloc = host if port in (None, default) else f"{host}:{port}"
    path = (s.path or "/").replace(" ", "%20")
    return urlunsplit((scheme, netloc, path, s.query, ""))


def _site_key(host: str) -> str:
    host = (host or "").lower()
    return host[4:] if host.startswith("www.") else host


def _host(u: str) -> str:
    try:
        return (urlsplit(u).hostname or "").lower()
    except ValueError:
        return ""


def _host_match(host: str, domains) -> bool:
    """Host je doména ze seznamu nebo její subdoména (bez ohledu na www)."""
    h = _site_key(host)
    for d in domains:
        d = _site_key(d.strip().lower())
        if d and (h == d or h.endswith("." + d)):
            return True
    return False


def _is_file(u: str) -> bool:
    path = urlsplit(u).path
    last = path.rsplit("/", 1)[-1]
    if "." not in last:
        return False
    return last.rsplit(".", 1)[-1].lower() in FILE_EXT


def path_template(u: str) -> str:
    """Šablona cesty: segment s číslicí → {n}, poslední segment víceúrovňové cesty → {s}.

    Názvy parametrů dotazu jsou součást šablony. Jednoúrovňové cesty (/kontakt) zůstanou beze změny.
    """
    s = urlsplit(u)
    segs = [x for x in s.path.split("/") if x]
    out = []
    for i, seg in enumerate(segs):
        if re.search(r"\d", seg):
            out.append("{n}")
        elif i == len(segs) - 1 and len(segs) >= 2:
            out.append("{s}")
        else:
            out.append(seg.lower())
    tpl = "/" + "/".join(out)
    if segs and s.path.endswith("/"):
        tpl += "/"
    if s.query:
        names = sorted({k.lower() for k, _ in parse_qsl(s.query, keep_blank_values=True)})
        tpl += "?" + "&".join(names)
    return tpl


def _short(u: str, base: str = "", limit: int = 90) -> str:
    """Interní URL zkrátí na cestu, dlouhé URL ořízne."""
    out = u
    if base and _site_key(_host(u)) == _site_key(_host(base)) and urlsplit(u).scheme == urlsplit(base).scheme:
        s = urlsplit(u)
        out = s.path + (("?" + s.query) if s.query else "")
    return out if len(out) <= limit else out[: limit - 1] + "…"


def _n(n: int) -> str:
    """Číslo s mezerou mezi tisíci (1 240)."""
    return f"{n:,}".replace(",", "\u00a0")


def _pl(n: int, one: str, few: str, many: str) -> str:
    if n == 1:
        return one
    if 2 <= n <= 4:
        return few
    return many


def _na(n: int) -> str:
    """„na 1 stránce“ / „na 1 240 stránkách“."""
    return f"na {_n(n)} " + ("stránce" if n == 1 else "stránkách")


def _stranek(n: int) -> str:
    return f"{_n(n)} " + _pl(n, "stránka", "stránky", "stránek")


def _decode(body: bytes, ctype: str, fallback: str) -> str:
    m = re.search(r"charset=([\w-]+)", ctype or "", re.I)
    enc = m.group(1) if m else None
    if not enc:
        mm = META_CHARSET_RE.search(body[:4096])
        enc = mm.group(1).decode("ascii", "ignore") if mm else (fallback or "utf-8")
    try:
        return body.decode(enc, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def _noindex(value: str) -> bool:
    v = (value or "").lower()
    return "noindex" in v or re.search(r"\bnone\b", v) is not None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _start(spider):
    """Spustí spider. curl_cffi na Windows varuje kvůli smyčce Proactor, varování nic nemění."""
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=r"(?s).*Proactor event loop")
        return spider.start()


# --------------------------------------------------------------------------- analýza stránky (vlákno)

def _analyze(html: str, url: str) -> dict:
    """Parsování jedné stránky. Běží ve vlákně mimo smyčku událostí."""
    p = extract(html, url, with_text=True)
    text = p.text
    p.text = ""
    hits = []
    for label, rx in PLACEHOLDER_PATTERNS:
        m = rx.search(text)
        if m:
            a, b = max(0, m.start() - 40), min(len(text), m.end() + 40)
            hits.append((label, text[a:b].strip()))
    phones = set()
    for ln in p.links:
        if ln["href"].lower().startswith("tel:"):
            phones.add(unquote(ln["href"][4:]).strip())
    for m in PHONE_RE.finditer(text):
        phones.add(m.group(0).strip())
    return {
        "page": p,
        "ids": set(ID_RE.findall(html)),
        "empty_href": len(EMPTY_HREF_RE.findall(html)),
        "hits": hits,
        "phones": sorted(phones),
    }


def _phone_digits(p: str) -> str:
    d = re.sub(r"\D", "", p)
    if d.startswith("00420"):
        d = d[5:]
    elif d.startswith("420") and len(d) == 12:
        d = d[3:]
    return d


def _is_test_phone(p: str) -> bool:
    d = _phone_digits(p)
    return len(d) == 9 and (d in TEST_PHONES or len(set(d)) == 1)


# --------------------------------------------------------------------------- sitemapy

class _SitemapCollector(SitemapSpider):
    """Načte všechny URL ze sitemap (robots.txt, sitemap index, vnořené indexy, gzip)."""

    name = "wlc-sitemap"
    logging_level = logging.CRITICAL
    concurrent_requests = 2

    def __init__(self, sitemap_urls: list[str], headers: dict, limit: int = 100_000):
        self.sitemap_urls = sitemap_urls
        self._headers = headers
        self._limit = limit
        self.urls: list[str] = []
        self.fetched: list[tuple[str, int]] = []
        super().__init__()

    def configure_sessions(self, manager) -> None:
        manager.add("default", FetcherSession(impersonate="chrome", headers=dict(self._headers),
                                              follow_redirects=True, timeout=20, retries=2))

    async def _parse_sitemap(self, response):
        self.fetched.append((response.url, response.status))
        if response.status != 200:
            return
        async for item in super()._parse_sitemap(response):
            yield item

    def _dispatch(self, response, url, rules):
        if len(self.urls) < self._limit:
            self.urls.append(url.strip())
        return None

    async def is_blocked(self, response) -> bool:
        return response.status == 429


def _headers(ctx: AuditContext) -> dict:
    h = {"User-Agent": AUDIT_UA, "Accept-Language": "cs-CZ,cs;q=0.9,en;q=0.8"}
    auth = ctx.options.get("auth")
    if auth and len(auth) == 2:
        token = base64.b64encode(f"{auth[0]}:{auth[1]}".encode()).decode()
        h["Authorization"] = f"Basic {token}"
    return h


def collect_sitemap_urls(url: str, ctx: AuditContext) -> list[str]:
    """Všechny URL ze sitemap webu: Sitemap: z robots.txt, /sitemap.xml, /sitemap_index.xml."""
    s = urlsplit(norm_url(url) or url)
    origin = f"{s.scheme}://{s.netloc}"
    spider = _SitemapCollector([origin + "/robots.txt", origin + "/sitemap.xml", origin + "/sitemap_index.xml"],
                               _headers(ctx))
    try:
        _start(spider)
    except Exception as e:  # noqa: BLE001
        log.warning("sitemap: %s", e)
    seen, out = set(), []
    for u in spider.urls:
        n = norm_url(u)
        if n and n not in seen:
            seen.add(n)
            out.append(n)
    return out


def _sitemap_for_ctx(ctx: AuditContext) -> list[str]:
    cached = ctx.shared.get("sitemap_urls")
    if isinstance(cached, list):
        return [n for n in (norm_url(u) for u in cached) if n]
    urls = collect_sitemap_urls(ctx.final_url, ctx)
    ctx.shared["sitemap_urls"] = urls
    return urls


# --------------------------------------------------------------------------- procházení

@dataclass
class _Cfg:
    base: str
    max_pages: int = 2000
    concurrency: int = 4
    tpl_cap: int = 50
    resource_max: int = 5000
    check_resources: bool = True
    quick: bool = False
    exclude: list = field(default_factory=list)
    facets: set = field(default_factory=set)
    headers: dict = field(default_factory=dict)
    start_delay: float = 0.25
    sitemap: list = field(default_factory=list)
    old_seeds: list = field(default_factory=list)


class _SiteSpider(Spider):
    name = "wlc-crawl"
    logging_level = logging.CRITICAL
    crawl_strategy = "bfs"
    autothrottle_enabled = True
    autothrottle_max_delay = 30.0
    autothrottle_block_backoff = False  # 404 a 301 nejsou blokace, ústup řídí _Crawler.on_status
    max_blocked_retries = 2

    def __init__(self, crawler: "_Crawler"):
        self._c = crawler
        crawler.spider = self
        self.concurrent_requests = crawler.cfg.concurrency
        self.autothrottle_target_concurrency = float(crawler.cfg.concurrency)
        self.autothrottle_start_delay = crawler.cfg.start_delay
        super().__init__()

    def configure_sessions(self, manager) -> None:
        manager.add("default", FetcherSession(impersonate="chrome", headers=dict(self._c.cfg.headers),
                                              follow_redirects=False, timeout=20, retries=2, retry_delay=1))

    async def start_requests(self):
        for req in self._c.seed_requests():
            yield req

    async def parse(self, response):
        for req in await self._c.on_page(response):
            yield req

    async def parse_resource(self, response):
        for req in self._c.on_resource(response):
            yield req

    async def is_blocked(self, response) -> bool:
        return self._c.on_status(response)

    async def on_error(self, request, error) -> None:
        self._c.on_error(request, error)


class _Crawler:
    """Stav procházení: stránky, zdroje, hrany odkazů a směrování nových URL."""

    def __init__(self, cfg: _Cfg, robots: Optional[Protego] = None):
        self.cfg = cfg
        self.robots = robots
        self.base_key = _site_key(_host(cfg.base))
        self.sitemap_set = set(cfg.sitemap)
        self.spider: Optional[_SiteSpider] = None
        self.pages: dict[str, dict] = {}
        self.resources: dict[str, dict] = {}
        self.ids: dict[str, set] = {}
        self.edges: list[tuple] = []          # (source, target, raw, text, area, kind)
        self.anchors: list[tuple] = []        # (source, target, frag, text, area)
        self.placeholders: list[tuple] = []   # (source, href, text, area)
        self.text_hits: list[tuple] = []      # (source, label, snippet)
        self.contacts: list[tuple] = []       # (source, "email"|"phone", value)
        self.files: set[str] = set()
        self.skipped: dict[str, str] = {}
        self.enq_pages: set[str] = set()
        self.enq_res: set[str] = set()
        self.tpl_count: Counter = Counter()
        self.tpl_capped: Counter = Counter()
        self.truncated = False
        self.res_truncated = False
        self.blocked = False
        self.slowed = False
        self._consec = 0

    # --- směrování

    def internal(self, u: str) -> bool:
        return _site_key(_host(u)) == self.base_key

    def skip_reason(self, u: str) -> str:
        for rx in self.cfg.exclude:
            if rx.search(u):
                return "excluded"
        s = urlsplit(u)
        for k, v in parse_qsl(s.query, keep_blank_values=True):
            kl = k.lower()
            if kl in self.cfg.facets or kl.startswith("filter"):
                return "facet"
            if kl in PAGE_PARAMS and v.isdigit() and int(v) > MAX_PAGINATION:
                return "pagination"
        m = re.search(r"/(?:page|strana|stranka)/(\d+)/?$", s.path, re.I)
        if m and int(m.group(1)) > MAX_PAGINATION:
            return "pagination"
        return ""

    def enqueue_page(self, u: str, depth: int, bypass_cap: bool, seed: str = "", priority: Optional[int] = None):
        if u in self.enq_pages:
            return None
        if len(self.enq_pages) >= self.cfg.max_pages:
            self.truncated = True
            self.skipped.setdefault(u, "limit")
            return None
        if not bypass_cap:
            tpl = path_template(u)
            if self.tpl_count[tpl] >= self.cfg.tpl_cap:
                self.tpl_capped[tpl] += 1
                self.skipped[u] = "template"
                return None
            self.tpl_count[tpl] += 1
        self.enq_pages.add(u)
        self.skipped.pop(u, None)
        prio = priority if priority is not None else max(-40, 10 - depth)
        return Request(u, priority=prio, meta={"url": u, "depth": depth, "seed": seed})

    def route_resource(self, u: str, kind: str):
        if not self.cfg.check_resources or u in self.enq_res or u in self.enq_pages:
            return None
        if "/cdn-cgi/" in u:  # cesty spravované Cloudflare, robotům odpovídají jinak než prohlížeči
            return None
        if len(self.enq_res) >= self.cfg.resource_max:
            self.res_truncated = True
            return None
        self.enq_res.add(u)
        return Request(u, callback=self.spider.parse_resource, priority=-100, method="HEAD",
                       follow_redirects=True, meta={"url": u, "kind": kind})

    def route_link(self, tgt: str, depth: int, area: str, source: str):
        if not self.internal(tgt):
            return None
        if self.cfg.quick and area != "redirect" and not (source == self.cfg.base and area in NAVLIKE):
            return None
        if tgt in self.enq_pages or tgt in self.enq_res or tgt in self.skipped:
            return None
        reason = self.skip_reason(tgt)
        if reason:
            self.skipped[tgt] = reason
            return None
        if _is_file(tgt):
            self.files.add(tgt)
            return self.route_resource(tgt, "file")
        bypass = area in NAVLIKE or area == "redirect" or tgt in self.sitemap_set
        return self.enqueue_page(tgt, depth + 1, bypass)

    def seed_requests(self):
        base = self.cfg.base
        reqs = [self.enqueue_page(base, 0, True, seed="home", priority=20)]
        reserve = max(1, self.cfg.max_pages // 5)
        sm = [u for u in self.cfg.sitemap if self.internal(u) and u != base]
        if self.cfg.quick and len(sm) > 50:
            step = len(sm) / 50
            sm = [sm[int(i * step)] for i in range(50)]
        budget = max(0, self.cfg.max_pages - reserve)
        for u in sm:
            if len(self.enq_pages) >= budget:
                self.truncated = True
                break
            if self.skip_reason(u):
                self.skipped[u] = self.skip_reason(u)
                continue
            reqs.append(self.enqueue_page(u, 2, True, seed="sitemap", priority=8))
        old_budget = len(self.enq_pages) + max(1, self.cfg.max_pages // 10)
        for u in self.cfg.old_seeds:
            if len(self.enq_pages) >= old_budget:
                break
            if not self.internal(u) or self.skip_reason(u) or _is_file(u):
                continue
            reqs.append(self.enqueue_page(u, 5, True, seed="old", priority=0))
        return [x for x in reqs if x is not None]

    # --- odpovědi

    def on_status(self, response) -> bool:
        """Sleduje blokace (429, 403). Vrací True, pokud má Scrapling požadavek zopakovat."""
        st = response.status
        if st in (403, 429):
            self._consec += 1
        else:
            self._consec = 0
        sp = self.spider
        if self._consec >= 3 and not self.slowed and sp is not None:
            self.slowed = True
            sp.concurrent_requests = 1
            sp.download_delay = max(sp.download_delay, 2.0)
        if self._consec >= 12 and not self.blocked and sp is not None:
            self.blocked = True
            try:
                sp.pause()
            except RuntimeError:
                pass
        hdrs = {str(k).lower(): v for k, v in (response.headers or {}).items()}
        retry = st == 429 or (st == 503 and "retry-after" in hdrs)
        if retry:
            req = response.request
            meta = getattr(req, "meta", {}) or {}
            u = meta.get("url") or norm_url(response.url)
            target = self.resources if "kind" in meta else self.pages
            target.setdefault(u, {"url": u, "status": st, "type": hdrs.get("content-type", ""),
                                  "depth": meta.get("depth", 0), "seed": meta.get("seed", "")})
        return retry

    def on_error(self, request, error) -> None:
        meta = getattr(request, "meta", {}) or {}
        u = meta.get("url") or request.url
        err = f"{type(error).__name__}: {str(error)[:200]}"
        if "kind" in meta:
            self.resources[u] = {"url": u, "status": None, "kind": meta["kind"], "error": err}
        else:
            self.pages[u] = {"url": u, "status": None, "error": err, "depth": meta.get("depth", 0),
                             "seed": meta.get("seed", "")}

    def on_resource(self, response) -> list:
        meta = response.request.meta
        u = meta["url"]
        st = response.status
        if st in (405, 501) and not meta.get("get"):
            self.resources[u] = {"url": u, "status": st, "kind": meta["kind"]}
            return [Request(u, callback=self.spider.parse_resource, priority=-100, dont_filter=True,
                            follow_redirects=True, headers={"Range": "bytes=0-65535"},
                            meta={"url": u, "kind": meta["kind"], "get": True})]
        hdrs = {str(k).lower(): v for k, v in (response.headers or {}).items()}
        self.resources[u] = {"url": u, "status": 200 if st == 206 else st, "kind": meta["kind"],
                             "type": hdrs.get("content-type", ""), "final": norm_url(response.url)}
        return []

    async def on_page(self, response) -> list:
        req = response.request
        meta = req.meta
        url = meta.get("url") or norm_url(response.url)
        depth = meta.get("depth", 0)
        st = response.status
        hdrs = {str(k).lower(): str(v) for k, v in (response.headers or {}).items()}
        ctype = hdrs.get("content-type", "")
        rec: dict[str, Any] = {"url": url, "status": st, "type": ctype, "depth": depth, "seed": meta.get("seed", ""),
                               "x_robots": hdrs.get("x-robots-tag", "")}
        if self.robots is not None:
            try:
                rec["disallowed"] = not self.robots.can_fetch(url, "*")
            except Exception:  # noqa: BLE001
                rec["disallowed"] = False
        self.pages[url] = rec
        out = []
        if 300 <= st < 400:
            loc = hdrs.get("location", "")
            tgt = norm_url(urljoin(url, loc)) if loc else ""
            rec["location"] = tgt or loc
            if tgt:
                self.edges.append((url, tgt, loc, "", "", "redirect"))
                rq = self.route_link(tgt, depth - 1, "redirect", url) if self.internal(tgt) else None
                if rq is not None:
                    out.append(rq)
            return out
        body = response.body or b""
        is_html = "html" in ctype.lower() or (not ctype and body.lstrip()[:1] == b"<")
        if st != 200 or not is_html:
            return out
        if len(body) > MAX_HTML_BYTES:
            rec["note"] = "HTML přes 5 MB, nečteno"
            return out
        html = _decode(body, ctype, getattr(response, "encoding", "utf-8"))
        a = await anyio.to_thread.run_sync(_analyze, html, url)
        p = a["page"]
        rec.update({
            "html": True, "title": p.title, "description": p.description, "h1": len(p.h1),
            "canonical": norm_url(p.canonical) if p.canonical else "", "robots": p.robots,
            "og_image": p.og.get("og:image", ""), "hreflang": len(p.hreflang), "links": len(p.links),
            "emails": p.emails[:20], "phones": a["phones"][:20],
        })
        self.ids[url] = a["ids"]
        for label, snippet in a["hits"]:
            self.text_hits.append((url, label, snippet))
        for e in p.emails:
            self.contacts.append((url, "email", e))
        for ph in a["phones"]:
            self.contacts.append((url, "phone", ph))
        empty_left = a["empty_href"]
        for ln in p.links:
            href, text, area = ln["href"], ln["text"], ln["area"]
            low = href.lower()
            if href == "" or href == "#" or low.startswith("javascript:"):
                if href == "":
                    if empty_left <= 0:
                        continue  # <a> bez atributu href není odkaz
                    empty_left -= 1
                if text:
                    self.placeholders.append((url, href, text, area))
                continue
            if low.startswith(("mailto:", "tel:", "sms:", "data:", "callto:", "skype:", "whatsapp:")):
                continue
            if href.startswith("#"):
                if len(href) > 1:
                    self.anchors.append((url, url, unquote(href[1:]), text, area))
                continue
            tgt = norm_url(ln["abs"])
            if not tgt:
                continue
            self.edges.append((url, tgt, href, text, area, "a"))
            frag = urlsplit(ln["abs"]).fragment
            if frag:
                self.anchors.append((url, tgt, unquote(frag), text, area))
            rq = self.route_link(tgt, depth, area, url)
            if rq is not None:
                out.append(rq)
        for res in p.resources:
            kind = res["kind"]
            u = norm_url(res["url"])
            if not u:
                continue
            self.edges.append((url, u, res["url"], "", "", kind))
            if kind in CHECKED_RESOURCE_KINDS and kind != "iframe" and self.internal(u) and not self.cfg.quick:
                rq = self.route_resource(u, kind)
                if rq is not None:
                    out.append(rq)
        if p.canonical:
            self.edges.append((url, rec["canonical"] or p.canonical, p.canonical, "", "head", "canonical"))
        og = p.og.get("og:image", "")
        if og:
            self.edges.append((url, norm_url(urljoin(url, og)) or og, og, "", "head", "og:image"))
        for lang, href in p.hreflang:
            self.edges.append((url, norm_url(href) or href, href, lang, "head", "hreflang"))
        return out

    def run(self) -> dict:
        t0 = time.monotonic()
        spider = _SiteSpider(self)
        stats = None
        try:
            res = _start(spider)
            stats = res.stats
        except Exception as e:  # noqa: BLE001
            log.warning("crawl: %s", e)
        return {"duration_s": round(time.monotonic() - t0, 1),
                "requests": getattr(stats, "requests_count", None) if stats else None}

    # --- vyhodnocení

    def chain(self, u: str, max_hops: int = 10) -> tuple[list, str, Any]:
        """Řetěz přesměrování: (hops, výsledná URL, stav). Stav 'loop' = smyčka, None = neznámý."""
        hops: list[str] = []
        seen: set[str] = set()
        cur = u
        while True:
            rec = self.pages.get(cur)
            if rec is None:
                res = self.resources.get(cur)
                return hops, cur, (res or {}).get("status")
            st = rec.get("status")
            if st and 300 <= st < 400 and rec.get("location"):
                if cur in seen or len(hops) >= max_hops:
                    return hops, cur, "loop"
                seen.add(cur)
                hops.append(cur)
                cur = rec["location"]
                continue
            return hops, cur, st

    def status_of(self, u: str) -> tuple[Any, str]:
        if u in self.pages:
            return self.pages[u].get("status"), self.pages[u].get("error", "")
        if u in self.resources:
            return self.resources[u].get("status"), self.resources[u].get("error", "")
        if u in self.skipped:
            return None, "nezkontrolováno: " + self.skipped[u]
        return None, ""


# --------------------------------------------------------------------------- externí odkazy

def _probe_external(sess: requests.Session, u: str) -> dict:
    try:
        resp = sess.head(u, allow_redirects=True, timeout=EXTERNAL_TIMEOUT)
        st = resp.status_code
        final = resp.url
        if st >= 400 and st not in (410, 429):
            g = sess.get(u, allow_redirects=True, timeout=EXTERNAL_TIMEOUT, stream=True)
            try:
                next(g.iter_content(65536), b"")
            finally:
                g.close()
            st, final = g.status_code, g.url
        return {"status": st, "final": final}
    except requests.exceptions.SSLError as e:
        return {"status": None, "error": f"SSL: {str(e)[:150]}"}
    except requests.exceptions.ConnectionError as e:
        msg = str(e)
        if re.search(r"NameResolution|getaddrinfo|Name or service not known|nodename nor servname", msg):
            return {"status": None, "error": "dns"}
        return {"status": None, "error": f"spojení: {msg[:150]}"}
    except requests.exceptions.Timeout:
        return {"status": None, "error": f"timeout {EXTERNAL_TIMEOUT} s"}
    except Exception as e:  # noqa: BLE001
        return {"status": None, "error": f"{type(e).__name__}: {str(e)[:150]}"}


def check_external(urls: list[str], workers: int = 8) -> dict[str, dict]:
    """Ověří externí URL. Každý host prochází jedno vlákno postupně, hosty běží souběžně."""
    by_host: dict[str, list[str]] = defaultdict(list)
    for u in urls:
        by_host[_host(u)].append(u)

    def job(item):
        host, items = item
        try:
            socket.getaddrinfo(host, None)
        except OSError:
            return {u: {"status": None, "error": "dns"} for u in items}
        out = {}
        streak = 0
        with requests.Session() as s:
            s.headers.update({"User-Agent": AUDIT_UA, "Accept": "*/*", "Accept-Language": "cs-CZ,cs;q=0.9,en;q=0.8"})
            for u in items:
                if streak >= 3:
                    out[u] = {"status": None, "error": "nezkontrolováno: host blokuje"}
                    continue
                res = _probe_external(s, u)
                streak = streak + 1 if res.get("status") in (403, 429, 999) else 0
                out[u] = res
        return out

    results: dict[str, dict] = {}
    if not by_host:
        return results
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for part in ex.map(job, by_host.items()):
            results.update(part)
    return results


# --------------------------------------------------------------------------- výsledky

class _Out:
    def __init__(self, ctx: AuditContext, c: _Crawler, base: str):
        self.ctx = ctx
        self.c = c
        self.base = base
        self.results: list[Result] = []
        self.html_pages = sum(1 for p in c.pages.values() if p.get("html"))
        self.note = ""
        if c.blocked:
            self.note = f"Procházení přerušila blokace serveru. Počet prošlých stránek: {_n(self.html_pages)}."

    def on(self, cid: str) -> bool:
        return self.ctx.enabled(cid)

    def add(self, res: Result) -> None:
        self.results.append(res)

    def passed(self, cid: str, msg: str = "", **data) -> None:
        msg = msg or f"Bez nálezu {_na(self.html_pages)}."
        status = "pass"
        if self.note:
            msg += " " + self.note
            status = "warn"
        self.add(r(cid, status, msg, data={"pages": self.html_pages, **data}))

    def skip(self, cid: str, msg: str) -> None:
        self.add(r(cid, "skip", msg))

    def grouped(self, cid: str, items: list[dict]) -> None:
        """items: {"msg","evidence","data","pages","severity"?,"status"?}. Nejvýš MAX_RESULTS_PER_ID výsledků."""
        if not items:
            self.passed(cid)
            return
        items.sort(key=lambda x: -x.get("pages", 0))
        for it in items[:MAX_RESULTS_PER_ID]:
            kw = {"data": it.get("data", {})}
            if it.get("severity"):
                kw["severity"] = it["severity"]
            self.add(r(cid, it.get("status", "fail"), it["msg"], it.get("evidence", ""), **kw))
        rest = items[MAX_RESULTS_PER_ID:]
        if rest:
            kw = {"data": {"targets": [it.get("data", {}).get("target") for it in rest[:200]]}}
            sev = [it.get("severity") for it in rest if it.get("severity")]
            if sev:
                kw["severity"] = "critical" if "critical" in sev else sev[0]
            self.add(r(cid, "fail", f"Další nálezy stejného typu: {_n(len(rest))}. Celý seznam je v links.csv.",
                       "links.csv", **kw))


def _sources(rows: list[tuple]) -> dict:
    """rows: (source, text, area). Vrátí počet stránek, nejvýznamnější umístění a nejvýš 5 zdrojů."""
    pages: dict[str, tuple] = {}
    for src, text, area in rows:
        if src not in pages or AREA_RANK.get(area, 9) < AREA_RANK.get(pages[src][1], 9):
            pages[src] = (text, area)
    areas = sorted({a for _, a in pages.values() if a}, key=lambda a: AREA_RANK.get(a, 9))
    best = areas[0] if areas else ""
    ordered = sorted(pages.items(), key=lambda kv: AREA_RANK.get(kv[1][1], 9))
    return {"pages": len(pages), "best_area": best, "areas": areas,
            "sources": [{"url": u, "text": t, "area": a} for u, (t, a) in ordered[:MAX_SOURCES]]}


def _where(s: dict) -> str:
    area = AREA_CZ.get(s["best_area"], "")
    return f"Je {area} {_na(s['pages'])}." if area else f"Je {_na(s['pages'])}."


def _evidence(s: dict) -> str:
    if not s["sources"]:
        return ""
    f = s["sources"][0]
    txt = f" „{f['text']}“" if f.get("text") else ""
    return f"{f['url']} [{f['area'] or '-'}]{txt}"


def _status_txt(st: Any, err: str = "") -> str:
    if st == "loop":
        return "smyčku přesměrování"
    if st is None:
        return f"chybu ({err})" if err else "chybu"
    return str(st)


def _evaluate(ctx: AuditContext, c: _Crawler, base: str, ext: dict, ext_checked: bool,
              old_paths: set, old_hosts: set) -> list[Result]:
    o = _Out(ctx, c, base)
    https = base.startswith("https://")

    # Hrany podle cíle
    links_by_tgt: dict[str, list] = defaultdict(list)
    res_by_tgt: dict[tuple, list] = defaultdict(list)
    for src, tgt, raw, text, area, kind in c.edges:
        if kind == "a":
            links_by_tgt[tgt].append((src, text, area))
        elif kind != "redirect":
            res_by_tgt[(tgt, kind)].append((src, text, area))

    # --- interní odkazy
    broken, redirect, chains, noindex, unmapped = [], [], [], [], []
    blocked_codes = {403, 429} if c.blocked else set()
    for tgt, rows in links_by_tgt.items():
        if not c.internal(tgt) or tgt not in c.pages and tgt not in c.resources:
            continue
        hops, final, st = c.chain(tgt)
        s = _sources(rows)
        d = _short(tgt, base)
        data = {"target": tgt, "final": final, "status": st, "hops": hops, **s}
        if st == "loop":
            chains.append({"msg": f"Cíl {d} má smyčku přesměrování.", "evidence": " → ".join(hops[:6]),
                           "data": data, "pages": s["pages"]})
            continue
        if len(hops) > 1:
            chains.append({"msg": f"Cíl {d} má {len(hops)} přesměrování za sebou. {_where(s)}",
                           "evidence": " → ".join(hops + [final]), "data": data, "pages": s["pages"]})
        broken_st = st is None or (isinstance(st, int) and st >= 400 and st not in blocked_codes)
        if broken_st and (st is not None or (c.pages.get(final) or c.resources.get(final) or {}).get("error")):
            err = (c.pages.get(final) or c.resources.get(final) or {}).get("error", "")
            sp = urlsplit(tgt)
            key = sp.path + (("?" + sp.query) if sp.query else "")
            if old_paths and key in old_paths and st in (404, 410):
                unmapped.append({"msg": f"Odkaz na starou URL {d} vrací {st}. Chybí přesměrování 301. {_where(s)}",
                                 "evidence": _evidence(s), "data": data, "pages": s["pages"]})
                continue
            if hops:
                msg = f"Odkaz na {d} přesměruje na {_short(final, base)} a ta vrací {_status_txt(st, err)}. {_where(s)}"
            else:
                msg = f"Odkaz na {d} vrací {_status_txt(st, err)}. {_where(s)}"
            sev = "critical" if s["best_area"] in NAVLIKE else "optimal"
            broken.append({"msg": msg, "evidence": _evidence(s), "data": data, "pages": s["pages"],
                           "severity": sev, "status": "fail" if st is not None else "warn"})
            continue
        if hops:
            redirect.append({"msg": f"Odkaz na {d} přesměruje na {_short(c.pages[hops[0]].get('location', final), base)}. "
                                    f"{_where(s)}", "evidence": _evidence(s), "data": data, "pages": s["pages"]})
        frec = c.pages.get(final)
        if frec and frec.get("status") == 200:
            why = ""
            if frec.get("html") and (_noindex(frec.get("robots", "")) or _noindex(frec.get("x_robots", ""))):
                why = "na stránku s noindex"
            elif frec.get("disallowed"):
                why = "na stránku zakázanou v robots.txt"
            if why:
                noindex.append({"msg": f"Odkaz na {d} vede {why}. {_where(s)}", "evidence": _evidence(s),
                                "data": data, "pages": s["pages"]})

    if o.on("links.internal_broken"):
        o.grouped("links.internal_broken", broken)
    if o.on("links.internal_redirect"):
        o.grouped("links.internal_redirect", redirect)
    if o.on("links.redirect_chain"):
        o.grouped("links.redirect_chain", chains)
    if o.on("links.to_noindex"):
        o.grouped("links.to_noindex", noindex)
    if o.on("links.old_url_unmapped"):
        if not old_paths:
            o.skip("links.old_url_unmapped", "Chybí inventář URL starého webu.")
        else:
            o.grouped("links.old_url_unmapped", unmapped)

    # --- kotvy
    if o.on("links.anchor_missing"):
        groups: dict[tuple, list] = defaultdict(list)
        for src, tgt, frag, text, area in c.anchors:
            if not frag or frag.lower() == "top" or frag[0] in "!/" or "=" in frag:
                continue
            final = c.chain(tgt)[1]
            ids = c.ids.get(final)
            if ids is None or frag in ids:
                continue
            groups[(final, frag)].append((src, text, area))
        items = []
        for (final, frag), rows in groups.items():
            s = _sources(rows)
            items.append({"msg": f"Kotva #{frag} na stránce {_short(final, base)} neexistuje. Odkaz je {_na(s['pages'])}.",
                          "evidence": _evidence(s), "data": {"target": f"{final}#{frag}", **s}, "pages": s["pages"]})
        o.grouped("links.anchor_missing", items)

    # --- odkazy bez cíle
    if o.on("links.placeholder"):
        if not c.placeholders:
            o.passed("links.placeholder")
        else:
            by_text: dict[str, list] = defaultdict(list)
            for src, href, text, area in c.placeholders:
                by_text[text].append((src, text, area))
            s = _sources([(src, text, area) for src, href, text, area in c.placeholders])
            top = sorted(by_text.items(), key=lambda kv: -len({x[0] for x in kv[1]}))[:20]
            o.add(r("links.placeholder", "fail",
                    f"Odkazy s textem bez cíle (href=\"#\", prázdný nebo javascript:): {_n(len(c.placeholders))}. "
                    f"Jsou {_na(s['pages'])}.", _evidence(s),
                    data={**s, "count": len(c.placeholders),
                          "texts": [{"text": t, "pages": len({x[0] for x in rows}),
                                     "areas": sorted({x[2] for x in rows})} for t, rows in top]}))

    # --- stará doména, staging, cizí platforma, http
    def by_target(pred, label_fn) -> list[dict]:
        items = []
        for (tgt, kind), rows in list(res_by_tgt.items()) + [((t, "a"), rw) for t, rw in links_by_tgt.items()]:
            hit = pred(tgt, kind)
            if not hit:
                continue
            s = _sources(rows)
            items.append({"msg": label_fn(tgt, kind, hit, s), "evidence": _evidence(s),
                          "data": {"target": tgt, "kind": kind, "match": hit, **s}, "pages": s["pages"]})
        return items

    if o.on("links.old_domain"):
        hosts = {h for h in old_hosts if _site_key(h) != c.base_key}
        if not hosts:
            o.skip("links.old_domain", "Stará doména není zadaná.")
        else:
            o.grouped("links.old_domain", by_target(
                lambda t, k: _site_key(_host(t)) if _host_match(_host(t), hosts) else "",
                lambda t, k, h, s: f"{KIND_CZ.get(k, 'Odkaz')} {_short(t)} míří na starou doménu {h}. {_where(s)}"))

    if o.on("links.staging"):
        pats = []
        for p in ctx.plan.staging_patterns or []:
            try:
                pats.append(re.compile(p, re.I))
            except re.error:
                continue
        if not pats:
            o.skip("links.staging", "Profil nemá vzory stagingu.")
        else:
            def stg(t, k):
                h = _host(t)
                if not h or _site_key(h) == c.base_key:
                    return ""
                return next((p.pattern for p in pats if p.search(h)), "")
            o.grouped("links.staging", by_target(
                stg, lambda t, k, h, s: f"{KIND_CZ.get(k, 'Odkaz')} {_short(t)} míří na staging. {_where(s)}"))

    if o.on("links.foreign_platform_path"):
        data = profiles.load_data("fingerprints.yaml")
        foreign = data.get("foreign_paths", {}) if isinstance(data, dict) else {}
        plat = (ctx.platform or "generic").lower()
        rules = []
        if isinstance(foreign, dict):
            for pid, pats in foreign.items():
                if str(pid).lower() == plat:
                    continue
                for p in pats or []:
                    try:
                        rules.append((str(pid), re.compile(p, re.I)))
                    except re.error:
                        continue
        if plat in ("", "generic"):
            o.skip("links.foreign_platform_path", "Platforma webu není známá. Kontrola nemá s čím porovnat.")
        elif not rules:
            o.skip("links.foreign_platform_path", "Chybí vzory URL ostatních platforem.")
        else:
            def fp(t, k):
                if not c.internal(t) or k in ("canonical", "hreflang", "jsonld"):
                    return ""
                sp = urlsplit(t)
                pq = sp.path + (("?" + sp.query) if sp.query else "")
                return next((pid for pid, rx in rules if rx.search(pq)), "")
            o.grouped("links.foreign_platform_path", by_target(
                fp, lambda t, k, pid, s: f"{KIND_CZ.get(k, 'Odkaz')} {_short(t, base)} má tvar URL platformy {pid}. "
                                         f"{_where(s)}"))

    if o.on("links.http_own"):
        if not https:
            o.skip("links.http_own", "Web neběží na HTTPS.")
        else:
            items = []
            for tgt, rows in links_by_tgt.items():
                if tgt.startswith("http://") and c.internal(tgt):
                    s = _sources(rows)
                    items.append({"msg": f"Odkaz na {_short(tgt)} používá http:// místo https://. {_where(s)}",
                                  "evidence": _evidence(s), "data": {"target": tgt, **s}, "pages": s["pages"]})
            o.grouped("links.http_own", items)

    # --- zdroje
    if o.on("links.resource_broken"):
        items = []
        for (tgt, kind), rows in res_by_tgt.items():
            if kind not in CHECKED_RESOURCE_KINDS or kind == "iframe":
                continue
            if c.internal(tgt):
                info = c.resources.get(tgt)
            else:
                info = ext.get(tgt)
            if not info:
                continue
            st = info.get("status")
            err = info.get("error", "")
            if st is not None and st < 400:
                continue
            if st is None and (not err or err.startswith("nezkontrolováno")):
                continue
            if st in (403, 429) and not c.internal(tgt):
                continue
            s = _sources(rows)
            sev = "critical" if kind in ("css", "js") else "optimal"
            items.append({"msg": f"{KIND_CZ.get(kind, 'Soubor')} {_short(tgt, base)} vrací {_status_txt(st, err)}. "
                                 f"Načítá se {_na(s['pages'])}.", "evidence": _evidence(s),
                          "data": {"target": tgt, "kind": kind, "status": st, "error": err, **s},
                          "pages": s["pages"], "severity": sev, "status": "fail" if st is not None else "warn"})
        o.grouped("links.resource_broken", items)

    if o.on("links.resource_mixed"):
        if not https:
            o.skip("links.resource_mixed", "Web neběží na HTTPS.")
        else:
            items = []
            for (tgt, kind), rows in res_by_tgt.items():
                if kind in ("jsonld", "canonical", "og:image", "hreflang") or not tgt.startswith("http://"):
                    continue
                s = _sources(rows)
                items.append({"msg": f"{KIND_CZ.get(kind, 'Soubor')} {_short(tgt)} se načítá přes http:// "
                                     f"na stránce s HTTPS. Je {_na(s['pages'])}.", "evidence": _evidence(s),
                              "data": {"target": tgt, "kind": kind, **s}, "pages": s["pages"]})
            o.grouped("links.resource_mixed", items)

    if o.on("links.resource_external_upload"):
        cdn = [re.compile(p, re.I) for p in CDN_HOSTS]
        for p in ctx.plan.crawl.get("cdn_hosts", []) or []:
            try:
                cdn.append(re.compile(p, re.I))
            except re.error:
                continue
        base_reg = ".".join(c.base_key.split(".")[-2:])
        by_host: dict[str, list] = defaultdict(list)
        targets: dict[str, set] = defaultdict(set)
        for (tgt, kind), rows in res_by_tgt.items():
            if kind != "img":
                continue
            h = _host(tgt)
            if not h or c.internal(tgt):
                continue
            old = _host_match(h, old_hosts)
            if not old and (h == base_reg or h.endswith("." + base_reg) or any(p.search(h) for p in cdn)):
                continue
            by_host[h].extend(rows)
            targets[h].add(tgt)
        items = []
        for h, rows in by_host.items():
            s = _sources(rows)
            where = "ze staré domény" if _host_match(h, old_hosts) else "z cizího webu"
            items.append({"msg": f"Obrázky se načítají {where} {h}. Počet obrázků: {_n(len(targets[h]))}. "
                                 f"Jsou {_na(s['pages'])}.", "evidence": _evidence(s),
                          "data": {"target": h, "images": sorted(targets[h])[:20], **s}, "pages": s["pages"],
                          "status": "fail" if where == "ze staré domény" else "warn"})
        o.grouped("links.resource_external_upload", items)

    # --- externí odkazy
    for cid in ("links.external_broken", "links.external_blocked"):
        if o.on(cid) and not ext_checked:
            o.skip(cid, "Externí odkazy se v tomto běhu neověřují.")
    if ext_checked and (o.on("links.external_broken") or o.on("links.external_blocked")):
        broken_ext, blocked_ext, unverified = [], [], []
        for tgt, rows in links_by_tgt.items():
            info = ext.get(tgt)
            if c.internal(tgt) or not info:
                continue
            st, err = info.get("status"), info.get("error", "")
            s = _sources(rows)
            base_item = {"evidence": _evidence(s), "data": {"target": tgt, "status": st, "error": err, **s},
                         "pages": s["pages"]}
            if st in (404, 410):
                broken_ext.append({**base_item, "msg": f"Externí odkaz na {_short(tgt)} vrací {st}. {_where(s)}"})
            elif err == "dns":
                broken_ext.append({**base_item, "msg": f"Externí odkaz na {_short(tgt)} vede na doménu {_host(tgt)}, "
                                                       f"která neexistuje. {_where(s)}"})
            elif st in (401, 403, 429, 999):
                blocked_ext.append({**base_item, "status": "warn",
                                    "msg": f"Web {_host(tgt)} vrací {st} na odkaz {_short(tgt)}. "
                                           f"Může jít o ochranu proti robotům. Odkaz je {_na(s['pages'])}."})
            elif (st is None and not err.startswith("nezkontrolováno")) or (isinstance(st, int) and st >= 400):
                unverified.append({"target": tgt, "status": st, "error": err, "pages": s["pages"]})
        if o.on("links.external_broken"):
            o.grouped("links.external_broken", broken_ext)
            if unverified:
                o.add(r("links.external_broken", "warn",
                        f"Externí odkazy s chybou serveru nebo bez odpovědi: {_n(len(unverified))}. Ověř je ručně.",
                        unverified[0]["target"], data={"targets": unverified[:50]}))
        if o.on("links.external_blocked"):
            o.grouped("links.external_blocked", blocked_ext)

    # --- sitemapa, 5xx, sirotci, hloubka
    sm_internal = [u for u in c.cfg.sitemap if c.internal(u)]
    if o.on("seo.sitemap_urls_ok"):
        if not sm_internal:
            o.skip("seo.sitemap_urls_ok", "Sitemapa nemá žádné URL tohoto webu.")
        else:
            redir, err, noidx, checked = [], [], [], 0
            for u in sm_internal:
                rec = c.pages.get(u)
                if not rec:
                    continue
                checked += 1
                st = rec.get("status")
                if st is None or st >= 400:
                    err.append({"url": u, "status": st, "error": rec.get("error", "")})
                elif 300 <= st < 400:
                    redir.append({"url": u, "status": st, "location": rec.get("location", "")})
                elif _noindex(rec.get("robots", "")) or _noindex(rec.get("x_robots", "")):
                    noidx.append({"url": u})
            data = {"checked": checked, "total": len(sm_internal), "redirect": redir[:50], "error": err[:50],
                    "noindex": noidx[:50]}
            if redir or err or noidx:
                parts = []
                if err:
                    parts.append(f"chyba 4xx nebo 5xx {_n(len(err))}")
                if redir:
                    parts.append(f"přesměrování {_n(len(redir))}")
                if noidx:
                    parts.append(f"noindex {_n(len(noidx))}")
                first = (err or redir or noidx)[0]["url"]
                o.add(r("seo.sitemap_urls_ok", "fail",
                        f"Nálezy u URL ze sitemapy: {', '.join(parts)}. Ověřeno {_n(checked)} z {_n(len(sm_internal))} URL.",
                        first, data=data))
            else:
                o.passed("seo.sitemap_urls_ok", f"Všech {_n(checked)} prošlých URL ze sitemapy vrací 200 bez noindex.",
                         checked=checked, total=len(sm_internal))

    if o.on("dev.no_5xx_sample"):
        bad = [p for p in c.pages.values() if isinstance(p.get("status"), int) and p["status"] >= 500]
        if bad:
            o.add(r("dev.no_5xx_sample", "fail",
                    f"Počet URL s chybou 5xx: {_n(len(bad))}. Například {_short(bad[0]['url'], base)} vrací {bad[0]['status']}.",
                    bad[0]["url"], data={"urls": [{"url": p["url"], "status": p["status"]} for p in bad[:50]]}))
        else:
            o.passed("dev.no_5xx_sample", f"Žádná z {_n(len(c.pages))} prošlých URL nevrací 5xx.")

    # cíle odkazů po přesměrování
    linked: set[str] = set()
    for tgt, rows in links_by_tgt.items():
        if not c.internal(tgt):
            continue
        if any(src != tgt for src, _, _ in rows):
            linked.add(tgt)
            hops, final, _ = c.chain(tgt)
            linked.update(hops)
            linked.add(final)

    if o.on("links.orphan"):
        if not sm_internal:
            o.skip("links.orphan", "Sitemapa nemá žádné URL tohoto webu.")
        else:
            orphans = [u for u in sm_internal if u != base and u not in linked
                       and (c.pages.get(u) or {}).get("status") == 200]
            if orphans:
                status = "warn" if c.truncated else "fail"
                msg = f"Na {_n(len(orphans))} URL ze sitemapy nevede žádný odkaz z prošlých stránek."
                if c.truncated:
                    msg += " Procházení skončilo na limitu stránek, výsledek je neúplný."
                o.add(r("links.orphan", status, msg, orphans[0], data={"urls": orphans[:100], "count": len(orphans)}))
            else:
                o.passed("links.orphan", f"Na všechny prošlé URL ze sitemapy vede odkaz. "
                                         f"Počet prošlých stránek: {_n(o.html_pages)}.")

    if o.on("links.not_in_sitemap"):
        if not sm_internal:
            o.skip("links.not_in_sitemap", "Sitemapa nemá žádné URL tohoto webu.")
        else:
            smset = set(sm_internal)
            missing = []
            for u, p in c.pages.items():
                if not p.get("html") or p.get("status") != 200 or u in smset or p.get("seed") == "old":
                    continue
                if _noindex(p.get("robots", "")) or _noindex(p.get("x_robots", "")) or p.get("disallowed"):
                    continue
                can = p.get("canonical")
                if can and can != u:
                    continue
                missing.append(u)
            if missing:
                n = len(missing)
                o.add(r("links.not_in_sitemap", "fail",
                        f"Počet indexovatelných stránek, které chybí v sitemapě: {_n(n)}. "
                        f"Například {_short(missing[0], base)}.",
                        missing[0], data={"urls": missing[:100], "count": n}))
            else:
                o.passed("links.not_in_sitemap")

    if o.on("links.depth"):
        graph: dict[str, set] = defaultdict(set)
        for src, tgt, raw, text, area, kind in c.edges:
            if kind == "a" and c.internal(tgt):
                graph[src].add(c.chain(tgt)[1])
        depth = {base: 0}
        frontier = [base]
        while frontier:
            nxt = []
            for u in frontier:
                for v in graph.get(u, ()):
                    if v not in depth:
                        depth[v] = depth[u] + 1
                        nxt.append(v)
            frontier = nxt
        deep = sorted((u for u, d in depth.items() if d > 4 and (c.pages.get(u) or {}).get("html")),
                      key=lambda u: -depth[u])
        if deep:
            n = len(deep)
            o.add(r("links.depth", "fail",
                    f"Víc než 4 kliknutí od home: {_stranek(n)}. Nejhlubší {_short(deep[0], base)} má {depth[deep[0]]} kliknutí.",
                    deep[0], data={"urls": [{"url": u, "depth": depth[u]} for u in deep[:100]], "count": n}))
        else:
            o.passed("links.depth", f"Všechny dosažitelné stránky jsou nejvýš 4 kliknutí od home. "
                                    f"Počet prošlých stránek: {_n(o.html_pages)}.")

    # --- title a description
    for cid, key, label in (("seo.title_unique", "title", "title"), ("seo.description_unique", "description", "description")):
        if not o.on(cid):
            continue
        groups: dict[str, list] = defaultdict(list)
        for u, p in c.pages.items():
            if not p.get("html") or p.get("status") != 200:
                continue
            if _noindex(p.get("robots", "")) or _noindex(p.get("x_robots", "")):
                continue
            can = p.get("canonical")
            if can and can != u:
                continue
            v = " ".join((p.get(key) or "").split())
            if v:
                groups[v].append(u)
        dups = sorted(((v, us) for v, us in groups.items() if len(us) > 1), key=lambda x: -len(x[1]))
        if not dups:
            o.passed(cid, f"Každá z {_n(sum(len(x) for x in groups.values()))} indexovatelných stránek má jiný {label}.")
            continue
        total = sum(len(us) for _, us in dups)
        v0, us0 = dups[0]
        o.add(r(cid, "fail",
                f"Skupiny stránek se stejným {label}: {_n(len(dups))}. Celkem {_stranek(total)}. "
                f"Nejčastější je „{v0[:80]}“ {_na(len(us0))}.",
                us0[0], data={"groups": [{"value": v, "count": len(us), "urls": us[:MAX_SOURCES]} for v, us in dups[:20]],
                              "pages": total}))

    # --- obsah
    if o.on("content.placeholder_text"):
        by_label: dict[str, list] = defaultdict(list)
        for src, label, snippet in c.text_hits:
            by_label[label].append((src, snippet))
        items = []
        for label, rows in by_label.items():
            pages = sorted({x[0] for x in rows})
            items.append({"msg": f"Text „{label}“ je {_na(len(pages))}.", "evidence": f"{rows[0][0]}: „{rows[0][1]}“",
                          "data": {"target": label, "pages": len(pages),
                                   "sources": [{"url": u, "text": s} for u, s in rows[:MAX_SOURCES]]},
                          "pages": len(pages)})
        o.grouped("content.placeholder_text", items)

    if o.on("content.test_contacts"):
        vendor = [d for d in (ctx.plan.crawl.get("test_contact_domains", []) or []) if d]
        found: dict[tuple, set] = defaultdict(set)
        for src, kind, value in c.contacts:
            if kind == "email":
                v = value.strip().lower()
                local, _, dom = v.partition("@")
                if _host_match(dom, vendor):
                    found[("vendor", v)].add(src)
                elif dom in TEST_EMAIL_DOMAINS or _host_match(dom, TEST_EMAIL_DOMAINS) or TEST_EMAIL_LOCAL_RE.match(local):
                    found[("email", v)].add(src)
            elif _is_test_phone(value):
                found[("phone", _phone_digits(value))].add(src)
        items = []
        for (kind, v), srcs in found.items():
            pages = sorted(srcs)
            if kind == "vendor":
                msg = f"E-mail {v} patří doméně ze seznamu testovacích kontaktů. Je {_na(len(pages))}."
            elif kind == "email":
                msg = f"Testovací e-mail {v} je {_na(len(pages))}."
            else:
                pretty = f"{v[:3]} {v[3:6]} {v[6:]}"
                msg = f"Testovací telefon {pretty} je {_na(len(pages))}."
            items.append({"msg": msg, "evidence": pages[0], "pages": len(pages),
                          "data": {"target": v, "kind": kind, "pages": len(pages), "sources": pages[:MAX_SOURCES]}})
        o.grouped("content.test_contacts", items)

    return o.results


# --------------------------------------------------------------------------- výstupy

def _write_outputs(ctx: AuditContext, c: _Crawler, ext: dict, summary: dict, results: list[Result]) -> dict:
    out_dir = ctx.run_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    p = out_dir / "crawl.jsonl"
    with p.open("w", encoding="utf-8") as f:
        for rec in c.pages.values():
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
    files["crawl"] = str(p)
    p = out_dir / "links.csv"
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source", "target", "target_status", "text", "area", "type", "note"])
        for src, tgt, raw, text, area, kind in c.edges:
            if c.internal(tgt) or kind in ("redirect",):
                st, note = c.status_of(tgt)
                rec = c.pages.get(tgt)
                if rec and rec.get("location"):
                    note = (note + " " if note else "") + "→ " + rec["location"]
            else:
                info = ext.get(tgt) or {}
                st, note = info.get("status"), info.get("error", "")
            w.writerow([src, tgt, "" if st is None else st, text, area, "link" if kind == "a" else kind, note])
        for src, href, text, area in c.placeholders:
            w.writerow([src, href, "", text, area, "placeholder", ""])
    files["links"] = str(p)
    p = out_dir / "crawl-summary.json"
    payload = {**summary, "results": [{"id": x.id, "status": x.status, "msg": x.msg} for x in results]}
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    files["summary"] = str(p)
    return files


def _load_old_state(ctx: AuditContext) -> tuple[list[str], str]:
    path = ctx.state_dir / "old-urls.json"
    if not path.is_file():
        return [], ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], ""
    return list(data.get("urls", []) or []), str(data.get("source", "") or "")


def _robots(ctx: AuditContext, base: str) -> Optional[Protego]:
    s = urlsplit(base)
    try:
        resp = ctx.http.get(f"{s.scheme}://{s.netloc}/robots.txt")
    except Exception:  # noqa: BLE001
        return None
    if resp.status != 200 or not resp.text:
        return None
    try:
        return Protego.parse(resp.text.removeprefix("\ufeff"))
    except Exception:  # noqa: BLE001
        return None


def _compile(patterns) -> list:
    out = []
    for p in patterns or []:
        try:
            out.append(re.compile(p))
        except re.error:
            log.warning("neplatný regex v crawl.exclude: %s", p)
    return out


def _build_cfg(ctx: AuditContext, base: str, max_pages: int, sitemap: list[str]) -> _Cfg:
    opts = ctx.options
    facets = set(DEFAULT_FACETS) | {str(x).lower() for x in (ctx.plan.crawl.get("facet_params", []) or [])}
    return _Cfg(
        base=base,
        max_pages=max(1, int(max_pages)),
        concurrency=max(1, int(opts.get("concurrency") or 4)),
        tpl_cap=int(opts.get("template_cap") or 50),
        resource_max=int(opts.get("resource_max") or 2000),
        quick=bool(opts.get("launch_quick", ctx.phase == "launch")),
        exclude=_compile(DEFAULT_EXCLUDE + list(ctx.plan.crawl.get("exclude", []) or [])),
        facets=facets,
        headers=_headers(ctx),
        start_delay=float(opts.get("crawl_start_delay", 0.25)),
        sitemap=sitemap,
    )


# --------------------------------------------------------------------------- veřejné funkce

def run_crawl(ctx: AuditContext) -> list[Result]:
    """Projde web ctx.final_url a vrátí výsledky kontrol odkazů a obsahu."""
    wanted = [cid for cid in KNOWN_IDS if ctx.enabled(cid)]
    if not wanted and not any(ctx.enabled(cid) for cid in CONSUMER_IDS):
        return []
    opts = ctx.options
    base = norm_url(ctx.final_url) or ctx.final_url
    started = _now_iso()
    t0 = time.monotonic()

    sitemap = _sitemap_for_ctx(ctx)
    max_pages = 20000 if opts.get("crawl_full") else int(opts.get("crawl_max") or 2000)
    max_pages = min(max_pages, 20000)
    cfg = _build_cfg(ctx, base, max_pages, sitemap)

    # Staré URL a domény
    state_urls, state_source = _load_old_state(ctx)
    old_urls = [u for u in list(opts.get("old_urls") or []) + state_urls if u]
    old_paths: set[str] = set()
    old_hosts: set[str] = {str(h).lower() for h in (opts.get("old_domains") or []) if h}
    if state_source and _host(state_source):
        old_hosts.add(_host(state_source))
    origin = f"{urlsplit(base).scheme}://{urlsplit(base).netloc}"
    for u in old_urls:
        sp = urlsplit(u)
        old_paths.add((sp.path or "/") + (("?" + sp.query) if sp.query else ""))
        if sp.hostname:
            old_hosts.add(sp.hostname.lower())
    if ctx.phase == "post":
        cfg.old_seeds = [n for n in (norm_url(origin + p) for p in sorted(old_paths)) if n]

    crawler = _Crawler(cfg, robots=_robots(ctx, base))
    run_info = crawler.run()

    # Externí cíle: odkazy a zdroje (obrázky, CSS, JS) mimo web
    ext_max = 1000 if opts.get("external_max") is None else int(opts["external_max"])
    ext_checked = ext_max > 0 and not cfg.quick and any(
        ctx.enabled(x) for x in ("links.external_broken", "links.external_blocked", "links.resource_broken"))
    ext: dict[str, dict] = {}
    ext_total = 0
    if ext_checked:
        counts: Counter = Counter()
        for src, tgt, raw, text, area, kind in crawler.edges:
            if (kind == "a" or kind in ("img", "css", "js", "media")) and not crawler.internal(tgt):
                counts[tgt] += 1
        ext_total = len(counts)
        todo = [u for u, _ in counts.most_common(ext_max)]
        ext = check_external(todo, workers=8)

    pages = crawler.pages
    html_pages = sum(1 for p in pages.values() if p.get("html"))
    home = pages.get(base) or {}
    if not html_pages:
        why = home.get("error") or (f"home vrací {home.get('status')}" if home.get("status") else "žádná odpověď")
        results = [r(cid, "error", f"Procházení nenačetlo žádnou stránku HTML. Příčina: {why}.", base)
                   for cid in wanted]
    else:
        results = _evaluate(ctx, crawler, base, ext, ext_checked, old_paths, old_hosts)

    h1_missing = [u for u, p in pages.items() if p.get("html") and p.get("status") == 200 and p.get("h1") == 0]
    h1_multi = [u for u, p in pages.items() if p.get("html") and p.get("status") == 200 and (p.get("h1") or 0) > 1]
    duration = round(time.monotonic() - t0, 1)
    summary = {
        "base": base, "phase": ctx.phase, "started": started, "duration_s": duration,
        "crawl_duration_s": run_info.get("duration_s"), "pages": len(pages), "html_pages": html_pages,
        "resources": len(crawler.resources), "sitemap_urls": len(sitemap),
        "external_total": ext_total, "external_checked": len(ext),
        "truncated": crawler.truncated, "resources_truncated": crawler.res_truncated,
        "blocked": crawler.blocked, "slowed": crawler.slowed, "quick": cfg.quick,
        "statuses": dict(Counter(str(p.get("status")) for p in pages.values())),
        "skipped": dict(Counter(crawler.skipped.values())),
        "template_capped": dict(crawler.tpl_capped.most_common(20)),
    }
    files = _write_outputs(ctx, crawler, ext, summary, results)
    ctx.shared["crawl"] = {
        "pages": len(pages), "html_pages": html_pages, "duration_s": duration, "blocked": crawler.blocked,
        "truncated": crawler.truncated, "quick": cfg.quick,
        "h1_missing": h1_missing[:50], "h1_multiple": h1_multi[:50],
        "h1_missing_count": len(h1_missing), "h1_multiple_count": len(h1_multi), "files": files,
    }
    return results


def inventory(url: str, ctx: AuditContext, max_pages: int = 20000) -> list[str]:
    """Inventář URL starého webu (sitemapa + procházení) pro mapu přesměrování 301.

    Zapíše ctx.state_dir/old-urls.json a vrátí seřazený seznam URL.
    """
    base = norm_url(url) or url
    sitemap = collect_sitemap_urls(base, ctx)
    cfg = _build_cfg(ctx, base, min(int(max_pages), 20000), sitemap)
    cfg.check_resources = False
    cfg.quick = False
    cfg.tpl_cap = max(cfg.tpl_cap, int(ctx.options.get("inventory_template_cap") or 1000))
    crawler = _Crawler(cfg, robots=None)
    crawler.run()
    urls = {u for u in sitemap if crawler.internal(u)}
    urls |= {u for u, p in crawler.pages.items() if p.get("status") == 200}
    urls |= crawler.files
    out = sorted(urls)
    ctx.state_dir.mkdir(parents=True, exist_ok=True)
    payload = {"source": base, "created": _now_iso(), "urls": out}
    (ctx.state_dir / "old-urls.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out
