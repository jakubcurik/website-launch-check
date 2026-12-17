"""Kontroly domény, DNS a certifikátu pro fáze pre, launch a post.

Zdroje dat:
- RDAP registru (.cz přes rdap.nic.cz, ostatní přes rdap.org s přesměrováním na registr),
- DNS přes dnspython: autoritativní nameservery a veřejné resolvery,
- TLS přes stdlib ssl.

Fáze pre uloží snímek DNS do ctx.state_dir. Fáze launch a post ho porovnají se stavem po přepnutí.
Osobní údaje z RDAP (jména, e-maily, telefony) modul nečte. Ukládá jen handle kontaktů.
"""

from __future__ import annotations

import json
import re
import socket
import ssl
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import dns.exception
import dns.name
import dns.rdatatype
import dns.resolver
import requests

from .context import AuditContext
from .results import Result, r

# ---------------------------------------------------------------------------
# Konstanty

IDS = (
    "pre.domain_registrar", "pre.domain_expiry", "pre.domain_status", "pre.dnssec",
    "pre.ns_provider", "pre.dns_snapshot", "pre.ttl", "pre.mail_records",
    "pre.verification_txt", "pre.caa", "launch.dns_authoritative", "launch.dns_propagation",
    "launch.mail_unchanged", "launch.verification_kept", "dev.tls_valid",
)
RDAP_IDS = {"pre.domain_registrar", "pre.domain_expiry", "pre.domain_status", "pre.dnssec"}
ZONE_IDS = {"pre.ns_provider", "pre.dns_snapshot", "pre.ttl", "pre.mail_records",
            "pre.verification_txt", "pre.caa", "launch.dns_authoritative",
            "launch.mail_unchanged", "launch.verification_kept"}

PUBLIC_RESOLVERS = {"1.1.1.1": "Cloudflare", "8.8.8.8": "Google", "9.9.9.9": "Quad9"}
DEFAULT_RESOLVER = "1.1.1.1"
DNS_TIMEOUT = 4.0
TLS_TIMEOUT = 10
RDAP_TIMEOUT = 20
RDAP_CZ = "https://rdap.nic.cz/domain/{}"
RDAP_ANY = "https://rdap.org/domain/{}"

EXPIRY_WARN_DAYS = 60
EXPIRY_FAIL_DAYS = 14
TLS_WARN_DAYS = 14
TLS_FAIL_DAYS = 3
TTL_MAX = 300

DKIM_SELECTORS = ("google", "default", "selector1", "selector2", "k1", "s1", "s2",
                  "mail", "dkim", "mxvault")
SRV_NAMES = ("_autodiscover._tcp", "_sip._tls", "_sipfederationtls._tcp")
SUBDOMAINS = ("mail", "webmail", "autodiscover", "ftp")

# Druhé úrovně, pod kterými se registrují domény (zjednodušený seznam veřejných přípon).
MULTI_SUFFIXES = {
    "co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk", "ltd.uk", "plc.uk", "com.au", "net.au",
    "org.au", "co.nz", "co.jp", "com.br", "com.pl", "net.pl", "org.pl", "co.at", "or.at",
    "com.cn", "com.tr", "co.il", "co.za", "com.mx", "com.ua", "com.hr",
}

# Poskytovatel nameserverů podle hostname (regex na konec názvu).
NS_PROVIDERS = (
    (r"\.ns\.cloudflare\.com$", "Cloudflare"),
    (r"(^|\.)wedos\.(net|eu|cz|com)$", "Wedos"),
    (r"(^|\.)forpsi\.(net|com|it|cz)$", "Forpsi"),
    (r"(^|\.)active24\.(cz|com|eu|sk)$", "Active24"),
    (r"(^|\.)websupport\.(cz|sk|eu|at|hu)$", "Websupport"),
    (r"(^|\.)subreg\.cz$", "Subreg"),
    (r"(^|\.)gransy\.com$", "Gransy"),
    (r"(^|\.)webglobe\.(cz|com|sk)$", "Webglobe"),
    (r"(^|\.)(dns-parking\.com|hostinger\.(com|cz))$", "Hostinger"),
    (r"(^|\.)domaincontrol\.com$", "GoDaddy"),
    (r"(^|\.)awsdns-\d+\.(com|net|org|co\.uk)$", "AWS Route 53"),
    (r"(^|\.)googledomains\.com$", "Google Cloud DNS"),
    (r"(^|\.)azure-dns\.(com|net|org|info)$", "Azure DNS"),
    (r"(^|\.)vercel-dns\.com$", "Vercel"),
    (r"(^|\.)nsone\.net$", "NS1"),
    (r"(^|\.)cesky-hosting\.(cz|eu)$", "Český hosting"),
    (r"(^|\.)hetzner\.(com|de)$", "Hetzner"),
    (r"(^|\.)ovh\.net$", "OVH"),
)

# Poskytovatel pošty podle MX.
MAIL_PROVIDERS = (
    (r"(google\.com|googlemail\.com)$", "Google Workspace"),
    (r"(outlook\.com|protection\.outlook\.com)$", "Microsoft 365"),
    (r"(^|\.)seznam\.cz$", "Seznam"),
    (r"(^|\.)wedos\.(net|cz|com|eu)$", "Wedos"),
    (r"(^|\.)forpsi\.(com|net|cz)$", "Forpsi"),
    (r"(^|\.)active24\.(cz|com)$", "Active24"),
    (r"(^|\.)websupport\.(cz|sk)$", "Websupport"),
    (r"(^|\.)zoho\.(com|eu)$", "Zoho"),
    (r"(^|\.)mailgun\.org$", "Mailgun"),
    (r"(^|\.)icewarp\.", "IceWarp"),
)

