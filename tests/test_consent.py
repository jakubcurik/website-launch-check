"""Dekodér gcs a gcd a tabulky generic.md 3.5."""

from types import SimpleNamespace

import pytest

from wlc import consent


# --- gcs (generic.md 3.1) -------------------------------------------------------------

@pytest.mark.parametrize("raw, ad, an, ok", [
    ("G100", "denied", "denied", True),
    ("G110", "granted", "denied", True),
    ("G101", "denied", "granted", True),
    ("G111", "granted", "granted", True),
    ("G11-", "granted", "unset", True),
    ("G1-0", "unset", "denied", True),
    ("G200", None, None, False),
    ("X", None, None, False),
])
def test_decode_gcs(raw, ad, an, ok):
    d = consent.decode_gcs(raw)
    assert d["ok"] is ok
    assert d["ad_storage"] == ad
    assert d["analytics_storage"] == an


def test_decode_gcs_missing():
    d = consent.decode_gcs(None)
    assert d["present"] is False and d["ok"] is False


# --- gcd (generic.md 3.2–3.4) ---------------------------------------------------------

@pytest.mark.parametrize("letter, default, update, state", [
    ("l", None, None, "unset"),
    ("m", None, "denied", "denied"),
    ("n", None, "granted", "granted"),
    ("p", "denied", None, "denied"),
    ("q", "denied", "denied", "denied"),
    ("r", "denied", "granted", "granted"),
    ("t", "granted", None, "granted"),
    ("u", "granted", "denied", "denied"),
    ("v", "granted", "granted", "granted"),
])
def test_gcd_letters(letter, default, update, state):
    d = consent.decode_gcd_letter(letter)
    assert (d["default"], d["update"], d["state"]) == (default, update, state)
    assert d["uncertain"] is False


@pytest.mark.parametrize("raw, letters, uncertain", [
    ("13p3p3p2p5l1", {"ad_storage": "p", "analytics_storage": "p", "ad_user_data": "p", "ad_personalization": "p"}, False),
    ("13r3rPr2r5l1", {"ad_storage": "r", "analytics_storage": "r", "ad_user_data": "r", "ad_personalization": "r"}, False),
    ("13t3tPt2t5l1", {"ad_storage": "t", "analytics_storage": "t", "ad_user_data": "t", "ad_personalization": "t"}, False),
    ("13p3t3p2p7l1", {"ad_storage": "p", "analytics_storage": "t", "ad_user_data": "p", "ad_personalization": "p"}, False),
    ("13l3l3l2l1l1", {"ad_storage": "l", "analytics_storage": "l", "ad_user_data": "l", "ad_personalization": "l"}, False),
    ("13n3l3n2n5l1", {"ad_storage": "n", "analytics_storage": "l", "ad_user_data": "n", "ad_personalization": "n"}, False),
    ("13P3p3p2p5l1", {"ad_storage": "p", "analytics_storage": "p", "ad_user_data": "p", "ad_personalization": "p"}, True),
])
def test_decode_gcd_examples(raw, letters, uncertain):
    d = consent.decode_gcd(raw)
    assert d["ok"]
    assert consent.gcd_letters(d) == letters
    assert d["uncertain"] is uncertain


@pytest.mark.parametrize("raw", ["13x3p3p2p5l1", "13p3p", ""])
def test_decode_gcd_invalid(raw):
    d = consent.decode_gcd(raw)
    assert d["ok"] is False


def test_unknown_gcd_char_gives_error_not_fail():
    res = _eval(before=[_ga4("G100", "13x3p3p2p5l1")])
    assert res["analytics.consent_default_denied"].status == "error"


# --- ics (generic.md 4.2) -------------------------------------------------------------

def test_read_ics_v2_and_ignores_wait_for_update():
    ics = {"entries": {
        "ad_storage": {"default": False, "implicit": True}, "analytics_storage": {"default": False},
        "ad_user_data": {"default": False, "update": True}, "ad_personalization": {"default": False},
        "wait_for_update": {"default": 500}}, "flags": {"usedDefault": True}}
    r = consent.read_ics(ics)
    assert r["v2"] is True
    assert "wait_for_update" not in r["types"]
    assert r["types"]["ad_user_data"]["state"] == "granted"
    assert r["types"]["ad_storage"]["state"] == "denied"


def test_read_ics_v1():
    r = consent.read_ics({"entries": {"ad_storage": {"default": False}, "analytics_storage": {"default": False}}})
    assert r["present"] and not r["v2"]


def test_datalayer_events_and_consent():
    dl = [{"args": ["consent", "default", {"ad_storage": "denied", "ad_user_data": "denied"}]},
          {"args": ["event", "view_item", {}]}, {"obj": {"event": "gtm.js"}}]
    assert consent.datalayer_events(dl) == ["view_item", "gtm.js"]
    assert consent.datalayer_consent(dl)[0]["cmd"] == "default"


# --- požadavky ------------------------------------------------------------------------

