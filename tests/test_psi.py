"""Offline testy modulu psi s nahranou odpovědí PageSpeed Insights v5."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from wlc import psi
from wlc.context import AuditContext
from wlc.profiles import Plan, load_catalog

FIX = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def make_ctx(phase="post", **opts) -> AuditContext:
    return AuditContext(url="https://www.example.cz/", phase=phase,
                        plan=Plan(checks=load_catalog()), options=opts)


@pytest.fixture
def api(monkeypatch):
    """Náhrada fetch_psi. Odpověď jde nastavit přes api.mobile a api.desktop."""
    class Api:
        mobile = (200, load("psi_mobile.json"), "")
        desktop = (200, load("psi_mobile.json"), "")
        calls: list = []

    def fake(url, strategy, key):
        Api.calls.append((url, strategy, key))
        return Api.mobile if strategy == "mobile" else Api.desktop

    monkeypatch.setattr(psi, "fetch_psi", fake)
    monkeypatch.delenv(psi.KEY_ENV, raising=False)
    return Api


def test_parse_keeps_zero_cls():
    parsed = psi.parse_psi(load("psi_mobile.json"))
    assert parsed["lab"]["cls"] == 0.0
    assert parsed["field"]["cls"] == 0.0
    assert parsed["field"]["lcp_ms"] == 3100 and parsed["field"]["inp_ms"] == 180
    assert parsed["field"]["source"] == "url"
    assert parsed["lab"]["score"] == 0.72


def test_mobile_field_data(api):
    [res] = psi.run_psi(make_ctx())
    assert res.id == "seo.cwv_mobile"
    assert res.status == "warn"
    assert res.msg.startswith("Mobil: LCP 3,1 s, CLS 0,00, INP 180 ms. Skóre 72.")
    assert "LCP je nad limitem 2,5 s." in res.msg
    assert ";" not in res.msg
    assert res.data["mobile_eval"]["lcp_ms"] == {"value": 3100.0, "source": "CrUX"}
    assert "desktop" in res.data and "desktop_eval" in res.data
    assert {c[1] for c in api.calls} == {"mobile", "desktop"}
    assert api.calls[0][0] == "https://www.example.cz/"


def test_zero_field_cls_wins_over_bad_lab(api):
    data = load("psi_mobile.json")
    data["lighthouseResult"]["audits"]["cumulative-layout-shift"]["numericValue"] = 0.3
    api.mobile = (200, data, "")
    [res] = psi.run_psi(make_ctx())
    assert res.data["mobile_eval"]["cls"] == {"value": 0.0, "source": "CrUX"}
    assert "CLS je nad" not in res.msg


def test_lab_only_zero_cls_is_not_missing(api):
    data = load("psi_mobile.json")
    data["loadingExperience"] = {"id": "x"}
    data["originLoadingExperience"] = {}
    api.mobile = (200, data, "")
    [res] = psi.run_psi(make_ctx())
    assert res.data["mobile_eval"]["cls"] == {"value": 0.0, "source": "lab"}
    assert "inp_ms" not in res.data["mobile_eval"]
    assert "INP bez dat CrUX nejde změřit." in res.msg
    assert res.status == "warn"  # lab LCP 3,5 s


def test_origin_fallback(api):
    data = load("psi_mobile.json")
    data["loadingExperience"] = {}
    api.mobile = (200, data, "")
    [res] = psi.run_psi(make_ctx())
    assert "Data CrUX jsou za celou doménu." in res.msg
    assert "INP v datech CrUX chybí." in res.msg
    assert res.data["mobile_eval"]["lcp_ms"]["value"] == 2900


def test_poor_is_fail(api):
    data = copy.deepcopy(load("psi_mobile.json"))
    data["loadingExperience"]["metrics"]["INTERACTION_TO_NEXT_PAINT"]["percentile"] = 650
    api.mobile = (200, data, "")
    [res] = psi.run_psi(make_ctx())
    assert res.status == "fail" and "INP je nad limitem 200 ms." in res.msg


def test_all_good_is_pass(api):
    data = load("psi_mobile.json")
    data["loadingExperience"]["metrics"]["LARGEST_CONTENTFUL_PAINT_MS"]["percentile"] = 1800
    api.mobile = (200, data, "")
    [res] = psi.run_psi(make_ctx())
    assert res.status == "pass"


def test_quota_without_key(api):
    api.mobile = (429, load("psi_429.json"), "")
    api.desktop = (429, load("psi_429.json"), "")
    [res] = psi.run_psi(make_ctx())
    assert res.status == "error"
    assert "GOOGLE_PSI_API_KEY" in res.msg and "429" in res.msg


def test_quota_with_key(api, monkeypatch):
    monkeypatch.setenv(psi.KEY_ENV, "test-key")
    api.mobile = (429, load("psi_429.json"), "")
    [res] = psi.run_psi(make_ctx())
    assert res.status == "error" and "vyčerpal kvótu" in res.msg
    assert api.calls[0][2] == "test-key"


def test_invalid_key_and_lighthouse_error(api):
    api.mobile = (400, {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.",
                                  "errors": [{"reason": "badRequest"}]}}, "")
    [res] = psi.run_psi(make_ctx())
    assert res.status == "error" and "neplatný" in res.msg
    api.mobile = (500, {"error": {"code": 500, "message": "Lighthouse returned error: NO_FCP."}}, "")
    [res] = psi.run_psi(make_ctx())
    assert res.msg == "PageSpeed API vrátilo HTTP 500. Zpráva: Lighthouse returned error: NO_FCP."


def test_timeout(api):
    api.mobile = (None, None, "PageSpeed API neodpovědělo do 90 s.")
    [res] = psi.run_psi(make_ctx())
    assert res.status == "error" and res.msg == "PageSpeed API neodpovědělo do 90 s."


def test_phase_and_option(api):
    assert psi.run_psi(make_ctx(phase="pre")) == []
    [res] = psi.run_psi(make_ctx(psi=False))
    assert res.status == "skip"
    assert api.calls == []