# Ověřovací TXT podle prefixu hodnoty.
VERIFICATION_TXT = (
    ("google-site-verification=", "Google Search Console"),
    ("seznam-site-verification=", "Seznam Webmaster"),
    ("facebook-domain-verification=", "Meta"),
    ("ms=", "Microsoft 365"),
    ("apple-domain-verification=", "Apple"),
    ("yandex-verification", "Yandex"),
    ("atlassian-domain-verification=", "Atlassian"),
    ("adobe-idp-site-verification=", "Adobe"),
    ("docusign=", "DocuSign"),
    ("stripe-verification=", "Stripe"),
    ("pinterest-site-verification=", "Pinterest"),
    ("zoho-verification=", "Zoho"),
    ("openai-domain-verification=", "OpenAI"),
    ("brevo-code:", "Brevo"),
    ("sendinblue-code:", "Brevo"),
    ("mailchimp=", "Mailchimp"),
    ("ahrefs-site-verification_", "Ahrefs"),
    ("globalsign-domain-verification=", "GlobalSign"),
)

# Certifikační autorita: text ve vydavateli certifikátu → identifikátor v CAA.
CA_IDS = (
    ("let's encrypt", "letsencrypt.org"),
    ("sectigo", "sectigo.com"),
    ("comodo", "sectigo.com"),
    ("zerossl", "sectigo.com"),
    ("digicert", "digicert.com"),
    ("geotrust", "digicert.com"),
    ("thawte", "digicert.com"),
    ("rapidssl", "digicert.com"),
    ("google trust services", "pki.goog"),
    ("globalsign", "globalsign.com"),
    ("amazon", "amazon.com"),
    ("ssl.com", "ssl.com"),
    ("buypass", "buypass.com"),
    ("certum", "certum.pl"),
)

# Stavy domény (normalizované: malá písmena bez mezer).
STATUS_BLOCK_NS = {"serverupdateprohibited", "serverblocked"}
STATUS_CLIENT_LOCK = {"clientupdateprohibited"}
STATUS_BROKEN = {"serverhold", "clienthold", "pendingdelete", "redemptionperiod",
                 "pendingrestore", "inactive", "outzone", "deletecandidate", "expired"}


# ---------------------------------------------------------------------------
# Pomocné funkce pro doménu


def registered_domain(host: str) -> str:
    """Registrovaná doména z hostu. Zjednodušeně: poslední 2 štítky, u známých přípon 3."""
    host = host.lower().strip(".")
    parts = host.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in MULTI_SUFFIXES:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _site_host(ctx: AuditContext) -> str:
    opt = ctx.options.get("domain_name")
    host = (opt if isinstance(opt, str) and opt else None) or urlparse(ctx.url).hostname or ctx.host
    return host.lower().strip(".")


def _label(host: str, zone: str) -> str:
    if host == zone:
        return "@"
    return host[: -(len(zone) + 1)] if host.endswith("." + zone) else host


def _fqdn(label: str, zone: str) -> str:
    return zone if label == "@" else f"{label}.{zone}"


def _match_name(value: str, table) -> str:
    v = value.lower().rstrip(".")
    for pat, name in table:
        if re.search(pat, v):
            return name
    return ""


def ns_provider(hostname: str) -> str:
    """Poskytovatel DNS podle názvu nameserveru. Neznámý → registrovaná doména nameserveru."""
    return _match_name(hostname, NS_PROVIDERS) or registered_domain(hostname.rstrip("."))


def mail_provider(mx_host: str) -> str:
    return _match_name(mx_host, MAIL_PROVIDERS) or registered_domain(mx_host.rstrip("."))


def _norm_status(s: str) -> str:
    return re.sub(r"[\s_-]+", "", s.lower())


def _local_date(iso: str) -> Optional[date]:
    """Datum z RDAP v pražském čase (.cz uvádí půlnoc jako 23:00 UTC)."""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    if dt.tzinfo is None:
        return dt.date()
    try:
        from zoneinfo import ZoneInfo
        return dt.astimezone(ZoneInfo("Europe/Prague")).date()
    except Exception:  # noqa: BLE001  (Windows bez tzdata)
        return (dt.astimezone(timezone.utc) + timedelta(hours=2)).date()


def _today() -> date:
    return date.today()


# ---------------------------------------------------------------------------
# RDAP


def fetch_rdap(ctx: AuditContext, domain: str) -> tuple[Optional[dict], str]:
    """Stáhne RDAP záznam. Vrátí (data, chyba)."""
    # Přímo přes requests: Http.get u JSON bez charset volá apparent_encoding na spotřebovaném těle.
    url = (RDAP_CZ if domain.endswith(".cz") else RDAP_ANY).format(domain)
    headers = {"Accept": "application/rdap+json, application/json",
               "User-Agent": getattr(ctx.http, "ua", "") or "WebsiteLaunchCheck"}
    try:
        resp = requests.get(url, headers=headers, timeout=RDAP_TIMEOUT, allow_redirects=True)
    except requests.RequestException as e:
        return None, f"Registr domén neodpověděl: {type(e).__name__}."
    if resp.status_code == 404:
        return None, f"Registr doménu {domain} nezná."
    if resp.status_code == 429:
        return None, "Registr domén omezil počet dotazů. Zkus to za pár minut."
    if resp.status_code != 200:
        return None, f"Registr domén vrátil HTTP {resp.status_code}."
    try:
        return resp.json(), ""
    except ValueError:
        return None, "Registr domén vrátil neplatný JSON."


def _vcard_fn(entity: dict) -> str:
    card = entity.get("vcardArray")
    if not (isinstance(card, list) and len(card) > 1):
        return ""
    for item in card[1]:
        if isinstance(item, list) and len(item) > 3 and item[0] == "fn":
            return str(item[3]).strip()
    return ""


