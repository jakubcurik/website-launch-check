"""Offline testy modulu domain: RDAP, DNS a TLS jsou nahrazené daty v testu."""

from __future__ import annotations

import json
import types
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import dns.exception
import dns.resolver
import dns.rrset
import pytest

from wlc import domain
from wlc.context import AuditContext
from wlc.profiles import Plan, load_catalog

FIX = Path(__file__).parent / "fixtures"
ZONE = "example-klient.cz"
OLD_IP = "185.1.1.1"
NEW_IP = "203.0.113.10"
AUTH_IPS = ("46.28.104.66", "46.28.104.67")


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


class FakeDNS:
    """Náhrada domain._query: tabulka (jméno, typ) → odpověď, volitelně podle serveru."""

    def __init__(self, base: dict, per_server: dict | None = None):
        self.base = base
        self.per_server = per_server or {}
        self.calls: list[tuple] = []

    def __call__(self, name, rdtype, server=None):
        self.calls.append((name, rdtype, server))
        key = (name.lower().rstrip("."), rdtype)
        rec = self.per_server.get(server, {}).get(key, self.base.get(key))
        out = {"values": [], "ttl": None, "cname": None, "nx": False, "error": None}
        if rec:
            out.update(rec)
        return out


def base_zone() -> dict:
    return {
        (ZONE, "SOA"): {"values": ["ns.wedos.net. hostmaster.wedos.com. 1 2 3 4 5"], "ttl": 300},
        (ZONE, "A"): {"values": [OLD_IP], "ttl": 3600},
        (ZONE, "NS"): {"values": ["ns.wedos.eu", "ns.wedos.net"], "ttl": 3600},
        (ZONE, "MX"): {"values": ["1 aspmx.l.google.com", "5 alt1.aspmx.l.google.com"], "ttl": 3600},
        (ZONE, "TXT"): {"values": ["google-site-verification=abc123", "seznam-site-verification=def456",
                                    "v=spf1 include:_spf.google.com ~all"], "ttl": 3600},
        (ZONE, "CAA"): {"values": ['0 issue "digicert.com"'], "ttl": 3600},
        (ZONE, "DS"): {"values": ["12345 13 2 ABCDEF"], "ttl": 3600},
        (f"www.{ZONE}", "CNAME"): {"values": [ZONE], "ttl": 300},
        (f"www.{ZONE}", "A"): {"values": [OLD_IP], "ttl": 3600, "cname": ZONE},
        (f"_dmarc.{ZONE}", "TXT"): {"values": ["v=DMARC1; p=none"], "ttl": 3600},
        (f"google._domainkey.{ZONE}", "TXT"): {"values": ["v=DKIM1; k=rsa; p=MIIBIjAN"], "ttl": 3600},
        ("ns.wedos.net", "A"): {"values": [AUTH_IPS[1]], "ttl": 3600},
    }


def switched() -> dict:
    """Stav autoritativních serverů po přepnutí: nová IP, změněné MX, chybí ověření Seznamu."""
    return {
        (ZONE, "A"): {"values": [NEW_IP], "ttl": 300},
        (f"www.{ZONE}", "A"): {"values": [NEW_IP], "ttl": 300, "cname": ZONE},
        (ZONE, "MX"): {"values": ["10 mx.hosting.example"], "ttl": 3600},
        (ZONE, "TXT"): {"values": ["google-site-verification=abc123",
                                    "v=spf1 include:_spf.google.com ~all"], "ttl": 3600},
    }


def tls_ok(san=(ZONE, f"www.{ZONE}"), days=60, issuer="Let's Encrypt"):
    ts = (datetime.now(timezone.utc) + timedelta(days=days, hours=1)).timestamp()
    return {"ok": True, "issuer": issuer, "issuer_cn": "R11",
            "not_after": datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat(),
            "not_after_ts": ts, "san": list(san), "ca_id": domain._ca_id(issuer)}


def make_ctx(tmp_path, phase="pre", url=f"https://{ZONE}/", **opts) -> AuditContext:
    return AuditContext(url=url, phase=phase, plan=Plan(checks=load_catalog()),
                        state_dir=tmp_path, options=opts)


@pytest.fixture
def env(monkeypatch):
    """Výchozí prostředí: .cz RDAP, původní zóna, platný certifikát, datum 2026-12-17."""
    state = types.SimpleNamespace(rdap=load("rdap_cz.json"), dns=FakeDNS(base_zone()), tls=tls_ok())
    monkeypatch.setattr(domain, "fetch_rdap", lambda ctx, d: (state.rdap, ""))
    monkeypatch.setattr(domain, "_query", lambda *a, **k: state.dns(*a, **k))
    monkeypatch.setattr(domain, "_tls_info", lambda host, ip=None, port=443: state.tls)
    monkeypatch.setattr(domain, "_today", lambda: date(2026, 12, 17))
    return state


