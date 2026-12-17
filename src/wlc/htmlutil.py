"""Parsování HTML přes lxml. Sdílí ho statické kontroly, probes i procházení webu."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

import lxml.html

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


@dataclass
class Page:
    url: str
    title: str = ""
    description: str = ""
    h1: list = field(default_factory=list)
    canonical: str = ""
    robots: str = ""
    viewport: str = ""
    lang: str = ""
    generator: str = ""
    hreflang: list = field(default_factory=list)  # [(lang, href)]
    og: dict = field(default_factory=dict)
    twitter: dict = field(default_factory=dict)
    jsonld_types: list = field(default_factory=list)
    jsonld_errors: list = field(default_factory=list)
    jsonld: list = field(default_factory=list)
    microdata_types: list = field(default_factory=list)
    rdfa_types: list = field(default_factory=list)
    favicon: bool = False
    links: list = field(default_factory=list)  # [{"href","text","area","rel"}]
    resources: list = field(default_factory=list)  # [{"url","kind"}]
    emails: list = field(default_factory=list)
    text: str = ""
    img_total: int = 0
    img_no_alt: int = 0


def parse(html: str):
    if not html or not html.strip():
        return None
    try:
        return lxml.html.fromstring(html)
    except Exception:  # noqa: BLE001
        return None


def _area(el) -> str:
    """Umístění prvku: nav, header, footer, main, other (podle nejbližšího předka)."""
    node = el
    while node is not None:
        tag = node.tag if isinstance(node.tag, str) else ""
        tag = tag.lower()
        role = (node.get("role") or "").lower() if hasattr(node, "get") else ""
        cls = ((node.get("class") or "") + " " + (node.get("id") or "")).lower() if hasattr(node, "get") else ""
        if tag == "nav" or role == "navigation":
            return "nav"
        if tag == "footer" or role == "contentinfo" or re.search(r"\bfooter\b|\bpaticka\b", cls):
            return "footer"
        if tag == "header" or role == "banner":
            return "header"
        if tag in ("main", "article") or role == "main":
            return "main"
        node = node.getparent()
    return "other"


def _types(value) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value]
    return [str(value)] if value else []


def _walk_jsonld(data, types: list, urls: list):
    if isinstance(data, list):
        for x in data:
            _walk_jsonld(x, types, urls)
    elif isinstance(data, dict):
        if "@type" in data:
            types.extend(_types(data["@type"]))
        for k, v in data.items():
            if isinstance(v, str) and v.startswith(("http://", "https://")):
                urls.append(v)
            elif isinstance(v, (dict, list)):
                _walk_jsonld(v, types, urls)


def extract(html: str, url: str, with_text: bool = False) -> Page:
    p = Page(url=url)
    doc = parse(html)
    if doc is None:
        return p
    base = url
    b = doc.find(".//base")
    if b is not None and b.get("href"):
        base = urljoin(url, b.get("href"))

    t = doc.find(".//title")
    p.title = (t.text_content().strip() if t is not None else "")
    for m in doc.iter("meta"):
        name = (m.get("name") or "").lower()
        prop = (m.get("property") or "").lower()
        content = m.get("content") or ""
        if name == "description":
            p.description = content.strip()
        elif name == "robots":
            p.robots = (p.robots + ", " + content).strip(", ") if p.robots else content
        elif name == "viewport":
            p.viewport = content
        elif name == "generator":
            p.generator = content
        if prop.startswith("og:"):
            p.og[prop] = content
        elif name.startswith("twitter:") or prop.startswith("twitter:"):
            p.twitter[name or prop] = content
    p.h1 = [h.text_content().strip()[:200] for h in doc.iter("h1")]
    html_el = doc if doc.tag == "html" else doc.find(".//html")
    if html_el is not None:
        p.lang = html_el.get("lang") or ""
    for ln in doc.iter("link"):
        rel = (ln.get("rel") or "").lower().split()
        href = ln.get("href") or ""
        if "canonical" in rel and href and not p.canonical:
            p.canonical = urljoin(base, href)
        if "alternate" in rel and ln.get("hreflang"):
            p.hreflang.append((ln.get("hreflang"), urljoin(base, href)))
        if "icon" in rel or "shortcut" in rel or "apple-touch-icon" in rel:
            p.favicon = True
        if "stylesheet" in rel and href:
            p.resources.append({"url": urljoin(base, href), "kind": "css"})
        if ("preload" in rel or "prefetch" in rel) and href:
            p.resources.append({"url": urljoin(base, href), "kind": "preload"})

    for s in doc.iter("script"):
        typ = (s.get("type") or "").lower()
        if typ == "application/ld+json":
            raw = s.text_content() or ""
            try:
                data = json.loads(raw)
                types: list = []
                urls: list = []
                _walk_jsonld(data, types, urls)
                p.jsonld_types.extend(types)
                p.jsonld.append(data)
                p.resources.extend({"url": u, "kind": "jsonld"} for u in urls)
            except Exception as e:  # noqa: BLE001
                p.jsonld_errors.append(str(e)[:200])
        elif s.get("src"):
            p.resources.append({"url": urljoin(base, s.get("src")), "kind": "js"})
    for el in doc.xpath("//*[@itemtype]"):
        for t in (el.get("itemtype") or "").split():
            p.microdata_types.append(t.rstrip("/").rsplit("/", 1)[-1])
    for el in doc.xpath("//*[@typeof]"):
        for t in (el.get("typeof") or "").split():
            p.rdfa_types.append(t.split(":")[-1])

    for a in doc.iter("a"):
        href = (a.get("href") or "").strip()
        p.links.append({
            "href": href,
            "abs": urljoin(base, href) if href and not href.startswith(("javascript:", "mailto:", "tel:", "#")) else href,
            "text": " ".join(a.text_content().split())[:120],
            "area": _area(a),
            "rel": a.get("rel") or "",
        })
    for img in doc.iter("img"):
        p.img_total += 1
        if img.get("alt") is None:
            p.img_no_alt += 1
        for attr in ("src", "data-src"):
            if img.get(attr):
                p.resources.append({"url": urljoin(base, img.get(attr)), "kind": "img"})
        for part in (img.get("srcset") or "").split(","):
            u = part.strip().split(" ")[0]
            if u:
                p.resources.append({"url": urljoin(base, u), "kind": "img"})
    for tag, kind in (("iframe", "iframe"), ("source", "media"), ("video", "media")):
        for el in doc.iter(tag):
            if el.get("src"):
                p.resources.append({"url": urljoin(base, el.get("src")), "kind": kind})
    for el in doc.xpath("//*[@style]"):
        for m in re.finditer(r"url\(['\"]?([^'\")]+)", el.get("style") or ""):
            p.resources.append({"url": urljoin(base, m.group(1)), "kind": "img"})

    root = doc.find(".//body")
    root = root if root is not None else doc
    for bad in root.xpath(".//script|.//style|.//noscript|.//template"):
        bad.text = ""
    txt = " ".join(root.text_content().split())
    if with_text:
        p.text = txt[:200_000]
    p.emails = sorted(set(EMAIL_RE.findall(txt)) | {
        l["href"][7:].split("?")[0] for l in p.links if l["href"].lower().startswith("mailto:")
    })
    return p


def same_site(a: str, b: str) -> bool:
    """Stejný web: stejný host bez ohledu na www."""
    ha = urlparse(a).hostname or ""
    hb = urlparse(b).hostname or ""
    strip = lambda h: h[4:] if h.startswith("www.") else h  # noqa: E731
    return strip(ha.lower()) == strip(hb.lower())