def parse_rdap(data: dict) -> dict:
    """Vytáhne z RDAP jen technické údaje a handle kontaktů. Osobní údaje vynechá."""
    out: dict[str, Any] = {"registrar": "", "registrar_handle": "", "handles": {},
                           "expiration": "", "status": [], "nameservers": [],
                           "dnssec": None, "keyset": ""}
    handles: dict[str, list[str]] = {}
    for ent in data.get("entities") or []:
        roles = ent.get("roles") or []
        if "registrar" in roles:
            out["registrar_handle"] = ent.get("handle") or ""
            out["registrar"] = _vcard_fn(ent) or out["registrar_handle"]
            continue
        h = ent.get("handle")
        if not h or "redacted" in str(h).lower():
            continue
        for role in roles:
            if role in ("registrant", "administrative", "technical"):
                handles.setdefault(role, [])
                if h not in handles[role]:
                    handles[role].append(h)
    out["handles"] = handles
    for ev in data.get("events") or []:
        if ev.get("eventAction") == "expiration":
            out["expiration"] = ev.get("eventDate", "")
    out["status"] = list(data.get("status") or [])
    ns = [str(n.get("ldhName", "")).lower().rstrip(".") for n in data.get("nameservers") or []]
    out["nameservers"] = [n for n in ns if n]
    glue: dict[str, list[str]] = {}
    for n in data.get("nameservers") or []:
        v4 = (n.get("ipAddresses") or {}).get("v4") or []
        if v4:
            glue[str(n.get("ldhName", "")).lower().rstrip(".")] = list(v4)
    out["glue"] = glue
    sec = data.get("secureDNS")
    if isinstance(sec, dict) and "delegationSigned" in sec:
        out["dnssec"] = bool(sec.get("delegationSigned"))
    keyset = data.get("fred_keyset")
    if isinstance(keyset, dict):
        out["keyset"] = keyset.get("handle", "")
        out["dnssec"] = True
    return out


# ---------------------------------------------------------------------------
# DNS


def _rdata_text(rd, rdtype: str) -> str:
    if rdtype == "TXT":
        return b"".join(rd.strings).decode("utf-8", errors="replace")
    if rdtype == "MX":
        return f"{rd.preference} {str(rd.exchange).rstrip('.').lower()}"
    if rdtype == "CAA":
        return f'{rd.flags} {rd.tag.decode()} "{rd.value.decode()}"'
    if rdtype in ("CNAME", "NS"):
        return str(rd.target).rstrip(".").lower()
    return rd.to_text().rstrip(".")


def _query(name: str, rdtype: str, server: Optional[str] = None) -> dict:
    """Jeden DNS dotaz na server (IP). Vrátí {values, ttl, cname, nx, error}.

    values jsou seřazené textové hodnoty. cname je cíl CNAME přímo na dotazovaném jménu.
    """
    out: dict[str, Any] = {"values": [], "ttl": None, "cname": None, "nx": False, "error": None}
    res = dns.resolver.Resolver(configure=False)
    res.nameservers = [server or DEFAULT_RESOLVER]
    res.timeout = DNS_TIMEOUT
    res.lifetime = DNS_TIMEOUT * 2
    try:
        ans = res.resolve(name, rdtype, raise_on_no_answer=False, search=False)
        qname = dns.name.from_text(name)
        for rrset in ans.response.answer:
            if rrset.rdtype == dns.rdatatype.CNAME and rrset.name == qname and rdtype != "CNAME":
                out["cname"] = str(rrset[0].target).rstrip(".").lower()
        if ans.rrset is not None:
            out["values"] = sorted(_rdata_text(x, rdtype) for x in ans.rrset)
            out["ttl"] = ans.rrset.ttl
    except dns.resolver.NXDOMAIN:
        out["nx"] = True
    except dns.resolver.NoAnswer:
        pass
    except dns.exception.Timeout:
        out["error"] = "timeout"
    except dns.resolver.NoNameservers as e:
        out["error"] = f"server odmítl dotaz ({e.__class__.__name__})"
    except dns.exception.DNSException as e:
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def _record_plan(zone: str, site_label: str) -> list[tuple[str, str]]:
    plan = [("@", "A"), ("@", "AAAA"), ("@", "MX"), ("@", "TXT"), ("@", "CAA"), ("@", "NS"),
            ("www", "CNAME"), ("www", "A"), ("www", "AAAA"), ("_dmarc", "TXT")]
    if site_label not in ("@", "www"):
        plan += [(site_label, "CNAME"), (site_label, "A"), (site_label, "AAAA")]
    plan += [(f"{s}._domainkey", "TXT") for s in DKIM_SELECTORS]
    plan += [(s, "SRV") for s in SRV_NAMES]
    for sub in SUBDOMAINS:
        plan += [(sub, "CNAME"), (sub, "A")]
    return plan


def collect_records(zone: str, site_label: str, server: Optional[str]) -> dict[str, dict]:
    """Paralelně stáhne záznamy zóny. Klíč je „label TYP“. Prázdné odpovědi vynechá.

    Když DKIM selektor vede přes CNAME, uloží se i „sel._domainkey CNAME“.
    """
    plan = _record_plan(zone, site_label)
    with ThreadPoolExecutor(max_workers=12) as pool:
        answers = list(pool.map(lambda lt: _query(_fqdn(lt[0], zone), lt[1], server), plan))
    out: dict[str, dict] = {}
    for (label, rdtype), ans in zip(plan, answers):
        if ans.get("values"):
            out[f"{label} {rdtype}"] = {"values": ans["values"], "ttl": ans["ttl"]}
        if ans.get("cname") and rdtype != "CNAME":
            key = f"{label} CNAME"
            out.setdefault(key, {"values": [ans["cname"]], "ttl": None})
        if ans.get("error"):
            out.setdefault("_errors", {"values": [], "ttl": None})["values"].append(
                f"{label} {rdtype}: {ans['error']}")
    return out


def _vals(records: dict, key: str) -> list[str]:
    return list((records.get(key) or {}).get("values") or [])


def mail_info(records: dict) -> dict:
    """MX, SPF, DMARC a DKIM ze záznamů zóny."""
    txt = _vals(records, "@ TXT")
    dkim = {}
    for sel in DKIM_SELECTORS:
        vals = [v for v in _vals(records, f"{sel}._domainkey TXT") if "p=" in v or "v=dkim1" in v.lower()]
        cname = _vals(records, f"{sel}._domainkey CNAME")
        if vals or cname:
            dkim[sel] = sorted(vals) or [f"CNAME {cname[0]}"]
    return {
        "mx": _vals(records, "@ MX"),
        "spf": sorted(v for v in txt if v.lower().startswith("v=spf1")),
        "dmarc": sorted(v for v in _vals(records, "_dmarc TXT") if v.lower().startswith("v=dmarc1")),
        "dkim": dkim,
    }