def by_id(results):
    return {x.id: x for x in results}


# ---------------------------------------------------------------------------


def test_parse_rdap_cz_has_handles_only():
    info = domain.parse_rdap(load("rdap_cz.json"))
    assert info["registrar"] == "WEDOS Internet, a.s."
    assert info["registrar_handle"] == "REG-WEDOS"
    assert info["handles"] == {"registrant": ["KLIENT-SRO"], "administrative": ["AGENTURA", "JAN-NOVAK"]}
    assert info["dnssec"] is True and info["keyset"] == "AUTO-ABCDEF123"
    assert info["nameservers"] == ["ns.wedos.net", "ns.wedos.eu"]
    assert info["glue"] == {"ns.wedos.eu": ["46.28.104.66"]}
    dumped = json.dumps(info, ensure_ascii=False)
    assert "Jan Novák" not in dumped and "jan@example.cz" not in dumped


def test_parse_rdap_com():
    info = domain.parse_rdap(load("rdap_com.json"))
    assert info["registrar"] == "MarkMonitor Inc."
    assert info["dnssec"] is False
    assert info["nameservers"] == ["elliott.ns.cloudflare.com", "hera.ns.cloudflare.com"]
    assert "abuse@example.net" not in json.dumps(info)


def test_pre_phase_full(env, tmp_path):
    res = by_id(domain.run_domain(make_ctx(tmp_path, own_handles="AGENTURA")))
    assert set(res) == {"pre.domain_registrar", "pre.domain_expiry", "pre.domain_status", "pre.dnssec",
                        "pre.ns_provider", "pre.dns_snapshot", "pre.ttl", "pre.mail_records",
                        "pre.verification_txt", "pre.caa", "dev.tls_valid"}
    reg = res["pre.domain_registrar"]
    assert reg.status == "pass" and "WEDOS Internet, a.s." in reg.msg and "spravujeme" in reg.msg
    assert "Jan Novák" not in reg.msg and reg.data["handles"]["administrative"] == ["AGENTURA", "JAN-NOVAK"]
    assert res["pre.domain_expiry"].status == "warn"
    assert res["pre.domain_expiry"].msg.startswith("Doména vyprší 2027-01-05. Zbývá 19 dní.")
    assert res["pre.domain_status"].status == "pass"
    assert res["pre.dnssec"].status == "warn" and "AUTO-ABCDEF123" in res["pre.dnssec"].evidence
    ns = res["pre.ns_provider"]
    assert ns.status == "manual" and "Wedos" in ns.msg
    assert res["pre.ttl"].status == "warn"
    assert res["pre.ttl"].msg.startswith("TTL je vysoké: @ A 3600 s. Sniž ho na 300 s")
    assert res["pre.ttl"].data["ttl"] == {"@ A": 3600, "www CNAME": 300}
    mail = res["pre.mail_records"]
    assert mail.status == "pass" and "Google Workspace" in mail.msg and "DKIM (google)" in mail.msg
    ver = res["pre.verification_txt"]
    assert "Google Search Console" in ver.msg and "Seznam Webmaster" in ver.msg
    caa = res["pre.caa"]
    assert caa.status == "fail" and "letsencrypt.org" in caa.msg and "digicert.com" in caa.msg
    tls = res["dev.tls_valid"]
    assert tls.status == "pass" and f"www.{ZONE}" in tls.msg
    snap_file = tmp_path / "dns-snapshot-2026-12-17.json"
    assert snap_file.is_file()
    snap = json.loads(snap_file.read_text(encoding="utf-8"))
    assert snap["records"]["@ MX"]["values"] == ["1 aspmx.l.google.com", "5 alt1.aspmx.l.google.com"]
    assert snap["source"] == "ns.wedos.net"
    # Záznamy jdou z autoritativního serveru, ne z veřejného resolveru
    assert any(c[2] == AUTH_IPS[1] and c[1] == "MX" for c in env.dns.calls)


def test_messages_have_no_semicolons(env, tmp_path):
    for x in domain.run_domain(make_ctx(tmp_path)):
        assert ";" not in x.msg, x.msg


def test_launch_phase_after_switch(env, tmp_path):
    domain.run_domain(make_ctx(tmp_path))  # snímek z fáze pre
    new = switched()
    env.dns = FakeDNS(base_zone(), {AUTH_IPS[0]: new, AUTH_IPS[1]: new, "1.1.1.1": new, "8.8.8.8": new})
    res = by_id(domain.run_domain(make_ctx(tmp_path, phase="launch", target_ip=NEW_IP)))
    assert res["launch.dns_authoritative"].status == "pass"
    prop = res["launch.dns_propagation"]
    assert prop.status == "warn" and prop.msg.startswith("2 ze 3 resolverů")
    mail = res["launch.mail_unchanged"]
    assert mail.status == "fail" and "MX" in mail.msg and "2026-12-17" in mail.msg
    kept = res["launch.verification_kept"]
    assert kept.status == "warn" and "Seznam Webmaster" in kept.msg


