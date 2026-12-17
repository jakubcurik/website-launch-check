"""Testy procházení webu (wlc.crawl) proti malému lokálnímu serveru. Běží offline."""

from __future__ import annotations

import csv
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from wlc import crawl
from wlc.context import AuditContext
from wlc.profiles import Plan, load_catalog

SITE = Path(__file__).parent / "fixtures" / "crawl" / "site"

PAGES = {
    "/": "index.html",
    "/o-nas/": "o-nas.html",
    "/sluzby/": "sluzby.html",
    "/noindex/": "noindex.html",
    "/sirotek/": "sirotek.html",
}
REDIRECTS = {"/presmerovani": "/sluzby/"}
BLOG_POSTS = 60


def _blog_index() -> str:
    links = "".join(f'<li><a href="/blog/clanek-{i}">Článek {i}</a></li>' for i in range(1, BLOG_POSTS + 1))
    return (f"<!doctype html><html lang=cs><head><meta charset=utf-8><title>Blog</title></head>"
            f"<body><header><nav><a href='/'>Domů</a></nav></header><main><h1>Blog</h1><ul>{links}</ul></main></body></html>")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D401 - ticho v testech
        pass

    def _send(self, status: int, body: bytes, ctype: str = "text/html; charset=utf-8", extra: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self):  # noqa: N802
        self.do_GET()

    def do_GET(self):  # noqa: N802
        origin = f"http://{self.headers.get('Host')}"
        path = self.path.split("?")[0]
        if path in REDIRECTS:
            return self._send(301, b"", extra={"Location": REDIRECTS[path]})
        if path in PAGES:
            return self._send(200, (SITE / PAGES[path]).read_bytes())
        if path in ("/robots.txt", "/sitemap.xml"):
            text = (SITE / path.lstrip("/")).read_text(encoding="utf-8").replace("{origin}", origin)
            ctype = "text/plain" if path.endswith(".txt") else "application/xml"
            return self._send(200, text.encode(), ctype)
        if path == "/style.css":
            return self._send(200, b"body{}", "text/css")
        if path == "/blog/":
            return self._send(200, _blog_index().encode())
        if path.startswith("/blog/clanek-"):
            body = f"<html><head><title>{path}</title></head><body><main><h1>{path}</h1></main></body></html>"
            return self._send(200, body.encode())
        return self._send(404, b"<html><body><h1>404</h1></body></html>")


@pytest.fixture(scope="module")
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _ctx(origin: str, tmp: Path, **options) -> AuditContext:
    plan = Plan(checks=load_catalog(), staging_patterns=[r"\.webflow\.io$"])
    opts = {"concurrency": 4, "external_max": 0, "crawl_start_delay": 0, "old_domains": ["stary-web.cz"],
            "old_urls": [origin + "/stara-sluzba/"]}
    opts.update(options)
    return AuditContext(url=origin + "/", phase="post", plan=plan, run_dir=tmp / "run", state_dir=tmp / "state",
                        options=opts)