def verification_records(records: dict) -> list[dict]:
    out = []
    for v in _vals(records, "@ TXT"):
        low = v.lower()
        for prefix, service in VERIFICATION_TXT:
            if low.startswith(prefix):
                out.append({"service": service, "value": v})
                break
    return out


def _services(items: list[dict]) -> str:
    seen: list[str] = []
    for it in items:
        if it["service"] not in seen:
            seen.append(it["service"])
    return ", ".join(seen)


# ---------------------------------------------------------------------------
# Snímek DNS


def snapshot_path(ctx: AuditContext, day: Optional[date] = None) -> Path:
    return Path(ctx.state_dir) / f"dns-snapshot-{(day or _today()).isoformat()}.json"


def latest_snapshot(ctx: AuditContext) -> tuple[Optional[dict], Optional[Path]]:
    files = sorted(Path(ctx.state_dir).glob("dns-snapshot-*.json"))
    for f in reversed(files):
        try:
            return json.loads(f.read_text(encoding="utf-8")), f
        except (OSError, ValueError):
            continue
    return None, None


def _snap_date(path: Optional[Path]) -> str:
    if not path:
        return ""
    m = re.search(r"(\d{4}-\d{2}-\d{2})", path.name)
    return m.group(1) if m else path.name


# ---------------------------------------------------------------------------
# TLS


def _ca_id(issuer: str) -> str:
    low = issuer.lower()
    for needle, ca in CA_IDS:
        if needle in low:
            return ca
    return ""


def _tls_info(host: str, connect_ip: Optional[str] = None, port: int = 443) -> dict:
    """Přečte certifikát přes TLS se SNI. Ověří řetěz i název hostu."""
    sslctx = ssl.create_default_context()
    try:
        with socket.create_connection((connect_ip or host, port), timeout=TLS_TIMEOUT) as sock:
            with sslctx.wrap_socket(sock, server_hostname=host) as s:
                cert = s.getpeercert() or {}
    except ssl.SSLCertVerificationError as e:
        return {"ok": False, "verify": True, "error": e.verify_message or str(e),
                "code": e.verify_code}
    except (OSError, ssl.SSLError) as e:
        return {"ok": False, "verify": False, "error": f"{type(e).__name__}: {e}"}
    issuer = {k: v for part in cert.get("issuer", ()) for k, v in part}
    san = [v.lower() for k, v in cert.get("subjectAltName", ()) if k == "DNS"]
    not_after = datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), tz=timezone.utc)
    issuer_name = issuer.get("organizationName") or issuer.get("commonName") or ""
    return {"ok": True, "issuer": issuer_name, "issuer_cn": issuer.get("commonName", ""),
            "not_after": not_after.date().isoformat(), "not_after_ts": not_after.timestamp(),
            "san": san, "ca_id": _ca_id(f"{issuer_name} {issuer.get('commonName', '')}")}


def san_covers(san: list[str], host: str) -> bool:
    host = host.lower()
    for name in san:
        if name == host:
            return True
        if name.startswith("*.") and host.count(".") == name.count(".") and host.endswith(name[1:]):
            return True
    return False


def _tls_reason(err: str, host: str) -> str:
    low = err.lower()
    if "expired" in low:
        return "Certifikát vypršel."
    if "hostname mismatch" in low or "not valid for" in low:
        return f"Certifikát neplatí pro {host}."
    if "self-signed" in low or "self signed" in low:
        return "Certifikát je podepsaný sám sebou."
    if "unable to get local issuer" in low:
        return "Server neposílá mezilehlý certifikát, nebo autorita není důvěryhodná."
    return f"Certifikát neprošel ověřením: {err}."


# ---------------------------------------------------------------------------
# Hlavní funkce


class _State:
    """Data sdílená mezi kontrolami jednoho běhu. Načítá se líně."""

    def __init__(self, ctx: AuditContext):
        self.ctx = ctx
        self.host = _site_host(ctx)
        self.zone = registered_domain(self.host)
        self.site_label = _label(self.host, self.zone)
        self.changing = ["@", "www"] if self.site_label in ("@", "www") else [self.site_label]
        self._rdap: Optional[dict] = None
        self.rdap_error = ""
        self._rdap_done = False
        self._auth: Optional[list[tuple[str, str]]] = None
        self._records: Optional[dict] = None
        self.records_source = ""
        self._tls: dict[str, dict] = {}

    # RDAP
    @property
    def rdap(self) -> Optional[dict]:
        if not self._rdap_done:
            self._rdap_done = True
            data, err = fetch_rdap(self.ctx, self.zone)
            self.rdap_error = err
            self._rdap = parse_rdap(data) if data else None
        return self._rdap

    # Autoritativní nameservery podle delegace v registru
    @property
    def auth(self) -> list[tuple[str, str]]:
        if self._auth is None:
            info = self.rdap or {}
            names = list(info.get("nameservers") or [])
            if not names:
                names = _query(self.zone, "NS", DEFAULT_RESOLVER)["values"]
            glue = info.get("glue") or {}
            out = []
            for ns in names:
                ips = glue.get(ns) or _query(ns, "A", DEFAULT_RESOLVER)["values"]
                if ips:
                    out.append((ns, ips[0]))
            self._auth = out
        return self._auth

    @property
    def records(self) -> dict:
        """Záznamy zóny z prvního autoritativního serveru, který odpoví. Jinak z 1.1.1.1."""
        if self._records is None:
            for ns, ip in self.auth:
                probe = _query(self.zone, "SOA", ip)
                if probe["values"]:
                    self._records = collect_records(self.zone, self.site_label, ip)
                    self.records_source = ns
                    break
            if self._records is None:
                self._records = collect_records(self.zone, self.site_label, DEFAULT_RESOLVER)
                self.records_source = f"{DEFAULT_RESOLVER} (autoritativní server neodpověděl)"
        return self._records

    def tls(self, host: str) -> dict:
        if host not in self._tls:
            from . import http as _http
            ip = _http.resolved_ip(host)  # volba --resolve: test cílového serveru
            self._tls[host] = _tls_info(host, ip)
        return self._tls[host]

    def resolves(self, host: str) -> bool:
        a = _query(host, "A", DEFAULT_RESOLVER)
        return bool(a["values"] or a["cname"])


