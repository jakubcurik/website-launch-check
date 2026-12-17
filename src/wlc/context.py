"""Sdílený kontext auditu. Každý modul dostane AuditContext a vrací list[Result]."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from .htmlutil import Page
from .http import Http, Resp
from .profiles import Plan


@dataclass
class AuditContext:
    url: str                      # zadaná URL (normalizovaná na https://…/)
    phase: str = "post"           # pre | launch | post
    stage: str = "production"     # production | staging
    site_type: str = "web"        # web | eshop
    platform: str = "generic"
    addons: list = field(default_factory=list)
    org: str = "obecne"
    multilang: bool = False
    plan: Plan = field(default_factory=Plan)
    http: Http = field(default_factory=Http)
    run_dir: Path = Path(".")
    state_dir: Path = Path(".")
    options: dict = field(default_factory=dict)   # volby CLI: render, psi, crawl_max, resolve, old_domain…
    home: Optional[Resp] = None   # odpověď home (po přesměrování)
    page: Optional[Page] = None   # parsovaná home
    variables: dict = field(default_factory=dict)  # proměnné pro probes ({host}, {origin}, z profilu)
    shared: dict = field(default_factory=dict)     # data mezi moduly (sitemap_urls, render, crawl…)

    @property
    def final_url(self) -> str:
        return (self.home.final_url if self.home and self.home.final_url else self.url)

    @property
    def host(self) -> str:
        return urlparse(self.final_url).hostname or ""

    @property
    def origin(self) -> str:
        u = urlparse(self.final_url)
        return f"{u.scheme}://{u.netloc}"

    def facts(self) -> dict:
        return {"type": self.site_type, "stage": self.stage, "phase": self.phase,
                "addons": self.addons, "platform": self.platform, "org": self.org,
                "multilang": self.multilang}

    def spec(self, check_id: str) -> dict[str, Any]:
        return self.plan.checks.get(check_id, {})

    def enabled(self, check_id: str) -> bool:
        """Kontrola běží, pokud ji profil nevypnul a patří do aktuální fáze."""
        s = self.spec(check_id)
        if not s or s.get("skip"):
            return False
        if self.options.get("launch_only") and not s.get("launch"):
            return False
        return self.phase in s.get("phases", ["post"])