def test_launch_without_target_is_manual(env, tmp_path):
    domain.run_domain(make_ctx(tmp_path))
    res = by_id(domain.run_domain(make_ctx(tmp_path, phase="launch")))
    auth = res["launch.dns_authoritative"]
    assert auth.status == "manual" and "--target-ip" in auth.msg
    assert "stejné jako ve snímku" in auth.msg
    assert OLD_IP in auth.evidence
    assert res["launch.mail_unchanged"].status == "pass"
    assert res["launch.verification_kept"].status == "pass"


def test_launch_target_cname(env, tmp_path):
    new = {(f"www.{ZONE}", "A"): {"values": ["198.51.100.7"], "cname": "proxy.hosting.example"},
           (f"www.{ZONE}", "CNAME"): {"values": ["proxy.hosting.example"]},
           (ZONE, "A"): {"values": ["198.51.100.7"]}}
    base = base_zone()
    base[("proxy.hosting.example", "A")] = {"values": ["198.51.100.7"]}
    env.dns = FakeDNS(base, {AUTH_IPS[0]: new, AUTH_IPS[1]: new})
    res = by_id(domain.run_domain(make_ctx(tmp_path, phase="launch", target_cname="proxy.hosting.example.")))
    assert res["launch.dns_authoritative"].status == "pass"
    assert res["launch.dns_propagation"].status == "warn"
    assert res["launch.dns_propagation"].msg.startswith("Žádný ze 3 resolverů")


def test_launch_without_snapshot_skips(env, tmp_path):
    res = by_id(domain.run_domain(make_ctx(tmp_path, phase="post")))
    assert res["launch.mail_unchanged"].status == "skip"
    assert "snímek" in res["launch.mail_unchanged"].msg
    assert res["launch.verification_kept"].status == "skip"
    assert res["pre.domain_expiry"].status == "warn"
    assert "pre.ttl" not in res


def test_com_domain(env, tmp_path):
    env.rdap = load("rdap_com.json")
    zone = "example-shop.com"
    env.dns = FakeDNS({
        (zone, "SOA"): {"values": ["x"]},
        (zone, "A"): {"values": ["104.16.1.1"], "ttl": 300},
        (zone, "CAA"): {"values": ['0 issue "sectigo.com"', '0 iodef "mailto:sec@example-shop.com"']},
        ("elliott.ns.cloudflare.com", "A"): {"values": ["108.162.1.1"]},
        ("hera.ns.cloudflare.com", "A"): {"values": ["108.162.1.2"]},
    })
    env.tls = tls_ok(san=(zone,), issuer="Sectigo Limited")
    res = by_id(domain.run_domain(make_ctx(tmp_path, url=f"https://{zone}/")))
    assert res["pre.domain_status"].status == "warn"
    assert "client update prohibited" in res["pre.domain_status"].msg
    assert res["pre.dnssec"].status == "pass"
    assert "Cloudflare" in res["pre.ns_provider"].msg
    assert res["pre.ttl"].status == "pass"
    assert res["pre.caa"].status == "pass" and "sectigo.com" in res["pre.caa"].msg
    assert res["pre.mail_records"].msg.startswith("Doména nemá MX")
    assert res["pre.verification_txt"].msg == "Doména nemá ověřovací TXT záznamy."
    # www neexistuje: certifikát pro www se nekontroluje
    assert res["dev.tls_valid"].status == "pass" and "nemá DNS záznam" in res["dev.tls_valid"].msg
    assert res["pre.domain_expiry"].status == "pass"


def test_tls_failures(env, tmp_path):
    env.tls = {"ok": False, "verify": True, "error": "certificate has expired", "code": 10}
    res = by_id(domain.run_domain(make_ctx(tmp_path, phase="post")))
    assert res["dev.tls_valid"].status == "fail" and res["dev.tls_valid"].msg == "Certifikát vypršel."

    calls = {}

    def per_host(host, ip=None, port=443):
        calls[host] = True
        if host == ZONE:
            return tls_ok(san=(ZONE,))
        return {"ok": False, "verify": True, "error": "Hostname mismatch", "code": 62}

    domain_tls = domain._tls_info
    try:
        domain._tls_info = per_host
        res = by_id(domain.run_domain(make_ctx(tmp_path, phase="post")))
    finally:
        domain._tls_info = domain_tls
    assert res["dev.tls_valid"].status == "fail"
    assert f"nepokrývá www.{ZONE}" in res["dev.tls_valid"].msg

    env.tls = tls_ok(days=10)
    res = by_id(domain.run_domain(make_ctx(tmp_path, phase="post")))
    assert res["dev.tls_valid"].status == "warn" and "Zbývá 10 dní" in res["dev.tls_valid"].msg


