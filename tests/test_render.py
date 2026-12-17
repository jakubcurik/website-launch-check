"""Render lokální stránky přes Playwright. Běží offline proti http.server ve vlákně."""

import functools
import http.server
import json
import threading
from pathlib import Path

import pytest

from wlc import render
from wlc.context import AuditContext
from wlc.htmlutil import extract
from wlc.http import Resp
from wlc.profiles import Plan, load_catalog

FIXTURE = Path(__file__).parent / "fixtures" / "render_site"


class _Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _collect(self):
        if self.path.startswith("/g/collect"):
            self.send_response(204)
            self.end_headers()
            return True
        return False

    def do_GET(self):
        if not self._collect():
            super().do_GET()

    def do_POST(self):
        if not self._collect():
            self.send_response(404)
            self.end_headers()


@pytest.fixture(scope="module")
def site():
    handler = functools.partial(_Handler, directory=str(FIXTURE))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()


def _ctx(site, run_dir, probes=(), consent=None, expect=None):
    checks = load_catalog()
    for spec in checks.values():
        spec["phases"] = ["post"]
    for cid, exp in (expect or {}).items():
        checks[cid]["expect"] = exp
    plan = Plan(checks=checks, probes=list(probes), consent=dict(consent or {}),
                signature={"link_pattern": r"signature\.example", "label": "dodavatele"})
    html = (FIXTURE / "index.html").read_text(encoding="utf-8")
    ctx = AuditContext(url=site, site_type="eshop", plan=plan, run_dir=run_dir,
                       options={"render_pages": ["/kontakt.html", "/produkt/kocarek.html"]})
    ctx.home = Resp(url=site, final_url=site, status=200, text=html, headers={"content-type": "text/html"})
    ctx.page = extract(html, site)
    ctx.shared["geo"] = {"loc": "CZ"}
    return ctx


PROBES = [
    {"id": "test.cookie_after", "kind": "rendered", "stage": "after", "cookie": "consent_ok",
     "expect_regex": "^yes$", "msg": "Cookie se souhlasem chybí.", "severity": "optimal", "role": "analytics"},
    {"id": "test.banner_before", "kind": "rendered", "stage": "before", "dom_exists": "#cookie-banner",
     "msg": "Lišta chybí.", "severity": "optimal", "role": "analytics"},
    {"id": "test.datalayer", "kind": "rendered", "datalayer_regex": "\"update\"", "msg": "Update chybí."},
    {"id": "test.forbid", "kind": "rendered", "stage": "before", "forbid_html_regex": "Vítejte",
     "msg": "Stránka obsahuje zakázaný text."},
    {"id": "test.other_phase", "kind": "rendered", "phases": ["pre"], "html_regex": "x", "msg": "x"},
    {"id": "test.when_web", "kind": "rendered", "when": {"type": "web"}, "html_regex": "x", "msg": "x"},
]


@pytest.fixture(scope="module")
def rendered(site, tmp_path_factory):
    ctx = _ctx(site, tmp_path_factory.mktemp("render"), probes=PROBES,
               expect={"analytics.consent_default_denied": {"gcs": "G100"},
                       "analytics.cmp_present": {"dom": "#cookie-banner"},
                       "eshop.datalayer_ecommerce": {"events": ["view_item", "add_to_cart"]}})
    results = render.run_render(ctx)
    return ctx, {r.id: r for r in results}


def test_consent_flow(rendered):
    _, r = rendered
    assert r["analytics.cmp_present"].status == "pass"
    assert "#cookie-banner" in r["analytics.cmp_present"].msg
    assert r["analytics.cmp_present"].data["consent"]["method"] == "text"
    dd = r["analytics.consent_default_denied"]
    assert dd.status == "pass", dd.msg
    assert "gcs=G100" in dd.note
    assert r["analytics.consent_mode_v2"].status == "pass"
    assert r["analytics.ga4_hit_sent"].status == "pass", r["analytics.ga4_hit_sent"].msg
    assert r["analytics.duplicate_tags"].status == "pass"