def test_parse_ga4_hit_with_post_batch():
    url = "https://region1.google-analytics.com/g/collect?v=2&tid=G-ABC123&gcs=G100&gcd=13p3p3p2p5l1"
    h = consent.parse_google_hit(url, "en=page_view&_et=1\nen=scroll")
    assert h["kind"] == "ga4" and h["tid"] == "G-ABC123"
    assert h["events"] == ["page_view", "scroll"]


def test_parse_signals_copy_and_ads():
    s = consent.parse_google_hit("https://stats.g.doubleclick.net/g/collect?v=2&tid=G-ABC123&gcs=G111")
    assert s["signals_copy"] is True
    a = consent.parse_google_hit("https://googleads.g.doubleclick.net/pagead/viewthroughconversion/123456789/?gcd=13p3p3p2p5l1")
    assert a["kind"] == "ads" and a["tid"] == "AW-123456789"
    assert consent.parse_google_hit("https://example.com/app.js") is None


# --- tabulky 3.5 ----------------------------------------------------------------------

def _ga4(gcs, gcd, events=("page_view",), tid="G-TEST1"):
    return {"kind": "ga4", "tid": tid, "gcs": gcs, "gcd": gcd, "events": list(events), "host": "x"}


def _ads(gcd):
    return {"kind": "ads", "tid": "AW-1", "gcs": None, "gcd": gcd, "events": [], "host": "x"}


def _ctx(loc="CZ"):
    return SimpleNamespace(shared={"geo": {"loc": loc}}, enabled=lambda cid: True)


def _eval(before=(), after=(), clicked=True, ics_before=None, cookies=(), google_tag=True, loc="CZ", cmp="Test"):
    b = {"hits": list(before), "ics": ics_before, "cookies": list(cookies), "google_tag": google_tag, "cmp": cmp}
    a = {"hits": list(after), "clicked": clicked, "method": "cmp", "cmp": cmp, "google_tag": google_tag}
    return {r.id: r for r in consent.evaluate(b, a, _ctx(loc))}


# Před souhlasem
def test_before_no_hit_pass():
    r = _eval(after=[_ga4("G111", "13r3r3r2r5l1")])
    assert r["analytics.consent_default_denied"].status == "pass"
    assert "Basic" in r["analytics.consent_default_denied"].msg


def test_before_g100_all_p_pass_both():
    r = _eval(before=[_ga4("G100", "13p3p3p2p5l1")], after=[_ga4("G111", "13r3r3r2r5l1")])
    assert r["analytics.consent_default_denied"].status == "pass"
    assert r["analytics.consent_mode_v2"].status == "pass"


def test_before_no_gcs_and_l_letters_fail():
    r = _eval(before=[_ga4(None, "13l3l3l2l1l1")])
    assert r["analytics.consent_default_denied"].status == "fail"
    assert "Consent Mode neběží" in r["analytics.consent_default_denied"].msg


@pytest.mark.parametrize("gcs", ["G101", "G110", "G111"])
def test_before_granted_gcs_fail(gcs):
    r = _eval(before=[_ga4(gcs, "13p3p3p2p5l1")])
    assert r["analytics.consent_default_denied"].status == "fail"
    assert f"gcs={gcs}" in r["analytics.consent_default_denied"].msg


def test_before_letter_t_fail():
    r = _eval(before=[_ga4("G101", "13p3t3p2p7l1")])
    res = r["analytics.consent_default_denied"]
    assert res.status == "fail"


def test_before_letter_t_with_g100_fail():
    r = _eval(before=[_ga4("G100", "13t3p3p2p5l1")])
    assert r["analytics.consent_default_denied"].status == "fail"
    assert "výchozí stav souhlasu je granted" in r["analytics.consent_default_denied"].msg.lower()


def test_before_v1_fail_mode_v2():
    r = _eval(before=[_ga4("G100", "13p3p3l2l5l1")])
    assert r["analytics.consent_default_denied"].status == "pass"
    assert r["analytics.consent_mode_v2"].status == "fail"
    assert "v1" in r["analytics.consent_mode_v2"].msg


@pytest.mark.parametrize("gcd", ["13r3r3r2r5l1", "13n3n3n2n5l1"])
def test_before_granted_without_click_fail(gcd):
    r = _eval(before=[_ga4("G100", gcd)])
    res = r["analytics.consent_default_denied"]
    assert res.status == "fail"
    assert "user agent" in res.msg


def test_before_v_letter_fail():
    r = _eval(before=[_ga4("G111", "13v3v3v2v5l1")])
    assert r["analytics.consent_default_denied"].status == "fail"


def test_before_cookie_ga_fail():
    r = _eval(cookies=["_ga", "PHPSESSID"])
    assert r["analytics.consent_default_denied"].status == "fail"
    assert "_ga" in r["analytics.consent_default_denied"].msg