def run_domain(ctx: AuditContext) -> list[Result]:
    ids = [i for i in IDS if ctx.enabled(i)]
    if not ids:
        return []
    st = _State(ctx)
    out: list[Result] = []
    handlers = {
        "pre.domain_registrar": _registrar, "pre.domain_expiry": _expiry,
        "pre.domain_status": _status, "pre.dnssec": _dnssec, "pre.ns_provider": _ns_provider,
        "pre.dns_snapshot": _snapshot, "pre.ttl": _ttl, "pre.mail_records": _mail_records,
        "pre.verification_txt": _verification, "pre.caa": _caa,
        "launch.dns_authoritative": _dns_authoritative, "launch.dns_propagation": _dns_propagation,
        "launch.mail_unchanged": _mail_unchanged, "launch.verification_kept": _verification_kept,
        "dev.tls_valid": _tls_valid,
    }
    for cid in ids:
        if cid in RDAP_IDS and st.rdap is None:
            out.append(r(cid, "error", st.rdap_error or "Registr domén nevrátil data.",
                         source="rdap"))
            continue
        try:
            out.append(handlers[cid](st))
        except Exception as e:  # noqa: BLE001  (jedna kontrola nesmí shodit ostatní)
            out.append(r(cid, "error", f"Kontrola selhala: {type(e).__name__}: {e}"))
    ctx.shared["domain"] = {"zone": st.zone, "host": st.host, "rdap": st._rdap,
                            "auth": st._auth, "records": st._records,
                            "records_source": st.records_source}
    return out


# ---------------------------------------------------------------------------
# Kontroly RDAP


def _own_handles(ctx: AuditContext) -> set[str]:
    raw = ctx.options.get("own_handles") or ctx.plan.variables.get("own_contact_handles") or []
    if isinstance(raw, str):
        raw = [x for x in re.split(r"[,\s]+", raw) if x]
    return {str(x).upper() for x in raw}


def _registrar(st: _State) -> Result:
    info = st.rdap or {}
    handles = info.get("handles") or {}
    name = info.get("registrar") or "neuvedený"
    msg = f"Registrátor domény {st.zone} je {name.rstrip('.')}."
    own = _own_handles(st.ctx)
    if own:
        mine = [h for hs in handles.values() for h in hs if h.upper() in own]
        if mine:
            msg += f" Kontakt {mine[0]} je náš, doménu spravujeme."
        else:
            msg += " Žádný kontakt domény není náš. Zjisti, kdo má přístup k doméně."
    data = {"registrar": info.get("registrar"), "registrar_handle": info.get("registrar_handle"),
            "handles": handles}
    return r("pre.domain_registrar", "pass", msg, evidence=info.get("registrar_handle", ""),
             data=data, source="rdap")


def _expiry(st: _State) -> Result:
    info = st.rdap or {}
    exp = _local_date(info.get("expiration", ""))
    if exp is None:
        return r("pre.domain_expiry", "manual",
                 "Registr neuvádí datum expirace. Kdy doména vyprší?", source="rdap")
    days = (exp - _today()).days
    ev = f"expirace {exp.isoformat()}"
    data = {"expiration": exp.isoformat(), "days": days}
    if days < 0:
        return r("pre.domain_expiry", "fail",
                 f"Doména vypršela {exp.isoformat()}. Prodluž ji u registrátora ihned.",
                 evidence=ev, data=data)
    msg = f"Doména vyprší {exp.isoformat()}. Zbývá {days} dní."
    if days <= EXPIRY_FAIL_DAYS:
        return r("pre.domain_expiry", "fail", msg + " Prodluž ji před spuštěním.",
                 evidence=ev, data=data)
    if days <= EXPIRY_WARN_DAYS:
        return r("pre.domain_expiry", "warn",
                 msg + " Ověř u registrátora automatické prodloužení.", evidence=ev, data=data)
    return r("pre.domain_expiry", "pass", msg, evidence=ev, data=data)


def _status(st: _State) -> Result:
    raw = (st.rdap or {}).get("status") or []
    norm = {_norm_status(s): s for s in raw}
    ev = ", ".join(raw)
    broken = [norm[k] for k in norm if k in STATUS_BROKEN]
    blocked = [norm[k] for k in norm if k in STATUS_BLOCK_NS]
    locked = [norm[k] for k in norm if k in STATUS_CLIENT_LOCK]
    if broken:
        return r("pre.domain_status", "fail",
                 f"Doména má stav {', '.join(broken)} a nemusí fungovat. Vyřeš to s registrátorem.",
                 evidence=ev)
    if blocked:
        return r("pre.domain_status", "fail",
                 f"Registr blokuje změny domény ({', '.join(blocked)}). Nameservery teď nejde změnit.",
                 evidence=ev)
    if locked:
        return r("pre.domain_status", "warn",
                 f"Registrátor zamkl změny domény ({', '.join(locked)}). "
                 "Před změnou nameserverů ho požádej o odemčení.", evidence=ev)
    if not raw:
        return r("pre.domain_status", "pass", "Doména nemá žádné omezení.")
    return r("pre.domain_status", "pass", f"Stav {ev} nebrání změně nameserverů.", evidence=ev)


def _dnssec(st: _State) -> Result:
    info = st.rdap or {}
    signed = info.get("dnssec")
    ds = _query(st.zone, "DS", DEFAULT_RESOLVER)["values"]
    data = {"rdap": signed, "keyset": info.get("keyset"), "ds": ds}
    if signed or ds:
        ev = f"keyset {info['keyset']}" if info.get("keyset") else (f"DS {ds[0]}" if ds else "delegationSigned")
        return r("pre.dnssec", "warn",
                 "DNSSEC je zapnutý. Před změnou nameserverů přenes klíče, nebo odeber DS u registrátora. "
                 "Jinak doména přestane fungovat.", evidence=ev, data=data)
    return r("pre.dnssec", "pass", "DNSSEC je vypnutý. Změnu nameserverů neovlivní.", data=data)