@pytest.fixture(scope="module")
def crawled(server, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("crawl")
    ctx = _ctx(server, tmp)
    results = crawl.run_crawl(ctx)
    return ctx, results


def _by_id(results, cid):
    return [x for x in results if x.id == cid]


def _findings(results, cid):
    return [x for x in results if x.id == cid and x.status in ("fail", "warn")]


# --------------------------------------------------------------------------- jednotkové


def test_norm_url():
    assert crawl.norm_url("HTTPS://Example.CZ:443/a#x") == "https://example.cz/a"
    assert crawl.norm_url("http://example.cz") == "http://example.cz/"
    assert crawl.norm_url("mailto:a@b.cz") == ""
    assert crawl.norm_url("http://example.cz:8080/a?b=1") == "http://example.cz:8080/a?b=1"


def test_path_template():
    assert crawl.path_template("https://x.cz/blog/clanek-12") == "/blog/{n}"
    assert crawl.path_template("https://x.cz/blog/muj-clanek/") == "/blog/{s}/"
    assert crawl.path_template("https://x.cz/kontakt/") == "/kontakt/"
    assert crawl.path_template("https://x.cz/kategorie?page=3&sort=a") == "/kategorie?page&sort"


def test_test_phone():
    assert crawl._is_test_phone("+420 123 456 789")
    assert crawl._is_test_phone("000 000 000")
    assert not crawl._is_test_phone("+420 602 111 222")


# --------------------------------------------------------------------------- procházení


def test_crawl_outputs(crawled):
    ctx, _ = crawled
    for name in ("crawl.jsonl", "links.csv", "crawl-summary.json"):
        assert (ctx.run_dir / name).is_file(), name
    summary = json.loads((ctx.run_dir / "crawl-summary.json").read_text(encoding="utf-8"))
    assert summary["html_pages"] >= 6
    assert ctx.shared["crawl"]["pages"] == summary["pages"]
    assert ctx.shared["sitemap_urls"]
    with (ctx.run_dir / "links.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert any(r["target"].endswith("/neexistuje/") and r["target_status"] == "404" for r in rows)


def test_broken_footer_link_is_critical(crawled):
    _, results = crawled
    hits = [x for x in _findings(results, "links.internal_broken") if x.data["target"].endswith("/neexistuje/")]
    assert len(hits) == 1, [x.msg for x in results if x.id == "links.internal_broken"]
    hit = hits[0]
    assert hit.severity == "critical"
    assert hit.data["best_area"] == "footer"
    assert hit.data["pages"] >= 3
    assert "v patičce" in hit.msg and "404" in hit.msg


def test_redirecting_internal_link(crawled):
    _, results = crawled
    hits = _findings(results, "links.internal_redirect")
    assert any(x.data["target"].endswith("/presmerovani") for x in hits)
    assert not _findings(results, "links.redirect_chain")


def test_staging_link(crawled):
    _, results = crawled
    hits = _findings(results, "links.staging")
    assert len(hits) == 1
    assert "webflow.io" in hits[0].data["target"]


def test_old_domain_link(crawled):
    _, results = crawled
    hits = _findings(results, "links.old_domain")
    assert len(hits) == 1
    assert "stary-web.cz" in hits[0].msg


def test_old_url_unmapped(crawled):
    _, results = crawled
    hits = _findings(results, "links.old_url_unmapped")
    assert len(hits) == 1 and hits[0].data["target"].endswith("/stara-sluzba/")
    # Stará URL se nehlásí podruhé jako rozbitý interní odkaz
    assert not any(x.data.get("target", "").endswith("/stara-sluzba/") for x in _findings(results, "links.internal_broken"))


def test_lorem_ipsum(crawled):
    _, results = crawled
    labels = {x.data["target"] for x in _findings(results, "content.placeholder_text")}
    assert "lorem ipsum" in labels


def test_test_contacts(crawled):
    _, results = crawled
    targets = {x.data["target"] for x in _findings(results, "content.test_contacts")}
    assert "test@example.com" in targets
    assert "123456789" in targets


def test_sitemap_noindex(crawled):
    _, results = crawled
    hit = _by_id(results, "seo.sitemap_urls_ok")[0]
    assert hit.status == "fail"
    assert any(x["url"].endswith("/noindex/") for x in hit.data["noindex"])
    noidx = _findings(results, "links.to_noindex")
    assert any(x.data["target"].endswith("/noindex/") for x in noidx)


def test_orphan_sitemap_url(crawled):
    _, results = crawled
    hit = _by_id(results, "links.orphan")[0]
    assert hit.status == "fail"
    assert [u for u in hit.data["urls"] if u.endswith("/sirotek/")]
    assert not [u for u in hit.data["urls"] if u.endswith("/o-nas/")]


def test_template_cap(crawled):
    ctx, _ = crawled
    pages = [json.loads(line) for line in (ctx.run_dir / "crawl.jsonl").read_text(encoding="utf-8").splitlines()]
    blog = [p for p in pages if "/blog/clanek-" in p["url"]]
    assert len(blog) == 50
    summary = json.loads((ctx.run_dir / "crawl-summary.json").read_text(encoding="utf-8"))
    assert summary["template_capped"].get("/blog/{n}") == BLOG_POSTS - 50


def test_other_findings(crawled):
    _, results = crawled
    res = _findings(results, "links.resource_broken")
    assert any(x.data["target"].endswith("/img/chybi.jpg") and x.severity == "optimal" for x in res)
    assert not any(x.data["target"].endswith("/style.css") for x in res)
    assert _findings(results, "links.placeholder")[0].data["count"] == 1
    anchors = _findings(results, "links.anchor_missing")
    assert [x.data["target"] for x in anchors] == [x.data["target"] for x in anchors if x.data["target"].endswith("#neexistuje")]
    assert len(anchors) == 1
    titles = _by_id(results, "seo.title_unique")[0]
    assert titles.status == "fail" and titles.data["groups"][0]["value"] == "Stejný title"
    assert _by_id(results, "links.external_broken")[0].status == "skip"
    assert _by_id(results, "dev.no_5xx_sample")[0].status == "pass"


def test_messages_czech(crawled):
    _, results = crawled
    for x in results:
        assert x.msg, x.id
        assert ";" not in x.msg, x.msg


def test_inventory(server, tmp_path):
    ctx = _ctx(server, tmp_path)
    urls = crawl.inventory(server + "/", ctx, max_pages=30)
    assert server + "/o-nas/" in urls
    assert server + "/sirotek/" in urls  # ze sitemapy
    assert not any(u.endswith("/neexistuje/") for u in urls)
    data = json.loads((ctx.state_dir / "old-urls.json").read_text(encoding="utf-8"))
    assert data["urls"] == urls and data["source"] == server + "/"
