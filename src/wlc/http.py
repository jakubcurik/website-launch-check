"""HTTP pro statické kontroly a probes. Jen GET a HEAD, nikdy formuláře."""

from __future__ import annotations

import contextlib
import re
import socket
import time
from dataclasses import dataclass, field
from typing import Optional

import requests
import urllib3.util.connection as urllib3_conn

CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
AUDIT_UA = CHROME_UA + " WebsiteLaunchCheck/2.0"
TIMEOUT = 20
MAX_BODY = 5_000_000

_RESOLVE: dict[str, str] = {}
_orig_create_connection = urllib3_conn.create_connection


def _patched_create_connection(address, *args, **kwargs):
    host, port = address
    ip = _RESOLVE.get(host.lower())
    if ip:
        address = (ip, port)
    return _orig_create_connection(address, *args, **kwargs)


urllib3_conn.create_connection = _patched_create_connection


def set_resolve(mapping: dict[str, str]) -> None:
    """Přesměruje host na IP bez změny DNS (test cílového serveru před přepnutím).

    SNI a hlavička Host zůstanou podle původního hostu.
    """
    _RESOLVE.clear()
    _RESOLVE.update({k.lower(): v for k, v in mapping.items()})


def resolved_ip(host: str) -> str:
    """IP, na kterou je host přesměrovaný volbou --resolve. Prázdné = běžné DNS."""
    return _RESOLVE.get(host.lower(), "")


def _decode(raw: bytes, declared: Optional[str]) -> str:
    """Dekóduje tělo. Hlavička bez charsetu dává v requests ISO-8859-1, tu ignorujeme."""
    enc = declared if declared and declared.lower() not in ("iso-8859-1", "latin-1") else None
    m = re.search(rb"<meta[^>]+charset=[\"']?([A-Za-z0-9_-]+)", raw[:4096], re.I)
    candidates = [enc, m.group(1).decode("ascii", "ignore") if m else None, "utf-8", "cp1250"]
    for c in [x for x in candidates if x]:
        try:
            return raw.decode(c)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


@dataclass
class Resp:
    url: str
    final_url: str = ""
    status: Optional[int] = None
    headers: dict = field(default_factory=dict)  # klíče malými písmeny
    text: str = ""
    history: list = field(default_factory=list)  # [(url, status, location)]
    elapsed_ms: int = 0
    error: str = ""
    cookies: list = field(default_factory=list)  # názvy cookies z odpovědi

    @property
    def ok(self) -> bool:
        return self.status is not None and 200 <= self.status < 300

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "")

    @property
    def is_html(self) -> bool:
        return "html" in self.content_type


class Http:
    def __init__(self, ua: str = AUDIT_UA, auth: Optional[tuple] = None):
        self.ua = ua
        self.auth = auth
        self._cache: dict[tuple, Resp] = {}

    def _session(self) -> requests.Session:
        s = requests.Session()
        s.headers.update({
            "User-Agent": self.ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "cs-CZ,cs;q=0.9,en;q=0.8",
        })
        if self.auth:
            s.auth = self.auth
        return s

    def get(self, url: str, follow: bool = True, method: str = "GET",
            max_bytes: int = MAX_BODY, use_cache: bool = True, headers: Optional[dict] = None) -> Resp:
        key = (method, url, follow, max_bytes)
        if use_cache and key in self._cache:
            return self._cache[key]
        out = Resp(url=url)
        t0 = time.monotonic()
        try:
            with self._session() as s:
                resp = s.request(method, url, allow_redirects=follow, timeout=TIMEOUT,
                                 stream=True, headers=headers or {})
                out.status = resp.status_code
                out.final_url = resp.url
                out.headers = {k.lower(): v for k, v in resp.headers.items()}
                out.history = [(h.url, h.status_code, h.headers.get("Location", "")) for h in resp.history]
                out.cookies = [c.name for c in s.cookies]
                if method != "HEAD":
                    chunks, size = [], 0
                    for chunk in resp.iter_content(65536):
                        chunks.append(chunk)
                        size += len(chunk)
                        if size >= max_bytes:
                            break
                    raw = b"".join(chunks)
                    out.text = _decode(raw, resp.encoding)
                resp.close()
        except requests.exceptions.SSLError as e:
            out.error = f"SSL: {e}"
        except requests.exceptions.ConnectionError as e:
            out.error = f"spojení: {e}"
        except requests.exceptions.Timeout:
            out.error = f"timeout {TIMEOUT} s"
        except Exception as e:  # noqa: BLE001
            out.error = f"{type(e).__name__}: {e}"
        out.elapsed_ms = int((time.monotonic() - t0) * 1000)
        if use_cache:
            self._cache[key] = out
        return out


@contextlib.contextmanager
def resolve(mapping: dict[str, str]):
    old = dict(_RESOLVE)
    set_resolve(mapping)
    try:
        yield
    finally:
        set_resolve(old)


def host_ip(host: str) -> str:
    try:
        return socket.gethostbyname(host)
    except OSError:
        return ""