# ---------------------------------------------------------------------------
# Kontroly DNS fáze pre


def _ns_provider(st: _State) -> Result:
    delegated = sorted((st.rdap or {}).get("nameservers") or [])
    zone_ns = sorted(_vals(st.records, "@ NS"))
    ns = delegated or zone_ns
    if not ns:
        return r("pre.ns_provider", "error", f"Nenašel jsem nameservery domény {st.zone}.")
    providers: list[str] = []
    for n in ns:
        p = ns_provider(n)
        if p not in providers:
            providers.append(p)
    data = {"providers": providers, "delegated": delegated, "zone_ns": zone_ns}
    where = providers[0] if len(providers) == 1 else " a ".join(providers)
    if delegated and zone_ns and set(delegated) != set(zone_ns):
        return r("pre.ns_provider", "warn",
                 f"Registr deleguje na {', '.join(delegated)}. Zóna uvádí {', '.join(zone_ns)}. "
                 "Sjednoť nameservery před spuštěním.", evidence=", ".join(ns), data=data)
    return r("pre.ns_provider", "manual",
             f"Nameservery jsou u {where}. Kdo má přístup do správy DNS?",
             evidence=", ".join(ns), data=data)


def _snapshot(st: _State) -> Result:
    recs = st.records
    count = sum(len(v.get("values") or []) for k, v in recs.items() if not k.startswith("_errors"))
    snap = {"zone": st.zone, "host": st.host, "taken": datetime.now(timezone.utc).isoformat(),
            "source": st.records_source, "nameservers": [n for n, _ in st.auth],
            "records": recs}
    path = snapshot_path(st.ctx)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as e:
        return r("pre.dns_snapshot", "error", f"Snímek DNS se neuložil: {e}", data=snap)
    msg = f"Snímek DNS má {count} záznamů ze serveru {st.records_source}. Uložil jsem ho do {path.name}."
    if recs.get("_errors"):
        msg += f" Na {len(recs['_errors']['values'])} dotazů server neodpověděl."
    return r("pre.dns_snapshot", "pass", msg, evidence=str(path), data=snap)


def _ttl(st: _State) -> Result:
    items = []
    for label in st.changing:
        key_c = f"{label} CNAME"
        rec = st.records.get(key_c)
        if rec and rec.get("ttl") is not None:
            items.append((f"{label} CNAME", rec["ttl"]))
            continue
        for t in ("A", "AAAA"):
            rec = st.records.get(f"{label} {t}")
            if rec and rec.get("ttl") is not None:
                items.append((f"{label} {t}", rec["ttl"]))
    if not items:
        return r("pre.ttl", "warn", "Web nemá záznam A ani CNAME. TTL nejde zjistit.")
    listing = ", ".join(f"{k} {v} s" for k, v in items)
    high = [(k, v) for k, v in items if v > TTL_MAX]
    data = {"ttl": dict(items)}
    if high:
        hl = ", ".join(f"{k} {v} s" for k, v in high)
        return r("pre.ttl", "warn",
                 f"TTL je vysoké: {hl}. Sniž ho na {TTL_MAX} s 24 až 48 hodin před přepnutím.",
                 evidence=listing, data=data)
    return r("pre.ttl", "pass", f"TTL měněných záznamů je nejvýš {TTL_MAX} s: {listing}.",
             evidence=listing, data=data)