def test_dev_checks(rendered):
    _, r = rendered
    assert r["dev.js_errors"].status == "fail"
    assert "brokenFunction" in r["dev.js_errors"].msg
    assert r["dev.failed_requests"].status == "fail"
    assert "chybi.png" in r["dev.failed_requests"].msg
    assert r["dev.layout_visual"].status == "manual"
    assert r["dev.captcha"].status == "fail"
    assert "prázdný sitekey" in r["dev.captcha"].msg


def test_footer_signature(rendered):
    _, r = rendered
    sig = r["dev.footer_signature"]
    assert sig.status == "fail", sig.msg
    assert "splývá" in sig.msg
    variants = {v["variant"] for v in sig.data["variants"]}
    assert {"desktop", "mobile", "desktop-dark"} <= variants
    assert sig.data["crops"] and all(Path(p).is_file() for p in sig.data["crops"])


def test_seo_and_eshop(rendered):
    _, r = rendered
    assert r["seo.rendered_content_match"].status == "pass"
    ec = r["eshop.datalayer_ecommerce"]
    assert ec.status == "pass", ec.msg
    assert ec.data["source"] == "datalayer" and "add_to_cart" in ec.note
    assert r["eshop.cz_conversions"].status == "pass"


def test_rendered_probes(rendered):
    _, r = rendered
    assert r["test.cookie_after"].status == "pass"
    assert r["test.banner_before"].status == "pass"
    assert r["test.datalayer"].status == "pass"
    assert r["test.forbid"].status == "fail"
    assert "test.other_phase" not in r and "test.when_web" not in r


def test_saved_outputs(rendered):
    ctx, _ = rendered
    data = json.loads((Path(ctx.run_dir) / "render.json").read_text(encoding="utf-8"))
    assert len(data["pages"]) == 6
    summary = ctx.shared["render"]
    assert summary["pages"][0]["ga4_ids"] == ["G-TEST123"]
    shots = [p for pg in summary["pages"] for p in pg["screenshots"].values() if p]
    assert shots and all(Path(p).is_file() for p in shots)


def test_profile_selector_and_ga4_expect(site, tmp_path):
    """accept_selectors z profilu má přednost a expect ga4_hits čte jen hity GA4."""
    ctx = _ctx(site, tmp_path, consent={"accept_selectors": ["#cookie-banner button"]},
               expect={"eshop.datalayer_ecommerce": {"ga4_hits": ["view_item"]}})
    ctx.options["render_pages"] = ["/produkt/kocarek.html"]
    ctx.plan.signature = {}
    for cid in ("dev.layout_visual", "dev.footer_signature", "dev.captcha"):
        ctx.plan.checks[cid]["skip"] = True
    r = {x.id: x for x in render.run_render(ctx)}
    assert r["analytics.cmp_present"].data["consent"]["method"] == "profile"
    assert r["eshop.datalayer_ecommerce"].status == "fail"
    assert "v hitu GA4" in r["eshop.datalayer_ecommerce"].msg


def test_cz_conversions_rules():
    cap = {"variant": "desktop", "trackers": [
        {"phase": "before", "url": "https://c.seznam.cz/js/rc.js"},
        {"phase": "before", "url": "https://c.seznam.cz/retargeting?id=123&consent=1"}]}
    res = render._cz_conversions([cap])
    assert res.status == "fail" and "consent=1" in res.msg
    cap["trackers"][1]["url"] = "https://c.seznam.cz/retargeting?id=123&consent=0"
    assert render._cz_conversions([cap]).status == "pass"


def test_classify_request_defaults():
    trackers = render.load_trackers()
    t = render.classify_request("https://www.googletagmanager.com/gtm.js?id=GTM-ABC12", trackers)
    assert t["tid"] == "GTM-ABC12"
    t = render.classify_request("https://c.seznam.cz/retargeting?id=55&consent=0", trackers)
    assert t["consent"] == "0"