def test_rdap_error_is_error_status(env, tmp_path, monkeypatch):
    monkeypatch.setattr(domain, "fetch_rdap", lambda ctx, d: (None, "Registr doménu example-klient.cz nezná."))
    res = by_id(domain.run_domain(make_ctx(tmp_path)))
    assert res["pre.domain_expiry"].status == "error"
    assert res["pre.domain_expiry"].msg == "Registr doménu example-klient.cz nezná."
    # DNS kontroly běží dál podle NS z veřejného resolveru
    assert res["pre.dns_snapshot"].status == "pass"


def test_disabled_checks_do_not_run(env, tmp_path):
    ctx = make_ctx(tmp_path)
    for cid in list(ctx.plan.checks):
        if cid != "pre.ttl":
            ctx.plan.checks[cid]["skip"] = True
    res = domain.run_domain(ctx)
    assert [x.id for x in res] == ["pre.ttl"]
    assert not (tmp_path / "dns-snapshot-2026-12-17.json").exists()


# ---------------------------------------------------------------------------
# Převod odpovědí dnspython v domain._query (bez sítě)


def test_query_converts_dnspython_answer(monkeypatch):
    txt = dns.rrset.from_text(f"{ZONE}.", 300, "IN", "TXT", '"v=spf1 " "include:_spf.google.com ~all"')

    class Ans:
        rrset = txt
        response = types.SimpleNamespace(answer=[txt])

    monkeypatch.setattr(dns.resolver.Resolver, "resolve", lambda self, *a, **k: Ans())
    out = domain._query(ZONE, "TXT", "192.0.2.1")
    assert out["values"] == ["v=spf1 include:_spf.google.com ~all"] and out["ttl"] == 300


def test_query_cname_and_mx(monkeypatch):
    cname = dns.rrset.from_text(f"www.{ZONE}.", 120, "IN", "CNAME", f"{ZONE}.")
    a = dns.rrset.from_text(f"{ZONE}.", 120, "IN", "A", OLD_IP)

    class Ans:
        rrset = a
        response = types.SimpleNamespace(answer=[cname, a])

    monkeypatch.setattr(dns.resolver.Resolver, "resolve", lambda self, *aa, **k: Ans())
    out = domain._query(f"www.{ZONE}", "A", "192.0.2.1")
    assert out["cname"] == ZONE and out["values"] == [OLD_IP]

    mx = dns.rrset.from_text(f"{ZONE}.", 60, "IN", "MX", "10 MX.Example.NET.")

    class AnsMx:
        rrset = mx
        response = types.SimpleNamespace(answer=[mx])

    monkeypatch.setattr(dns.resolver.Resolver, "resolve", lambda self, *aa, **k: AnsMx())
    assert domain._query(ZONE, "MX")["values"] == ["10 mx.example.net"]


def test_query_nxdomain_and_timeout(monkeypatch):
    def nx(self, *a, **k):
        raise dns.resolver.NXDOMAIN()

    monkeypatch.setattr(dns.resolver.Resolver, "resolve", nx)
    out = domain._query("nic.example-klient.cz", "A")
    assert out["nx"] is True and out["values"] == []

    def slow(self, *a, **k):
        raise dns.exception.Timeout()

    monkeypatch.setattr(dns.resolver.Resolver, "resolve", slow)
    assert domain._query(ZONE, "A")["error"] == "timeout"


# ---------------------------------------------------------------------------
# Pomocné funkce


@pytest.mark.parametrize("host,expected", [
    ("www.example.cz", "example.cz"), ("example.cz", "example.cz"),
    ("shop.example.co.uk", "example.co.uk"), ("a.b.example.com", "example.com"),
])
def test_registered_domain(host, expected):
    assert domain.registered_domain(host) == expected


def test_providers():
    assert domain.ns_provider("ns-421.awsdns-52.com.") == "AWS Route 53"
    assert domain.ns_provider("ns1.domaincontrol.com") == "GoDaddy"
    assert domain.ns_provider("ns.forpsi.net") == "Forpsi"
    assert domain.ns_provider("ns1.neznamy-hosting.cz") == "neznamy-hosting.cz"
    assert domain.mail_provider("example-cz.mail.protection.outlook.com") == "Microsoft 365"


def test_san_covers():
    san = ["example.cz", "*.example.cz"]
    assert domain.san_covers(san, "www.example.cz")
    assert not domain.san_covers(san, "a.b.example.cz")
    assert not domain.san_covers(["example.cz"], "www.example.cz")


def test_local_date_prague():
    assert domain._local_date("2027-01-04T23:00:00+00:00") == date(2027, 1, 5)
    assert domain._local_date("2028-10-09T18:20:50Z") == date(2028, 10, 9)