def _join_cz(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " a " + items[-1]


def _mail_records(st: _State) -> Result:
    m = mail_info(st.records)
    ev = "; ".join(filter(None, [
        "MX " + ", ".join(m["mx"]) if m["mx"] else "",
        m["spf"][0] if m["spf"] else "",
        m["dmarc"][0] if m["dmarc"] else "",
        "DKIM " + ", ".join(m["dkim"]) if m["dkim"] else "",
    ]))
    if not m["mx"]:
        present = [n for n, ok in (("SPF", m["spf"]), ("DMARC", m["dmarc"])) if ok]
        msg = "Doména nemá MX, pošta na ní nepřijímá."
        if present:
            msg += f" {_join_cz(present)} přenes při změně nameserverů."
        return r("pre.mail_records", "pass", msg, evidence=ev, data=m)
    providers: list[str] = []
    for mx in m["mx"]:
        p = mail_provider(mx.split()[-1])
        if p not in providers:
            providers.append(p)
    msg = f"Pošta běží u {_join_cz(providers)}."
    missing = [n for n, ok in (("SPF", m["spf"]), ("DMARC", m["dmarc"])) if not ok]
    present = ["MX"] + [n for n, ok in (("SPF", m["spf"]), ("DMARC", m["dmarc"])) if ok]
    if m["dkim"]:
        present.append(f"DKIM ({', '.join(m['dkim'])})")
    msg += f" {_join_cz(present)} přenes při změně nameserverů."
    if not m["dkim"]:
        msg += " DKIM jsem u běžných selektorů nenašel."
    data = dict(m, providers=providers)
    if missing:
        msg += f" Chybí {_join_cz(missing)}."
        return r("pre.mail_records", "warn", msg, evidence=ev, data=data)
    return r("pre.mail_records", "pass", msg, evidence=ev, data=data)


def _verification(st: _State) -> Result:
    found = verification_records(st.records)
    if not found:
        return r("pre.verification_txt", "pass", "Doména nemá ověřovací TXT záznamy.")
    return r("pre.verification_txt", "pass",
             f"Ověřovací TXT: {_services(found)}. Při změně nameserverů je přenes.",
             evidence="; ".join(x["value"] for x in found), data={"verification": found})


def _caa(st: _State) -> Result:
    wanted = str(st.ctx.options.get("ca") or "letsencrypt.org").lower()
    caa = _vals(st.records, "@ CAA")
    if not caa:
        return r("pre.caa", "pass", "Doména nemá CAA. Certifikát může vydat kterákoli autorita.")
    issue: list[str] = []
    has_issue_tag = False
    for v in caa:
        m = re.match(r'\s*\d+\s+(issue|issuewild)\s+"([^"]*)"', v, re.I)
        if not m:
            continue
        if m.group(1).lower() == "issue":
            has_issue_tag = True
        ca = m.group(2).split(";")[0].strip().lower()
        if ca and ca not in issue:
            issue.append(ca)
    ev = "; ".join(caa)
    data = {"caa": caa, "allowed": issue, "wanted": wanted}
    if not has_issue_tag:
        return r("pre.caa", "pass", "CAA nemá pravidlo issue. Certifikát může vydat kterákoli autorita.",
                 evidence=ev, data=data)
    if wanted in issue:
        return r("pre.caa", "pass", f"CAA dovoluje autoritu {wanted}.", evidence=ev, data=data)
    cur = st.tls(st.host)
    cur_ca = cur.get("ca_id", "") if cur.get("ok") else ""
    data["current_ca"] = cur_ca
    if cur_ca and cur_ca in issue:
        return r("pre.caa", "pass",
                 f"CAA dovoluje {cur_ca}, od které je současný certifikát. "
                 f"Pokud nový server použije {wanted}, přidej ji do CAA.", evidence=ev, data=data)
    allowed = ", ".join(issue) if issue else "žádnou"
    return r("pre.caa", "fail",
             f'CAA nedovoluje {wanted}. Povolené autority: {allowed}. Přidej záznam CAA 0 issue "{wanted}".',
             evidence=ev, data=data)


# ---------------------------------------------------------------------------
# Kontroly fáze launch a post


def _targets(st: _State) -> tuple[set[str], str]:
    raw_ip = st.ctx.options.get("target_ip") or ""
    ips = {x.strip() for x in (raw_ip if isinstance(raw_ip, list) else str(raw_ip).split(",")) if x.strip()}
    cname = str(st.ctx.options.get("target_cname") or "").lower().strip().rstrip(".")
    if cname:
        ips |= set(_query(cname, "A", DEFAULT_RESOLVER)["values"])
    return ips, cname


def _answer_for(label: str, zone: str, server: str) -> dict:
    name = _fqdn(label, zone)
    a = _query(name, "A", server)
    cname = a.get("cname")
    if not cname and label != "@":
        c = _query(name, "CNAME", server)
        cname = c["values"][0] if c["values"] else None
    return {"a": a["values"], "cname": cname, "error": a.get("error")}


def _answer_ok(ans: dict, ips: set[str], cname: str) -> bool:
    if cname and ans.get("cname") == cname:
        return True
    return bool(ips) and bool(ans["a"]) and set(ans["a"]) <= ips


def _fmt_answer(label: str, ans: dict) -> str:
    if ans.get("error"):
        return f"{label}: {ans['error']}"
    parts = []
    if ans.get("cname"):
        parts.append(f"CNAME {ans['cname']}")
    if ans.get("a"):
        parts.append("A " + ", ".join(ans["a"]))
    return f"{label}: " + (" ".join(parts) if parts else "nic")


def _collect_answers(st: _State, servers: list[tuple[str, str]]) -> dict[str, dict[str, dict]]:
    jobs = [(name, ip, label) for name, ip in servers for label in st.changing]
    with ThreadPoolExecutor(max_workers=12) as pool:
        res = list(pool.map(lambda j: _answer_for(j[2], st.zone, j[1]), jobs))
    out: dict[str, dict[str, dict]] = {}
    for (name, _ip, label), ans in zip(jobs, res):
        out.setdefault(name, {})[label] = ans
    return out


def _evidence(answers: dict[str, dict[str, dict]]) -> str:
    return " | ".join(f"{srv}: " + ", ".join(_fmt_answer(lbl, a) for lbl, a in labels.items())
                      for srv, labels in answers.items())


def _no_target_msg(st: _State, answers: dict) -> str:
    msg = "Chybí cílová IP nebo CNAME. Zadej je volbou --target-ip nebo --target-cname."
    snap, path = latest_snapshot(st.ctx)
    if snap:
        old = snap.get("records") or {}
        changed = []
        for label in st.changing:
            old_a = set(_vals(old, f"{label} A"))
            old_c = (_vals(old, f"{label} CNAME") or [None])[0]
            for labels in answers.values():
                ans = labels.get(label) or {}
                if set(ans.get("a") or []) != old_a or (ans.get("cname") or None) != old_c:
                    changed.append(label)
                    break
        if changed:
            msg += f" Záznamy {', '.join(changed)} se od snímku z {_snap_date(path)} změnily."
        else:
            msg += f" Záznamy jsou stejné jako ve snímku z {_snap_date(path)}."
    return msg


def _dns_authoritative(st: _State) -> Result:
    if not st.auth:
        return r("launch.dns_authoritative", "error", f"Nenašel jsem nameservery domény {st.zone}.")
    answers = _collect_answers(st, st.auth)
    ev = _evidence(answers)
    ips, cname = _targets(st)
    data = {"answers": answers, "target_ips": sorted(ips), "target_cname": cname}
    if not ips and not cname:
        return r("launch.dns_authoritative", "manual", _no_target_msg(st, answers), evidence=ev, data=data)
    bad = [f"{srv} {lbl}" for srv, labels in answers.items() for lbl, a in labels.items()
           if not _answer_ok(a, ips, cname)]
    target = cname or ", ".join(sorted(ips))
    if bad:
        shown = ", ".join(bad[:4]) + (f" a další {len(bad) - 4}" if len(bad) > 4 else "")
        msg = f"Autoritativní servery zatím nevrací {target} pro: {shown}."
        if any(ns_provider(n) == "Cloudflare" for n, _ in st.auth) and not cname:
            msg += " Proxy Cloudflare vrací své IP, ne IP serveru."
        return r("launch.dns_authoritative", "fail", msg, evidence=ev, data=data)
    return r("launch.dns_authoritative", "pass",
             f"Všech {len(st.auth)} autoritativních serverů vrací {target}.", evidence=ev, data=data)


def _dns_propagation(st: _State) -> Result:
    servers = [(f"{ip} ({name})", ip) for ip, name in PUBLIC_RESOLVERS.items()]
    answers = _collect_answers(st, servers)
    ev = _evidence(answers)
    ips, cname = _targets(st)
    data = {"answers": answers, "target_ips": sorted(ips), "target_cname": cname}
    if not ips and not cname:
        return r("launch.dns_propagation", "manual", _no_target_msg(st, answers), evidence=ev, data=data)
    ok = [srv for srv, labels in answers.items() if all(_answer_ok(a, ips, cname) for a in labels.values())]
    total = len(servers)
    data["ok"] = ok
    target = cname or ", ".join(sorted(ips))
    if len(ok) == total:
        return r("launch.dns_propagation", "pass",
                 f"Všechny {total} veřejné resolvery vrací {target}.", evidence=ev, data=data)
    if ok:
        return r("launch.dns_propagation", "warn",
                 f"{len(ok)} ze {total} resolverů vrací {target}. Zbytek má staré záznamy v mezipaměti.",
                 evidence=ev, data=data)
    return r("launch.dns_propagation", "warn",
             f"Žádný ze {total} resolverů zatím nevrací {target}. Počkej na vypršení TTL.",
             evidence=ev, data=data)


def _mail_unchanged(st: _State) -> Result:
    snap, path = latest_snapshot(st.ctx)
    if not snap:
        return r("launch.mail_unchanged", "skip",
                 "Chybí snímek DNS z fáze pre. Bez něj nejde poštu porovnat.")
    old = mail_info(snap.get("records") or {})
    new = mail_info(st.records)
    diffs = []
    for key, label in (("mx", "MX"), ("spf", "SPF"), ("dmarc", "DMARC")):
        if old[key] != new[key]:
            diffs.append(label)
    for sel, vals in old["dkim"].items():
        if new["dkim"].get(sel) != vals:
            diffs.append(f"DKIM {sel}")
    day = _snap_date(path)
    data = {"snapshot": str(path), "old": old, "new": new}
    if diffs:
        ev = "; ".join(f"{d}: {old_v} → {new_v}" for d, old_v, new_v in _diff_rows(old, new, diffs))
        return r("launch.mail_unchanged", "fail",
                 f"Poštovní záznamy se od snímku z {day} změnily: {', '.join(diffs)}. Vrať je podle snímku.",
                 evidence=ev, data=data)
    if not old["mx"]:
        return r("launch.mail_unchanged", "pass",
                 f"Doména nemá MX ani ve snímku z {day}. Pošta se nezměnila.", data=data)
    return r("launch.mail_unchanged", "pass",
             f"MX, SPF, DMARC a DKIM jsou stejné jako ve snímku z {day}.", data=data)


def _diff_rows(old: dict, new: dict, diffs: list[str]):
    keys = {"MX": "mx", "SPF": "spf", "DMARC": "dmarc"}
    for d in diffs:
        if d in keys:
            yield d, ", ".join(old[keys[d]]) or "nic", ", ".join(new[keys[d]]) or "nic"
        else:
            sel = d.split(" ", 1)[1]
            yield d, ", ".join(old["dkim"].get(sel) or []) or "nic", ", ".join(new["dkim"].get(sel) or []) or "nic"


def _verification_kept(st: _State) -> Result:
    snap, path = latest_snapshot(st.ctx)
    if not snap:
        return r("launch.verification_kept", "skip",
                 "Chybí snímek DNS z fáze pre. Bez něj nejde ověřovací TXT porovnat.")
    day = _snap_date(path)
    old = verification_records(snap.get("records") or {})
    if not old:
        return r("launch.verification_kept", "pass", f"Snímek z {day} nemá ověřovací TXT.")
    now = {x["value"] for x in verification_records(st.records)}
    missing = [x for x in old if x["value"] not in now]
    data = {"snapshot": str(path), "missing": missing, "kept": [x for x in old if x["value"] in now]}
    if missing:
        return r("launch.verification_kept", "warn",
                 f"Chybí ověřovací TXT: {_services(missing)}. Přidej je zpět podle snímku z {day}.",
                 evidence="; ".join(x["value"] for x in missing), data=data)
    return r("launch.verification_kept", "pass",
             f"Všechny ověřovací TXT ze snímku z {day} existují: {_services(old)}.", data=data)


def _tls_valid(st: _State) -> Result:
    host = st.host
    info = st.tls(host)
    if not info.get("ok"):
        if info.get("verify"):
            return r("dev.tls_valid", "fail", _tls_reason(info.get("error", ""), host),
                     evidence=info.get("error", ""), data=info)
        return r("dev.tls_valid", "error", f"Spojení na {host}:443 selhalo: {info.get('error')}",
                 data=info)
    days = int((info["not_after_ts"] - datetime.now(timezone.utc).timestamp()) // 86400)
    data = dict(info, days=days)
    # Druhá varianta domény: apex ↔ www
    other = None
    if host == st.zone:
        other = f"www.{st.zone}"
    elif host == f"www.{st.zone}":
        other = st.zone
    msgs = [f"Certifikát od {info['issuer'] or 'neznámé autority'} platí do {info['not_after']}. Zbývá {days} dní."]
    status = "pass"
    if other and st.resolves(other):
        if san_covers(info["san"], other):
            msgs.append(f"Pokrývá {host} i {other}.")
        else:
            o = st.tls(other)
            data["other"] = {"host": other, **o}
            if o.get("ok"):
                msgs.append(f"{other} má vlastní platný certifikát.")
            else:
                status = "fail"
                msgs.append(f"Certifikát nepokrývá {other}.")
    elif other:
        msgs.append(f"{other} nemá DNS záznam.")
    if days <= TLS_FAIL_DAYS:
        status = "fail"
        msgs.append("Obnov certifikát ihned.")
    elif days <= TLS_WARN_DAYS and status == "pass":
        status = "warn"
        msgs.append("Ověř, že automatická obnova funguje.")
    return r("dev.tls_valid", status, " ".join(msgs),
             evidence=f"{info['issuer_cn']}, notAfter {info['not_after']}, SAN {', '.join(info['san'][:6])}",
             data=data)