# Po souhlasu
def test_after_g111_r_pass():
    r = _eval(before=[_ga4("G100", "13p3p3p2p5l1")], after=[_ga4("G111", "13r3r3r2r5l1")])
    assert r["analytics.ga4_hit_sent"].status == "pass"


def test_after_g111_v_pass():
    r = _eval(after=[_ga4("G111", "13v3v3v2v5l1")])
    assert r["analytics.ga4_hit_sent"].status == "pass"


def test_after_n_letters_warn_mode_v2():
    r = _eval(after=[_ga4("G111", "13n3n3n2n5l1")])
    assert r["analytics.ga4_hit_sent"].status == "pass"
    assert r["analytics.consent_mode_v2"].status == "warn"
    assert "update" in r["analytics.consent_mode_v2"].msg


def test_after_gcs_dash_warn():
    r = _eval(after=[_ga4("G11-", "13n3l3n2n5l1")])
    assert r["analytics.consent_mode_v2"].status == "warn"


@pytest.mark.parametrize("gcd", ["13q3q3q2q5l1", "13m3m3m2m5l1", "13p3p3p2p5l1"])
def test_after_denied_letters_fail(gcd):
    r = _eval(after=[_ga4("G100", gcd)])
    res = r["analytics.ga4_hit_sent"]
    assert res.status == "fail"
    assert "screenshotu" in res.msg


def test_after_no_ga4_with_tag_fail():
    r = _eval(after=[], google_tag=True)
    assert r["analytics.ga4_hit_sent"].status == "fail"


def test_after_no_ga4_without_tag_skip():
    r = _eval(after=[], google_tag=False)
    assert r["analytics.ga4_hit_sent"].status == "skip"
    assert r["analytics.consent_mode_v2"].status == "skip"


def test_ads_fallback_when_no_ga4():
    r = _eval(before=[_ads("13t3t3t2t5l1")])
    assert r["analytics.consent_default_denied"].status == "fail"
    assert "Google Ads" in r["analytics.consent_default_denied"].msg


def test_ads_fallback_pass():
    r = _eval(before=[_ads("13p3p3p2p5l1")])
    assert r["analytics.consent_default_denied"].status == "pass"
    assert r["analytics.consent_mode_v2"].status == "pass"


def test_ics_is_main_source_for_v2():
    ics = {"entries": {"ad_storage": {"default": False}, "analytics_storage": {"default": False},
                       "ad_user_data": {"default": False}, "ad_personalization": {"default": False}}}
    r = _eval(ics_before=ics, after=[_ga4("G111", "13r3r3r2r5l1")])
    assert r["analytics.consent_mode_v2"].status == "pass"


def test_ics_v1_fail():
    ics = {"entries": {"ad_storage": {"default": False}, "analytics_storage": {"default": False}}}
    r = _eval(ics_before=ics)
    assert r["analytics.consent_mode_v2"].status == "fail"


def test_no_click_with_cmp_is_error():
    r = _eval(after=[], clicked=False)
    assert r["analytics.ga4_hit_sent"].status == "error"


# Region
def test_outside_eea_downgrades_fail_to_warn():
    r = _eval(before=[_ga4("G111", "13t3t3t2t5l1")], loc="US")
    res = r["analytics.consent_default_denied"]
    assert res.status == "warn"
    assert "US" in res.note and "EHP" in res.note


def test_inside_eea_keeps_fail():
    r = _eval(before=[_ga4("G111", "13t3t3t2t5l1")], loc="CZ")
    assert r["analytics.consent_default_denied"].status == "fail"
    assert r["analytics.consent_default_denied"].note == ""


# Duplicity
def test_duplicate_page_view_fail():
    r = _eval(after=[_ga4("G111", "13r3r3r2r5l1"), _ga4("G111", "13r3r3r2r5l1")])
    assert r["analytics.duplicate_tags"].status == "fail"


def test_signals_copy_not_duplicate():
    copy = dict(_ga4("G111", "13r3r3r2r5l1"), signals_copy=True)
    r = _eval(after=[_ga4("G111", "13r3r3r2r5l1"), copy])
    assert r["analytics.duplicate_tags"].status == "pass"


def test_two_ids_not_duplicate():
    r = _eval(after=[_ga4("G111", "13r3r3r2r5l1", tid="G-A"), _ga4("G111", "13r3r3r2r5l1", tid="G-B")])
    assert r["analytics.duplicate_tags"].status == "pass"


def test_merge_takes_worst():
    a = consent.evaluate({"hits": []}, {"hits": [_ga4("G111", "13r3r3r2r5l1")], "clicked": True}, _ctx())
    b = consent.evaluate({"hits": [_ga4("G111", "13t3t3t2t5l1")]}, {"hits": [], "clicked": True}, _ctx())
    merged = {r.id: r for r in consent.merge([("https://a/", a), ("https://a/b", b)])}
    assert merged["analytics.consent_default_denied"].status == "fail"
    assert merged["analytics.consent_default_denied"].evidence.startswith("https://a/b")
