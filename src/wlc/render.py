"""Kontrola ve vykresleném prohlížeči (Playwright, Chromium headless).

docs/spec/00-architektura.md, část „Kontrola ve vykresleném prohlížeči“, a generic.md 1–4.
Pro každou stránku otevře nový kontext (desktop 1366×900 a iPhone 13), zachytí stav před
souhlasem, přijme souhlas, zachytí stav po souhlasu a vyhodnotí kontroly s metodou rendered.
Selhání renderu nikdy neshodí audit: kontroly dostanou stav error.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import parse_qs, urljoin, urlparse

from . import consent, contrast, profiles
from .htmlutil import extract, same_site
from .http import CHROME_UA
from .results import Result

RENDER_IDS = (
    "dev.js_errors", "dev.failed_requests", "dev.layout_visual", "dev.captcha", "dev.footer_signature",
    "analytics.cmp_present", "analytics.consent_default_denied", "analytics.consent_mode_v2",
    "analytics.ga4_hit_sent", "analytics.duplicate_tags", "seo.rendered_content_match",
    "eshop.datalayer_ecommerce", "eshop.cz_conversions",
)

TRACE_URL = "https://www.cloudflare.com/cdn-cgi/trace"
DESKTOP_VIEWPORT = {"width": 1366, "height": 900}
MOBILE_DEVICE = "iPhone 13"
NAV_TIMEOUT_MS = 30_000
IDLE_TIMEOUT_MS = 20_000
MOBILE_IDLE_MS = 10_000
TOTAL_BUDGET_S = 180
BANNER_WAIT_S = 6
MAX_SHOT_HEIGHT = 15_000
RESOURCE_TYPES = ("document", "stylesheet", "script", "image", "font", "media")
IGNORED_FAILURES = ("net::ERR_ABORTED", "net::ERR_BLOCKED_BY_CLIENT", "NS_BINDING_ABORTED")

# generic.md 1.3
TEXT_ACCEPT_RE = re.compile(
    r"^\s*(přijmout( vše| všechny( cookies)?)?( a zavřít)?|souhlasím( se vším)?|povolit (vše|všechny( cookies)?)"
    r"|rozumím a přijímám|prijať všetko|súhlasím|accept( all( cookies)?)?|allow all( cookies)?|i agree|agree"
    r"|alle akzeptieren|alle zulassen|tout accepter)\s*$", re.I)

# Záložní vzory měřicích požadavků (generic.md 2), když chybí data/trackers.yaml.
DEFAULT_TRACKERS = [
    {"id": "gtm", "name": "Google Tag Manager", "url_regex": r"/gtm\.js\?(.*&)?id=GTM-[A-Z0-9]+", "id_regex": r"id=(GTM-[A-Z0-9]+)"},
    {"id": "gtag", "name": "Google tag (gtag.js)", "url_regex": r"/gtag/js\?(.*&)?id=(G|AW|GT|DC)-[A-Z0-9]+", "id_regex": r"id=((?:G|AW|GT|DC)-[A-Z0-9]+)"},
    {"id": "ga4", "name": "GA4 hit", "url_regex": r"/g/collect\?(.*&)?tid=G-", "id_regex": r"tid=(G-[A-Z0-9]+)", "consent_param": "gcs"},
    {"id": "gads_remarketing", "name": "Google Ads remarketing", "url_regex": r"googleads\.g\.doubleclick\.net/pagead/viewthroughconversion/\d+/|google\.[a-z.]+/pagead/1p-user-list/\d+/|google\.com/rmkt/collect/\d+/", "id_regex": r"/(\d{6,})/", "consent_param": "gcd"},
    {"id": "gads_ccm", "name": "Google Ads consent ping", "url_regex": r"google\.com/ccm/collect|pagead2\.googlesyndication\.com/ccm/collect", "id_regex": r"tid=(AW-\d+)", "consent_param": "gcd"},
    {"id": "gads_conversion", "name": "Google Ads konverze", "url_regex": r"googleadservices\.com/pagead/conversion", "id_regex": r"/(\d{6,})/", "consent_param": "gcd"},
    {"id": "meta_pixel", "name": "Meta Pixel", "url_regex": r"connect\.facebook\.net/[a-zA-Z_]+/fbevents\.js|connect\.facebook\.net/signals/config/\d+|facebook\.com/tr/?\?", "id_regex": r"(?:config/|[?&]id=)(\d+)"},
    {"id": "sklik_rc", "name": "Sklik rc.js", "url_regex": r"c\.seznam\.cz/js/rc\.js"},
    {"id": "sklik_retargeting", "name": "Sklik retargeting", "url_regex": r"c\.seznam\.cz/retargeting\?", "id_regex": r"[?&]id=(\d+)", "consent_param": "consent"},
    {"id": "seznam_identity", "name": "Seznam identita", "url_regex": r"h\.seznam\.cz/(udid|sid)"},
    {"id": "seznam_sem", "name": "Seznam Event Measurement", "url_regex": r"l\.seznam\.cz/sul\.js\?id=", "id_regex": r"id=([\w-]+)"},
    {"id": "heureka_ocm", "name": "Heureka měření konverzí", "url_regex": r"heureka\.(cz|sk)/ocm/sdk\.js|harvester\.ocm\.heureka\.group"},
    {"id": "heureka_gtm", "name": "Heureka konverze (GTM šablona)", "url_regex": r"heu-one-conv-measure-prod\.cloudfunctions\.net/harvest"},
    {"id": "heureka_legacy", "name": "Heureka starý skript", "url_regex": r"im9\.cz/js/ext/1-roi-async\.js"},
    {"id": "zbozi", "name": "Zboží konverze", "url_regex": r"zbozi\.cz/action/"},
    {"id": "hotjar", "name": "Hotjar", "url_regex": r"static\.hotjar\.com/c/hotjar-\d+\.js|static\.hj\.contentsquare\.net/c/csq-\d+\.js", "id_regex": r"-(\d+)\.js"},
    {"id": "clarity", "name": "Microsoft Clarity", "url_regex": r"clarity\.ms/tag/[a-z0-9]+|[a-z]\.clarity\.ms/collect", "id_regex": r"tag/([a-z0-9]+)"},
    {"id": "tiktok", "name": "TikTok Pixel", "url_regex": r"analytics\.tiktok\.com/i18n/pixel/events\.js\?sdkid=|analytics\.tiktok\.com/api/v2/pixel", "id_regex": r"sdkid=([A-Z0-9]+)"},
    {"id": "linkedin", "name": "LinkedIn Insight", "url_regex": r"snap\.licdn\.com/li\.lms-analytics/insight\.min\.js|px\.ads\.linkedin\.com/collect", "id_regex": r"pid=(\d+)"},
]

# Záložní katalog lišt (generic.md 1.1 a 1.2), když chybí data/cmp.yaml.
DEFAULT_CMPS = [
    {"id": "cookiebot", "name": "Cookiebot", "detect": {"script": ["consent.cookiebot.com/uc.js", "consent.cookiebot.eu/uc.js", "consentcdn.cookiebot.com"], "global": ["Cookiebot"], "dom": ["#CybotCookiebotDialog"]},
     "accept": ["#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll", "#CybotCookiebotDialogBodyButtonAccept", "#CybotCookiebotDialogBodyLevelButtonAccept"], "cookie": "CookieConsent",
     "api": "window.Cookiebot.submitCustomConsent(true, true, true)"},
    {"id": "cookieyes", "name": "CookieYes", "detect": {"script": ["cdn-cookieyes.com/client_data/"], "global": ["getCkyConsent"], "dom": [".cky-consent-container"]},
     "accept": [".cky-consent-container [data-cky-tag=\"accept-button\"]", ".cky-btn-accept"], "cookie": "cookieyes-consent"},
    {"id": "complianz", "name": "Complianz", "detect": {"script": ["/wp-content/plugins/complianz-gdpr/"], "global": ["complianz", "cmplz_set_cookie"], "dom": ["#cmplz-cookiebanner-container"]},
     "accept": [".cmplz-cookiebanner .cmplz-accept", ".cmplz-btn.cmplz-accept"], "cookie": "cmplz_banner-status"},
    {"id": "onetrust", "name": "OneTrust", "detect": {"script": ["cdn.cookielaw.org/scripttemplates/otSDKStub.js"], "global": ["OneTrust", "OnetrustActiveGroups"], "dom": ["#onetrust-banner-sdk", "#onetrust-consent-sdk"]},
     "accept": ["#onetrust-accept-btn-handler"], "cookie": "OptanonConsent"},
    {"id": "didomi", "name": "Didomi", "detect": {"script": ["sdk.privacy-center.org/"], "global": ["Didomi"], "dom": ["#didomi-host"]},
     "accept": ["#didomi-notice-agree-button"], "cookie": "didomi_dcs", "api": "window.Didomi.setUserAgreeToAll()"},
    {"id": "usercentrics_v2", "name": "Usercentrics v2", "detect": {"script": ["app.usercentrics.eu/browser-ui/latest/loader.js"], "global": ["UC_UI"], "dom": ["#usercentrics-root"]},
     "accept": ["[data-testid=\"uc-accept-all-button\"]"], "api": "window.UC_UI.acceptAllConsents()"},
    {"id": "usercentrics_v3", "name": "Usercentrics v3", "detect": {"script": ["web.cmp.usercentrics.eu/ui/loader.js"], "global": ["__ucCmp"], "dom": ["aside#usercentrics-cmp-ui"]},
     "accept": ["#usercentrics-cmp-ui [data-action-type=\"accept\"]"],
     "api": "await window.__ucCmp.acceptAllConsents(); await window.__ucCmp.saveConsents('EXPLICIT')"},
    {"id": "iubenda", "name": "Iubenda", "detect": {"script": ["cdn.iubenda.com/cs/iubenda_cs.js", "cs.iubenda.com"], "global": ["_iub"], "dom": ["#iubenda-cs-banner"]},
     "accept": [".iubenda-cs-accept-btn"]},
    {"id": "cookiescript", "name": "Cookie Script", "detect": {"script": ["cdn.cookie-script.com/s/"], "global": ["CookieScript"], "dom": ["#cookiescript_injected"]},
     "accept": ["#cookiescript_accept"], "cookie": "CookieScriptConsent"},
    {"id": "termly", "name": "Termly", "detect": {"script": ["app.termly.io/resource-blocker/", "app.termly.io/embed"], "global": ["Termly"], "dom": ["#termly-code-snippet-support"]},
     "accept": ["[data-tid=\"banner-accept\"]"]},
    {"id": "klaro", "name": "Klaro", "detect": {"script": ["klaro.js", "api.kiprotect.com"], "global": ["klaro", "klaroConfig"], "dom": [".klaro"]},
     "accept": [".klaro .cookie-notice .cm-btn-success", ".klaro .cm-btn-accept-all"], "cookie": "klaro"},
    {"id": "borlabs", "name": "Borlabs Cookie", "detect": {"script": ["/wp-content/plugins/borlabs-cookie/"], "global": ["BorlabsCookie"], "dom": ["#BorlabsCookieBox", ".brlbs-cmpnt-dialog"]},
     "accept": [".brlbs-btn-accept-all", "a[data-cookie-accept-all]"], "cookie": "borlabs-cookie"},
    {"id": "real_cookie_banner", "name": "Real Cookie Banner", "detect": {"script": ["/wp-content/plugins/real-cookie-banner/"], "global": ["realCookieBanner"], "dom": ["div[consent-skip-blocker=\"1\"]"]},
     "accept": ["div[consent-skip-blocker=\"1\"] a[role=\"button\"][id]"]},
    {"id": "cookieconsent_v3", "name": "cookieconsent v3", "detect": {"script": ["vanilla-cookieconsent@3"], "global": [], "dom": ["#cc-main"]},
     "accept": ["#cc-main .cm__btn[data-role=\"all\"]"], "cookie": "cc_cookie",
     "api": "window.CookieConsent.acceptCategory('all')"},
    {"id": "cookieconsent_v2", "name": "cookieconsent v2", "detect": {"script": ["cookieconsent.js"], "global": [], "dom": ["#cc--main", "#cc_div"]},
     "accept": ["#c-p-bn", "#s-all-bn"], "cookie": "cc_cookie"},
    {"id": "google_fc", "name": "Google CMP (Funding Choices)", "detect": {"script": ["fundingchoicesmessages.google.com/"], "global": ["googlefc"], "dom": [".fc-consent-root"]},
     "accept": [".fc-cta-consent"], "cookie": "FCCDCF"},
    {"id": "shoptet", "name": "Shoptet (vestavěná)", "detect": {"script": [], "global": [], "dom": [".js-siteCookies", "[data-testid=\"cookiesPopup\"]"]},
     "accept": ["[data-testid=\"buttonCookiesAccept\"]", ".js-cookiesConsentSubmit[value=\"all\"]"], "cookie": "CookiesConsent"},
    {"id": "finsweet_v2", "name": "Finsweet Consent Pro", "detect": {"script": ["api.consentpro.com/"], "global": [], "dom": ["[fs-consent-element]"]},
     "accept": ["[fs-consent-element=\"allow\"]"], "cookie": "fs-consent"},
    {"id": "finsweet_v1", "name": "Finsweet Cookie Consent", "detect": {"script": ["@finsweet/cookie-consent"], "global": [], "dom": ["[fs-cc]"]},
     "accept": ["[fs-cc=\"allow\"]"]},
    {"id": "cookie_notice", "name": "Cookie Notice", "detect": {"script": ["/wp-content/plugins/cookie-notice/"], "global": [], "dom": ["#cookie-notice"]},
     "accept": ["#cn-accept-cookie"], "cookie": "cookie_notice_accepted"},
    {"id": "moove_gdpr", "name": "GDPR Cookie Compliance", "detect": {"script": ["/wp-content/plugins/gdpr-cookie-compliance/"], "global": [], "dom": ["#moove_gdpr_cookie_info_bar"]},
     "accept": [".moove-gdpr-infobar-allow-all"], "cookie": "moove_gdpr_popup"},
]

CZ_RULES = [  # eshop.cz_conversions: (regex, nástroj, stav před souhlasem, zpráva)
    (re.compile(r"im9\.cz/js/ext/1-roi-async\.js"), "Heureka", "warn", "Web načítá starý skript Heureky 1-roi-async.js. Nahraď ho skriptem ocm/sdk.js."),
    (re.compile(r"harvester\.ocm\.heureka\.group|heu-one-conv-measure-prod\.cloudfunctions\.net/harvest"), "Heureka", "fail", "Heureka poslala data před souhlasem."),
    (re.compile(r"zbozi\.cz/action/"), "Zboží", "fail", "Zboží poslalo konverzi před souhlasem."),
    (re.compile(r"h\.seznam\.cz/(udid|sid)"), "Seznam", "warn", "Před souhlasem odešel požadavek na identitu Seznamu."),
]
SKLIK_HIT_RE = re.compile(r"c\.seznam\.cz/(?!js/)")
CZ_HOST_RE = re.compile(r"seznam\.cz/|heureka\.(cz|sk)/|heureka\.group|heu-one-conv-measure|im9\.cz/|zbozi\.cz/", re.I)
CZ_SCRIPT_RE = re.compile(r"c\.seznam\.cz/js/rc\.js|l\.seznam\.cz/sul\.js|heureka\.(cz|sk)/ocm/sdk\.js")

PRODUCT_URL_RE = re.compile(r"/(produkt|produkty|product|products|p)/", re.I)
CONTACT_URL_RE = re.compile(r"kontakt|contact", re.I)
SKIP_URL_RE = re.compile(
    r"\.(pdf|jpe?g|png|gif|webp|svg|zip|docx?|xlsx?|mp4|xml)(\?|$)|/(wp-admin|wp-login|login|prihlaseni|registrace|"
    r"kosik|cart|checkout|pokladna|objednavka|account|muj-ucet|logout|odhlaseni|hledat|search)(/|\?|$)", re.I)
CAPTCHA_ERROR_RE = re.compile(
    r"invalid domain for site key|error for site owner|invalid site key|neplatná doména|chyba pro vlastníka", re.I)
TURNSTILE_ERROR_RE = re.compile(r"turnstile.*(110200|110100|110110|400020|invalid sitekey|domain)", re.I)

# ---------------------------------------------------------------------------
# JS pro snímek stavu stránky
# ---------------------------------------------------------------------------

SNAPSHOT_JS = r"""
(globals) => {
  const seen = new WeakSet();
  const ser = (v, d) => {
    if (v === null || v === undefined) return v === null ? null : undefined;
    const t = typeof v;
    if (t === 'function') return '[fn]';
    if (t !== 'object') return v;
    if (d > 6) return '[deep]';
    if (v instanceof Node) return '[node]';
    if (seen.has(v)) return '[cycle]';
    seen.add(v);
    if (Array.isArray(v) || Object.prototype.toString.call(v) === '[object Arguments]')
      return Array.from(v).slice(0, 100).map(x => ser(x, d + 1));
    const o = {};
    let n = 0;
    for (const k of Object.keys(v)) { if (n++ > 80) break; try { o[k] = ser(v[k], d + 1); } catch (e) { o[k] = '[err]'; } }
    return o;
  };
  const raw = window.dataLayer;
  const dataLayer = Array.isArray(raw) ? raw.slice(0, 400).map(e =>
      Object.prototype.toString.call(e) === '[object Arguments]' ? {args: ser(Array.from(e), 0)} : {obj: ser(e, 0)}) : [];
  let ics = null;
  try {
    const i = window.google_tag_data && window.google_tag_data.ics;
    if (i) {
      ics = {entries: {}, flags: {}};
      for (const k of ['usedDefault','usedUpdate','active','usedDeclare','usedImplicit','accessedDefault','accessedAny','wasSetLate','waitPeriodTimedOut'])
        if (typeof i[k] !== 'undefined') ics.flags[k] = i[k];
      for (const [t, e] of Object.entries(i.entries || {})) {
        if (!e || typeof e !== 'object') continue;
        const x = {};
        for (const k of ['default', 'update', 'implicit', 'quiet']) if (typeof e[k] !== 'undefined') x[k] = e[k];
        ics.entries[t] = x;
      }
    }
  } catch (e) { ics = {error: String(e)}; }
  const g = {};
  for (const k of globals) { try { if (typeof window[k] !== 'undefined') g[k] = typeof window[k]; } catch (e) {} }
  const txt = el => (el.innerText || el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 200);
  const forms = Array.from(document.querySelectorAll('form')).filter(f =>
      f.getAttribute('role') !== 'search' && !/search|hledat|vyhled/i.test((f.id || '') + ' ' + (f.className || '') + ' ' + (f.action || ''))
      && f.querySelector('input:not([type=hidden]):not([type=search]), textarea'));
  const keys = new Set(), tkeys = new Set();
  document.querySelectorAll('.g-recaptcha[data-sitekey], [data-sitekey]').forEach(e => {
    const k = e.getAttribute('data-sitekey') || '';
    if (e.matches('.cf-turnstile, .cf-turnstile *') || e.closest('.cf-turnstile')) tkeys.add(k); else keys.add(k);
  });
  const scripts = Array.from(document.scripts).map(s => s.src).filter(Boolean);
  const iframes = Array.from(document.querySelectorAll('iframe')).map(f => f.src).filter(Boolean);
  let recaptchaScript = false, turnstileScript = false;
  for (const s of scripts.concat(iframes)) {
    if (/recaptcha\/(api|enterprise)\.js|recaptcha\/api2|recaptcha\/enterprise\/anchor/.test(s)) {
      recaptchaScript = true;
      try { const u = new URL(s); const r = u.searchParams.get('render') || u.searchParams.get('k');
            if (r && r !== 'explicit' && r !== 'onload') keys.add(r); } catch (e) {}
    }
    if (/challenges\.cloudflare\.com\/turnstile|challenges\.cloudflare\.com\/cdn-cgi\/challenge-platform/.test(s)) turnstileScript = true;
  }
  let product = false;
  for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
    if (/"@type"\s*:\s*(\[[^\]]*)?"Product"/.test(s.textContent || '')) { product = true; break; }
  }
  if (!product && document.querySelector('[itemtype*="schema.org/Product"]')) product = true;
  return {
    title: document.title || '', h1: Array.from(document.querySelectorAll('h1')).map(txt).slice(0, 10),
    dataLayer, ics, globals: g, scripts: scripts.slice(0, 300),
    forms: forms.length, recaptcha: {script: recaptchaScript, sitekeys: Array.from(keys)},
    turnstile: {script: turnstileScript || !!document.querySelector('.cf-turnstile'), sitekeys: Array.from(tkeys)},
    product, height: Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0),
    google_tag: !!window.google_tag_manager || !!window.google_tag_data || typeof window.gtag === 'function',
  };
}
"""

DARK_JS = r"""
() => {
  const rx = /prefers-color-scheme\s*:\s*dark/i;
  let n = 0;
  const walk = rules => {
    for (const r of rules) {
      if (++n > 20000) return false;
      if (r.media && rx.test(r.media.mediaText || '')) return true;
      if (r.conditionText && rx.test(r.conditionText)) return true;
      if (r.cssRules && walk(r.cssRules)) return true;
    }
    return false;
  };
  for (const s of Array.from(document.styleSheets)) {
    try { if (s.media && rx.test(s.media.mediaText || '')) return true; if (walk(s.cssRules)) return true; } catch (e) {}
  }
  for (const l of document.querySelectorAll('link[media], source[media]')) if (rx.test(l.media)) return true;
  const m = document.querySelector('meta[name="color-scheme"]');
  if (m && /dark/i.test(m.content || '')) return true;
  return !!document.querySelector('[data-theme-mode]');
}
"""

FIND_SIGNATURE_JS = r"""
({pattern, selector}) => {
  document.querySelectorAll('[data-wlc-sig],[data-wlc-logo]').forEach(e => { e.removeAttribute('data-wlc-sig'); e.removeAttribute('data-wlc-logo'); });
  let rx = null;
  try { rx = pattern ? new RegExp(pattern, 'i') : null; } catch (e) { return {error: 'regex: ' + e.message}; }
  const hrefOk = el => {
    if (!rx) return true;
    const a = el.closest('a[href]') || el.querySelector('a[href]');
    return !!a && (rx.test(a.href) || rx.test(a.getAttribute('href') || ''));
  };
  let cands = [];
  if (selector) { try { cands = Array.from(document.querySelectorAll(selector)); } catch (e) { return {error: 'selector: ' + e.message}; }
                  const f = cands.filter(hrefOk); if (f.length) cands = f; }
  else if (rx) cands = Array.from(document.querySelectorAll('a[href]')).filter(hrefOk);
  if (!cands.length) return {found: false};
  const H = Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0);
  const inFooter = el => !!el.closest('footer, [role=contentinfo]') || (() => {
    for (let n = el; n && n !== document.body; n = n.parentElement)
      if (/(^|[\s_-])(footer|paticka|zapati)([\s_-]|$)/i.test((n.id || '') + ' ' + (typeof n.className === 'string' ? n.className : ''))) return true;
    return false; })();
  const bottom = el => { const r = el.getBoundingClientRect(); return (r.top + window.scrollY) >= 0.7 * H; };
  const pick = cands.filter(inFooter).pop() || cands.filter(bottom).pop() || cands[cands.length - 1];
  const link = pick.closest('a[href]') || pick;
  link.setAttribute('data-wlc-sig', '1');
  const visible = el => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && cs.visibility !== 'hidden' && cs.display !== 'none' && parseFloat(cs.opacity || '1') > 0.05; };
  const hasBg = el => { const b = getComputedStyle(el).backgroundImage; return b && b !== 'none' && /url\(/.test(b); };
  const logoIn = root => {
    const els = [root, ...root.querySelectorAll('img, svg, picture, *')];
    for (const e of els) { const t = e.tagName.toLowerCase();
      if ((t === 'img' || t === 'svg') && !e.closest('svg:not(:scope)')) return [e, t];
      if (t !== 'picture' && hasBg(e)) return [e, 'bg']; }
    return null; };
  let logo = logoIn(link), near = false;
  if (!logo) {
    const sibs = [link.previousElementSibling, link.nextElementSibling].filter(Boolean);
    for (const s of sibs) { logo = logoIn(s); if (logo) { near = true; break; } }
    if (!logo && link.parentElement && link.parentElement.children.length <= 6) {
      for (const s of link.parentElement.children) { if (s === link) continue; logo = logoIn(s); if (logo) { near = true; break; } }
    }
  }
  const out = {found: true, href: link.href || '', text: (link.innerText || '').trim().slice(0, 120),
               in_footer: inFooter(link), bottom: bottom(link), logo: null};
  if (logo) {
    logo[0].setAttribute('data-wlc-logo', '1');
    out.logo = {tag: logo[0].tagName.toLowerCase(), kind: logo[1], near, visible: visible(logo[0]),
                src: logo[0].currentSrc || logo[0].getAttribute('src') || ''};
  }
  return out;
}
"""

BACKGROUND_JS = r"""
() => {
  const logo = document.querySelector('[data-wlc-logo]');
  if (!logo) return {mode: 'none'};
  const desc = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') +
     (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : '');
  let el = logo.parentElement, partial = false;
  while (el) {
    const cs = getComputedStyle(el);
    if (cs.backgroundImage && cs.backgroundImage !== 'none') return {mode: 'image', element: desc(el)};
    const c = cs.backgroundColor;
    const m = c.match(/rgba?\(([^)]+)\)/);
    let a = 1;
    if (c === 'transparent') a = 0;
    else if (m) { const p = m[1].split(/[\s,\/]+/).filter(Boolean); if (p.length >= 4) a = parseFloat(p[3]); }
    if (a >= 0.99) return {mode: partial ? 'partial' : 'color', color: c, element: desc(el)};
    if (a > 0) partial = true;
    el = el.parentElement;
  }
  return {mode: 'none'};
}
"""

TRANSPARENT_JS = r"""
() => {
  const logo = document.querySelector('[data-wlc-logo]');
  window.__wlcSaved = [];
  for (let el = logo && logo.parentElement; el; el = el.parentElement) {
    window.__wlcSaved.push([el, el.getAttribute('style')]);
    el.style.setProperty('background', 'transparent', 'important');
  }
}
"""

RESTORE_JS = r"""
() => { for (const [el, s] of (window.__wlcSaved || [])) { if (s === null) el.removeAttribute('style'); else el.setAttribute('style', s); }
        window.__wlcSaved = []; }
"""

SCROLL_JS = r"""
async () => {
  const H = Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0);
  const steps = Math.min(8, Math.ceil(H / window.innerHeight));
  for (let i = 1; i <= steps; i++) { window.scrollTo(0, H * i / steps); await new Promise(r => setTimeout(r, 150)); }
  window.scrollTo(0, 0);
}
"""


# ---------------------------------------------------------------------------
# Pomocné funkce
# ---------------------------------------------------------------------------

class Budget:
    def __init__(self, seconds: float):
        self.t0 = time.monotonic()
        self.limit = seconds

    def left(self) -> float:
        return self.limit - (time.monotonic() - self.t0)

    def expired(self, reserve: float = 0) -> bool:
        return self.left() <= reserve

    def ms(self, cap_ms: int) -> int:
        return max(1000, min(cap_ms, int(self.left() * 1000)))


def _as_list(v) -> list:
    if v is None:
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def load_trackers() -> list[dict]:
    data = profiles.load_data("trackers.yaml")
    if isinstance(data, dict):
        data = data.get("trackers") or []
    items = [dict(x) for x in data if isinstance(x, dict) and x.get("url_regex")] if isinstance(data, list) else []
    if not items:
        items = [dict(x) for x in DEFAULT_TRACKERS]
    out = []
    for t in items:
        try:
            t["_rx"] = re.compile(t["url_regex"], re.I)
            t["_id_rx"] = re.compile(t["id_regex"], re.I) if t.get("id_regex") else None
        except re.error:
            continue
        out.append(t)
    return out


def load_cmps() -> list[dict]:
    """Katalog lišt z data/cmp.yaml ({cmps: [...], text_fallback: regex}), jinak vestavěný."""
    global TEXT_ACCEPT_RE
    data = profiles.load_data("cmp.yaml")
    if isinstance(data, dict):
        if data.get("text_fallback"):
            try:
                TEXT_ACCEPT_RE = re.compile(data["text_fallback"], re.I)
            except re.error:
                pass
        data = data.get("cmps") or data.get("cmp") or []
    items = [dict(x) for x in data if isinstance(x, dict) and x.get("id")] if isinstance(data, list) else []
    if not items:
        items = [dict(x) for x in DEFAULT_CMPS]
    else:  # lišty jen z vestavěného katalogu (WordPress a Webflow pluginy) přidá na konec
        known = {x["id"] for x in items}
        items += [dict(x) for x in DEFAULT_CMPS if x["id"].startswith(("finsweet", "cookie_notice", "moove"))
                  and x["id"] not in known]
    for x in items:
        det = x.get("detect") or {}
        x["detect"] = {k: [v for v in _as_list(det.get(k)) if v] for k in ("script", "global", "dom")}
        rx = []
        for s in x["detect"]["script"]:
            try:
                rx.append(re.compile(s, re.I))
            except re.error:
                rx.append(re.compile(re.escape(s), re.I))
        x["_script_rx"] = rx
        x["accept"] = _as_list(x.get("accept"))
    return items


def classify_request(url: str, trackers: list[dict]) -> Optional[dict]:
    for t in trackers:
        if t["_rx"].search(url):
            out = {"id": t.get("id"), "name": t.get("name", t.get("id"))}
            if t.get("_id_rx"):
                m = t["_id_rx"].search(url)
                if m:
                    out["tid"] = m.group(1) if m.groups() else m.group(0)
            params = _as_list(t.get("consent_param"))
            if params:
                q = parse_qs(urlparse(url).query)
                found = {p: q[p][0] for p in params if p in q}
                if found:
                    out["consent"] = found[params[0]] if len(params) == 1 and params[0] in found else found
            return out
    return None


def _slug(url: str) -> str:
    p = urlparse(url)
    s = re.sub(r"[^a-z0-9]+", "-", (p.path or "/").lower()).strip("-") or "home"
    return s[:40]


def _norm(s: str) -> str:
    return " ".join((s or "").split()).strip().lower()


def _geo(ctx) -> dict:
    if isinstance(ctx.shared.get("geo"), dict) and ctx.shared["geo"].get("loc"):
        return ctx.shared["geo"]
    opt = ctx.options.get("geo")
    if opt:
        geo = opt if isinstance(opt, dict) else {"loc": str(opt).upper()}
        geo.setdefault("source", "volba")
    else:
        geo = {"loc": None, "ip": None, "source": TRACE_URL}
        try:
            resp = ctx.http.get(TRACE_URL, use_cache=False, max_bytes=10_000)
            kv = dict(line.split("=", 1) for line in (resp.text or "").splitlines() if "=" in line)
            geo["loc"] = kv.get("loc")
            geo["ip"] = kv.get("ip")
            if resp.error:
                geo["error"] = resp.error
        except Exception as e:  # noqa: BLE001
            geo["error"] = f"{type(e).__name__}: {e}"
    if geo.get("loc"):
        geo["eea"] = geo["loc"].upper() in consent.EEA
    ctx.shared["geo"] = geo
    return geo


# ---------------------------------------------------------------------------
# Výběr stránek
# ---------------------------------------------------------------------------

def pick_pages(ctx) -> list[dict]:
    """Home + nejvýš 2 typové stránky. E-shop: produkt a kontakt. Web: kontakt a další stránka."""
    home = ctx.final_url
    pages = [{"url": home, "kind": "home"}]
    explicit = ctx.options.get("render_pages")
    if explicit:
        if isinstance(explicit, str):
            explicit = [x.strip() for x in explicit.split(",") if x.strip()]
        for u in explicit:
            absu = urljoin(home, u)
            if absu.rstrip("/") != home.rstrip("/"):
                kind = "product" if PRODUCT_URL_RE.search(absu) else ("contact" if CONTACT_URL_RE.search(absu) else "page")
                pages.append({"url": absu, "kind": kind})
        return pages
    cands: list[str] = []
    if ctx.page is not None:
        links = sorted(ctx.page.links, key=lambda l: {"main": 0, "nav": 1, "header": 2, "other": 3, "footer": 4}.get(l.get("area"), 5))
        cands += [l.get("abs") or "" for l in links]
    cands += list(ctx.shared.get("sitemap_urls") or [])[:200]
    seen = {home.rstrip("/")}
    clean = []
    for u in cands:
        if not u or not u.startswith("http") or not same_site(u, home):
            continue
        u = u.split("#")[0]
        if u.rstrip("/") in seen or SKIP_URL_RE.search(u) or "?" in u:
            continue
        seen.add(u.rstrip("/"))
        clean.append(u)
    chosen: list[dict] = []
    if ctx.site_type == "eshop":
        prod = next((u for u in clean if PRODUCT_URL_RE.search(u)), None)
        if not prod:
            for u in clean[:5]:
                try:
                    resp = ctx.http.get(u, max_bytes=1_500_000)
                    page = extract(resp.text, resp.final_url or u) if resp.is_html else None
                except Exception:  # noqa: BLE001
                    page = None
                if page and ("Product" in page.jsonld_types or "Product" in page.microdata_types):
                    prod = u
                    break
        if prod:
            chosen.append({"url": prod, "kind": "product"})
    contact = next((u for u in clean if CONTACT_URL_RE.search(u)), None)
    if contact:
        chosen.append({"url": contact, "kind": "contact"})
    for u in clean:
        if len(chosen) >= 2:
            break
        if all(u != c["url"] for c in chosen):
            chosen.append({"url": u, "kind": "page"})
    return pages + chosen[:2]


# ---------------------------------------------------------------------------
# Zachycení stránky
# ---------------------------------------------------------------------------

def _context(browser, pw, variant: str, scale: Optional[int] = None):
    opts: dict[str, Any] = {"locale": "cs-CZ", "timezone_id": "Europe/Prague", "ignore_https_errors": False}
    if variant.startswith("mobile"):
        dev = dict(pw.devices[MOBILE_DEVICE])
        dev.pop("default_browser_type", None)
        opts.update(dev)
    else:
        opts.update(viewport=dict(DESKTOP_VIEWPORT), user_agent=CHROME_UA)
        if scale:
            opts["device_scale_factor"] = scale
    if variant.endswith("dark"):
        opts["color_scheme"] = "dark"
    return browser.new_context(**opts)


def _goto(page, url: str, budget: Budget, rec: dict, idle_ms: int = IDLE_TIMEOUT_MS) -> bool:
    t = time.monotonic()
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=budget.ms(NAV_TIMEOUT_MS))
        rec["status"] = resp.status if resp else None
        rec["final_url"] = page.url
    except Exception as e:  # noqa: BLE001
        rec["error"] = f"Načtení selhalo: {str(e).splitlines()[0][:200]}"
        return False
    try:
        page.wait_for_load_state("networkidle", timeout=budget.ms(idle_ms))
        rec["networkidle"] = True
    except Exception:  # noqa: BLE001
        rec["networkidle"] = False
    rec["load_ms"] = int((time.monotonic() - t) * 1000)
    return True


def _snapshot(page, context, cmps: list[dict], dom_selectors: list[str]) -> dict:
    globals_ = sorted({g for c in cmps for g in c["detect"]["global"]} | {"dataLayer", "google_tag_data", "gtag", "fbq", "grecaptcha", "turnstile"})
    try:
        snap = page.evaluate(SNAPSHOT_JS, globals_)
    except Exception as e:  # noqa: BLE001
        try:
            page.wait_for_load_state("load", timeout=10_000)
            snap = page.evaluate(SNAPSHOT_JS, globals_)
        except Exception:  # noqa: BLE001
            return {"error": f"Snímek stavu selhal: {str(e)[:200]}", "dataLayer": [], "ics": None, "cookies": [],
                    "html": "", "dom": {}, "title": "", "h1": []}
    try:
        snap["cookies"] = [{"name": c["name"], "value": (c.get("value") or "")[:300], "domain": c.get("domain", "")}
                           for c in context.cookies()]
    except Exception:  # noqa: BLE001
        snap["cookies"] = []
    try:
        snap["html"] = page.content()
    except Exception:  # noqa: BLE001
        snap["html"] = ""
    dom = {}
    for sel in dom_selectors:
        try:
            dom[sel] = page.locator(sel).count()
        except Exception:  # noqa: BLE001
            dom[sel] = None
    snap["dom"] = dom
    return snap


def _detect_cmps(page, rec: dict, snap: dict, cmps: list[dict]) -> list[dict]:
    scripts = set(rec.get("_scripts", [])) | set(snap.get("scripts") or [])
    globals_ = snap.get("globals") or {}
    found = []
    for c in cmps:
        det = c["detect"]
        hit = None
        if any(rx.search(u) for rx in c.get("_script_rx", []) for u in scripts):
            hit = "skript"
        elif any(g in globals_ for g in det["global"]):
            hit = "globál"
        else:
            for sel in det["dom"]:
                try:
                    if page.locator(sel).count() > 0:
                        hit = "DOM"
                        break
                except Exception:  # noqa: BLE001
                    continue
        if hit:
            found.append({**c, "_by": hit})
    # Globál initCookieConsent / CookieConsent má i jiná řešení. Rozhoduje DOM.
    return found


def _frames(page) -> list:
    try:
        return [page.main_frame] + [f for f in page.frames if f != page.main_frame][:8]
    except Exception:  # noqa: BLE001
        return [page.main_frame]


def _visible(page, selector: str):
    for fr in _frames(page):
        try:
            loc = fr.locator(selector)
            n = loc.count()
        except Exception:  # noqa: BLE001
            continue
        for i in range(min(n, 5)):
            try:
                if loc.nth(i).is_visible():
                    return loc.nth(i)
            except Exception:  # noqa: BLE001
                continue
    return None


def _text_button(page):
    for fr in _frames(page):
        try:
            loc = fr.get_by_role("button", name=TEXT_ACCEPT_RE)
            n = loc.count()
        except Exception:  # noqa: BLE001
            continue
        for i in range(min(n, 5)):
            try:
                if loc.nth(i).is_visible():
                    return loc.nth(i)
            except Exception:  # noqa: BLE001
                continue
    return None


def _click(loc) -> Optional[str]:
    try:
        loc.click(timeout=4000)
        return None
    except Exception as e:  # noqa: BLE001
        try:
            loc.click(timeout=2000, force=True)
            return None
        except Exception:  # noqa: BLE001
            try:
                loc.dispatch_event("click")
                return None
            except Exception:  # noqa: BLE001
                return str(e).splitlines()[0][:160]


DIALOG_SELECTOR = "dialog[open], [role=dialog], [role=alertdialog], [aria-modal=true]"


def _run_steps(page, steps: list[dict], before_click: Callable[[], None], wait_s: float, info: dict) -> bool:
    """Kroky z profilu: {click: sel}, {check: sel}, {wait: ms}. Vrátí True, když prošly všechny."""
    fired = False
    for st in steps:
        try:
            if "wait" in st:
                page.wait_for_timeout(int(st["wait"]))
                continue
            sel = st.get("click") or st.get("check")
            loc = page.locator(sel).first
            loc.wait_for(state="visible", timeout=int(wait_s * 1000))
            if not fired:
                before_click()
                fired = True
            if "check" in st:
                loc.check(timeout=4000)
            else:
                err = _click(loc)
                if err:
                    raise RuntimeError(err)
        except Exception as e:  # noqa: BLE001
            info["errors"].append(f"krok {st}: {str(e).splitlines()[0][:160]}")
            return False
    return True


def accept_consent(page, ctx, cmps: list[dict], detected: list[dict], before_click: Callable[[], None],
                   wait_s: float = BANNER_WAIT_S) -> dict:
    """Přijme souhlas: steps → accept_selectors → modal_steps (viditelný dialog) → katalog → JS API → text."""
    info: dict[str, Any] = {"clicked": False, "method": "none", "selector": "", "cmp": "", "cmp_name": "",
                            "detected": [c["id"] for c in detected], "errors": []}
    if detected:
        info["cmp"], info["cmp_name"] = detected[0]["id"], detected[0].get("name", detected[0]["id"])
    plan_consent = getattr(ctx.plan, "consent", {}) or {}
    steps = plan_consent.get("steps") or []
    if steps and _run_steps(page, steps, before_click, wait_s, info):
        info.update(clicked=True, method="steps", selector=str(steps))
        return info
    profile_cands = [("profile", s, "") for s in _as_list(plan_consent.get("accept_selectors"))]
    modal_steps = plan_consent.get("modal_steps") or []
    modal_tried = False
    cands: list[tuple[str, str, str]] = []
    det_ids = {c["id"] for c in detected}
    for c in detected:
        cands += [("cmp", s, c["id"]) for s in c["accept"]]
    for c in cmps:
        if c["id"] not in det_ids:
            cands += [("cmp", s, c["id"]) for s in c["accept"]]
    t0 = time.monotonic()
    api_tried = False
    while True:
        # Selektory z profilu, potom modal_steps (jen u viditelného dialogu bez tlačítka), potom katalog.
        for method, sel, cid in profile_cands:
            loc = _visible(page, sel)
            if loc is None:
                continue
            before_click()
            err = _click(loc)
            if err:
                info["errors"].append(f"{sel}: {err}")
                continue
            info.update(clicked=True, method=method, selector=sel)
            return info
        if modal_steps and not modal_tried and _visible(page, DIALOG_SELECTOR) is not None:
            modal_tried = True
            if _run_steps(page, modal_steps, before_click, min(wait_s, 4), info):
                info.update(clicked=True, method="modal_steps", selector=str(modal_steps))
                return info
        for method, sel, cid in cands:
            loc = _visible(page, sel)
            if loc is None:
                continue
            before_click()
            err = _click(loc)
            if err:
                info["errors"].append(f"{sel}: {err}")
                continue
            info.update(clicked=True, method=method, selector=sel)
            if cid:
                cm = next((c for c in cmps if c["id"] == cid), {})
                info["cmp"], info["cmp_name"] = cid, cm.get("name", cid)
            return info
        elapsed = time.monotonic() - t0
        if elapsed >= 2 and not api_tried:
            api_tried = True
            for c in detected:
                if not c.get("api"):
                    continue
                try:
                    before_click()
                    page.evaluate(f"async () => {{ {c['api']}; return true; }}")
                    info.update(clicked=True, method="api", selector=c["api"], cmp=c["id"],
                                cmp_name=c.get("name", c["id"]))
                    return info
                except Exception as e:  # noqa: BLE001
                    info["errors"].append(f"API {c['id']}: {str(e).splitlines()[0][:160]}")
        if elapsed >= 2:
            loc = _text_button(page)
            if loc is not None:
                try:
                    label = (loc.inner_text(timeout=1000) or "").strip()[:60]
                except Exception:  # noqa: BLE001
                    label = ""
                before_click()
                err = _click(loc)
                if not err:
                    info.update(clicked=True, method="text", selector=f"text: {label}")
                    return info
                info["errors"].append(f"text: {err}")
        if elapsed >= wait_s:
            return info
        page.wait_for_timeout(500)


def capture_page(browser, pw, url: str, kind: str, variant: str, ctx, trackers, cmps, dom_selectors,
                 budget: Budget, shots_dir: Path, idx: int, do_consent: bool = True,
                 after_hook: Optional[Callable] = None) -> dict:
    rec: dict[str, Any] = {"url": url, "kind": kind, "variant": variant, "console": [], "page_errors": [],
                           "failed": [], "trackers": [], "cz": [], "hits": {"before": [], "after": []},
                           "requests_total": 0, "_scripts": [], "screenshots": {}}
    phase = {"v": "before"}
    context = _context(browser, pw, variant)
    page = context.new_page()

    def on_request(req):
        try:
            _on_request(req)
        except Exception as e:  # noqa: BLE001
            rec.setdefault("handler_errors", []).append(str(e)[:200])

    def _on_request(req):
        rec["requests_total"] += 1
        u = req.url
        try:
            rtype = req.resource_type
        except Exception:  # noqa: BLE001
            rtype = ""
        if rtype == "script" and len(rec["_scripts"]) < 500:
            rec["_scripts"].append(u)
        post = None
        try:
            if req.method == "POST":
                post = req.post_data
        except Exception:  # noqa: BLE001
            post = None
        hit = consent.parse_google_hit(u, post)
        if hit:
            hit["phase"] = phase["v"]
            rec["hits"][phase["v"]].append(hit)
        if CZ_HOST_RE.search(u) and len(rec["cz"]) < 200:
            rec["cz"].append({"url": u[:300], "phase": phase["v"]})
        t = classify_request(u, trackers)
        if t and len(rec["trackers"]) < 400:
            t.update(phase=phase["v"], url=u[:300], method=req.method)
            rec["trackers"].append(t)

    def on_response(resp):
        try:
            if resp.status >= 400:
                rec["failed"].append({"url": resp.url[:300], "status": resp.status,
                                      "type": resp.request.resource_type, "phase": phase["v"]})
        except Exception:  # noqa: BLE001
            pass

    def on_failed(req):
        try:
            f = req.failure or ""
        except Exception:  # noqa: BLE001
            f = ""
        if any(x in f for x in IGNORED_FAILURES):
            return
        rec["failed"].append({"url": req.url[:300], "status": None, "failure": f,
                              "type": req.resource_type, "phase": phase["v"]})

    def on_console(msg):
        try:
            if msg.type == "error" and len(rec["console"]) < 80:
                loc = msg.location or {}
                rec["console"].append({"text": msg.text[:400], "url": (loc.get("url") or "")[:200], "phase": phase["v"]})
        except Exception:  # noqa: BLE001
            pass

    def on_pageerror(err):
        if len(rec["page_errors"]) < 50:
            rec["page_errors"].append({"text": str(err)[:400], "phase": phase["v"]})

    page.on("request", on_request)
    page.on("response", on_response)
    page.on("requestfailed", on_failed)
    page.on("console", on_console)
    page.on("pageerror", on_pageerror)
    try:
        if not _goto(page, url, budget, rec, idle_ms=IDLE_TIMEOUT_MS if variant == "desktop" else MOBILE_IDLE_MS):
            return rec
        page.wait_for_timeout(1500)
        snap = _snapshot(page, context, cmps, dom_selectors)
        try:
            rec["captcha_frames"] = _captcha_frames(page)
        except Exception:  # noqa: BLE001
            rec["captcha_frames"] = []
        try:
            rec["dark_supported"] = bool(page.evaluate(DARK_JS)) if variant == "desktop" else None
        except Exception:  # noqa: BLE001
            rec["dark_supported"] = None
        detected = _detect_cmps(page, rec, snap, cmps)
        rec["cmp_detected"] = [{"id": c["id"], "name": c.get("name"), "by": c["_by"]} for c in detected]
        try:
            page.evaluate(SCROLL_JS)
            page.wait_for_timeout(400)
        except Exception:  # noqa: BLE001
            pass
        rec["screenshots"]["before"] = _shot(page, shots_dir / f"{idx:02d}-{_slug(url)}-{variant}-pred.png",
                                             full=True, height=snap.get("height"))
        rec["before"] = snap
        if do_consent and not budget.expired(10):
            def before_click():
                phase["v"] = "after"
            info = accept_consent(page, ctx, cmps, detected, before_click)
            rec["consent"] = info
            if info["clicked"]:
                try:
                    page.wait_for_load_state("networkidle", timeout=budget.ms(8000))
                except Exception:  # noqa: BLE001
                    pass
                page.wait_for_timeout(2500)
            rec["after"] = _snapshot(page, context, cmps, dom_selectors)
            rec["screenshots"]["after"] = _shot(page, shots_dir / f"{idx:02d}-{_slug(url)}-{variant}-po.png", full=False)
        if after_hook and not budget.expired(5):
            rec["hook"] = after_hook(page, context)
    except Exception as e:  # noqa: BLE001
        rec["error"] = f"{type(e).__name__}: {str(e).splitlines()[0][:200]}"
    finally:
        try:
            context.close()
        except Exception:  # noqa: BLE001
            pass
    return rec


def _shot(page, path: Path, full: bool, height: Optional[int] = None) -> str:
    try:
        if full and height and height > MAX_SHOT_HEIGHT:
            vp = page.viewport_size or DESKTOP_VIEWPORT
            page.screenshot(path=str(path), full_page=True,
                            clip={"x": 0, "y": 0, "width": vp["width"], "height": MAX_SHOT_HEIGHT}, timeout=30_000)
        else:
            page.screenshot(path=str(path), full_page=full, timeout=30_000)
        return str(path)
    except Exception:  # noqa: BLE001
        return ""


def _captcha_frames(page) -> list[dict]:
    out = []
    for fr in page.frames:
        u = fr.url or ""
        if "recaptcha" in u and ("anchor" in u or "bframe" in u) or "challenges.cloudflare.com" in u:
            try:
                txt = fr.evaluate("() => document.body ? document.body.innerText : ''") or ""
            except Exception:  # noqa: BLE001
                txt = ""
            out.append({"url": u[:300], "text": txt[:300], "error": bool(CAPTCHA_ERROR_RE.search(txt))})
    return out


# ---------------------------------------------------------------------------
# Podpis v patičce
# ---------------------------------------------------------------------------

def measure_signature(page, sig: dict, variant: str, out_dir: Path) -> dict:
    """Najde podpis podle ctx.plan.signature, změří kontrast loga a uloží 2× výřez."""
    res: dict[str, Any] = {"variant": variant}
    try:
        page.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
        page.wait_for_timeout(800)
    except Exception:  # noqa: BLE001
        pass
    found = page.evaluate(FIND_SIGNATURE_JS, {"pattern": sig.get("link_pattern") or "", "selector": sig.get("selector") or ""})
    res["find"] = found
    label = sig.get("label") or "dodavatele"
    if found.get("error"):
        res.update(status="error", msg=f"Pravidlo podpisu nejde použít: {found['error']}.")
        return res
    if not found.get("found"):
        res.update(status="fail", msg=f"Patička nemá podpis {label}.")
        return res
    link = page.locator("[data-wlc-sig]").first
    try:
        link.scroll_into_view_if_needed(timeout=3000)
        page.wait_for_timeout(300)
    except Exception:  # noqa: BLE001
        pass
    crop = _signature_crop(page, out_dir / f"podpis-{variant}.png")
    res["crop"] = crop
    logo_info = found.get("logo")
    if not logo_info:
        res.update(status="warn", msg="Podpis je jen text, bez loga.")
        return res
    if not logo_info.get("visible"):
        res.update(status="fail", msg="Logo podpisu není vidět.")
        return res
    logo = page.locator("[data-wlc-logo]").first
    box = logo.bounding_box()
    if not box:
        res.update(status="fail", msg="Logo podpisu není vidět.")
        return res
    bg_info = page.evaluate(BACKGROUND_JS)
    res["background"] = bg_info
    bg_rgb = None
    if bg_info.get("mode") == "color":
        parsed = contrast.parse_css_color(bg_info.get("color", ""))
        if parsed and parsed[3] >= 0.99:
            bg_rgb = parsed[:3]
    if bg_rgb is None:
        bg_rgb = _ring_color(page, box)
        res["background"]["mode_used"] = "ring"
    if bg_rgb is None:
        res.update(status="error", msg="Barvu pozadí patičky se nepodařilo zjistit.")
        return res
    try:
        page.evaluate(TRANSPARENT_JS)
        png = logo.screenshot(omit_background=True, animations="disabled", timeout=10_000)
    finally:
        try:
            page.evaluate(RESTORE_JS)
        except Exception:  # noqa: BLE001
            pass
    try:
        (out_dir / f"podpis-{variant}-logo.png").write_bytes(png)
    except OSError:
        pass
    c = contrast.logo_contrast(png, bg_rgb)
    res["contrast"] = c
    res.update(status=c["verdict"], msg=c["msg"] or "Kontrast loga nejde spočítat.")
    return res


def _ring_color(page, box: dict, ring: int = 12) -> Optional[tuple]:
    vp = page.viewport_size or DESKTOP_VIEWPORT
    x0 = max(0.0, box["x"] - ring)
    y0 = max(0.0, box["y"] - ring)
    x1 = min(float(vp["width"]), box["x"] + box["width"] + ring)
    y1 = min(float(vp["height"]), box["y"] + box["height"] + ring)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    png = page.screenshot(clip={"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}, timeout=10_000)
    from PIL import Image
    import io
    w = Image.open(io.BytesIO(png)).size[0]
    s = w / (x1 - x0)
    inner = (int((box["x"] - x0) * s), int((box["y"] - y0) * s),
             int((box["x"] + box["width"] - x0) * s), int((box["y"] + box["height"] - y0) * s))
    return contrast.median_ring_color(png, inner)


def _signature_crop(page, path: Path, pad: int = 24) -> str:
    try:
        boxes = [b for b in (page.locator("[data-wlc-sig]").first.bounding_box(),
                             page.locator("[data-wlc-logo]").first.bounding_box()
                             if page.locator("[data-wlc-logo]").count() else None) if b]
        if not boxes:
            return ""
        vp = page.viewport_size or DESKTOP_VIEWPORT
        x0 = max(0.0, min(b["x"] for b in boxes) - pad)
        y0 = max(0.0, min(b["y"] for b in boxes) - pad)
        x1 = min(float(vp["width"]), max(b["x"] + b["width"] for b in boxes) + pad)
        y1 = min(float(vp["height"]), max(b["y"] + b["height"] for b in boxes) + pad)
        if x1 - x0 < 2 or y1 - y0 < 2:
            return ""
        page.screenshot(path=str(path), clip={"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}, timeout=10_000)
        return str(path)
    except Exception:  # noqa: BLE001
        return ""


def signature_variant(browser, pw, url: str, variant: str, ctx, cmps, budget: Budget, out_dir: Path) -> dict:
    """Samostatný kontext pro podpis: desktop a tmavý režim ve 2× rozlišení."""
    rec: dict[str, Any] = {}
    context = _context(browser, pw, variant, scale=2)
    page = context.new_page()
    try:
        if not _goto(page, url, budget, rec, idle_ms=15_000):
            return {"variant": variant, "status": "error", "msg": rec.get("error", "Stránka se nenačetla.")}
        page.wait_for_timeout(1000)
        snap = {"scripts": [], "globals": {}}
        detected = _detect_cmps(page, {"_scripts": []}, snap, cmps)
        accept_consent(page, ctx, cmps, detected, lambda: None, wait_s=4)
        page.wait_for_timeout(800)
        out = measure_signature(page, ctx.plan.signature, variant, out_dir)
        if variant == "desktop":
            try:
                out["dark_supported"] = bool(page.evaluate(DARK_JS))
            except Exception:  # noqa: BLE001
                out["dark_supported"] = False
        return out
    except Exception as e:  # noqa: BLE001
        return {"variant": variant, "status": "error", "msg": f"Měření podpisu selhalo: {str(e).splitlines()[0][:160]}"}
    finally:
        try:
            context.close()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# Hlavní funkce
# ---------------------------------------------------------------------------

def run_render(ctx) -> list[Result]:
    """Render home a typových stránek. Vrátí výsledky jen pro zapnuté kontroly."""
    wanted = [i for i in RENDER_IDS if ctx.enabled(i)]
    probes = [p for p in (ctx.plan.probes or []) if p.get("kind") == "rendered" and _probe_active(p, ctx)]
    if not wanted and not probes:
        return []
    try:
        return _run(ctx, wanted, probes)
    except Exception as e:  # noqa: BLE001
        msg = f"Render selhal: {type(e).__name__}: {str(e).splitlines()[0][:200] if str(e) else ''}"
        return ([Result(id=i, status="error", msg=msg, method="rendered") for i in wanted]
                + [_probe_result(p, "error", msg) for p in probes])


def _probe_active(p: dict, ctx) -> bool:
    """Stejná pravidla jako probes.py: when, phases a launch_only."""
    if not profiles._cond_ok(p.get("when"), ctx.facts()):
        return False
    phases = p.get("phases")
    if phases and ctx.phase not in phases:
        return False
    if ctx.options.get("launch_only") and not p.get("launch"):
        return False
    return True


def _cmp_expect_selectors(ctx) -> list[str]:
    """expect u analytics.cmp_present: selektor, seznam selektorů, nebo {dom: "..."}."""
    exp = (ctx.spec("analytics.cmp_present") or {}).get("expect")
    if isinstance(exp, dict):
        exp = exp.get("dom")
    return [s for s in _as_list(exp) if isinstance(s, str) and s.strip()]


def _run(ctx, wanted: list[str], probes: list[dict]) -> list[Result]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        msg = "Playwright není nainstalovaný. Spusť uv sync a playwright install chromium."
        return [Result(id=i, status="error", msg=msg, method="rendered") for i in wanted] + \
               [_probe_result(p, "error", msg) for p in probes]
    budget = Budget(float(ctx.options.get("render_budget_s", TOTAL_BUDGET_S)))
    run_dir = Path(ctx.run_dir)
    shots_dir = run_dir / "screens"
    shots_dir.mkdir(parents=True, exist_ok=True)
    geo = _geo(ctx)
    pages = pick_pages(ctx)
    for p in probes:  # probe s vlastní URL přidá stránku
        if p.get("url"):
            u = urljoin(ctx.final_url, p["url"])
            if all(u.rstrip("/") != x["url"].rstrip("/") for x in pages):
                pages.append({"url": u, "kind": "probe"})
    trackers = load_trackers()
    cmps = load_cmps()
    dom_selectors = {s for p in probes for s in _as_list(p.get("dom_exists")) + _as_list(p.get("dom_absent"))}
    dom_selectors = sorted(dom_selectors | set(_cmp_expect_selectors(ctx)))
    want_sig = "dev.footer_signature" in wanted and bool(ctx.plan.signature)
    captures: list[dict] = []
    signature: list[dict] = []
    skipped: list[str] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled"])
        try:
            for idx, pg in enumerate(pages):
                if budget.expired(15):
                    skipped.append(pg["url"])
                    continue
                captures.append(capture_page(browser, pw, pg["url"], pg["kind"], "desktop", ctx, trackers, cmps,
                                             dom_selectors, budget, shots_dir, idx))
                if budget.expired(15):
                    continue
                hook = None
                if idx == 0 and want_sig:
                    def hook(page, context):  # noqa: ARG001
                        try:
                            return measure_signature(page, ctx.plan.signature, "mobile", run_dir)
                        except Exception as e:  # noqa: BLE001
                            return {"variant": "mobile", "status": "error",
                                    "msg": f"Měření podpisu selhalo: {str(e).splitlines()[0][:160]}"}
                mob = capture_page(browser, pw, pg["url"], pg["kind"], "mobile", ctx, trackers, cmps,
                                   dom_selectors, budget, shots_dir, idx, do_consent=hook is not None, after_hook=hook)
                captures.append(mob)
                if idx == 0 and want_sig:
                    if mob.get("hook"):
                        signature.append(mob["hook"])
                    if not budget.expired(20):
                        d = signature_variant(browser, pw, pg["url"], "desktop", ctx, cmps, budget, run_dir)
                        signature.insert(0, d)
                        dark = d.get("dark_supported") or bool(ctx.plan.signature.get("dark_mode"))
                        if dark and not budget.expired(20):
                            signature.append(signature_variant(browser, pw, pg["url"], "desktop-dark", ctx, cmps,
                                                               budget, run_dir))
        finally:
            browser.close()

    results = _evaluate(ctx, wanted, probes, captures, signature, geo, skipped)
    _save(ctx, run_dir, captures, signature, geo, budget, skipped, results)
    return results


# ---------------------------------------------------------------------------
# Vyhodnocení
# ---------------------------------------------------------------------------

def _state(rec: dict, stage: str, static_tag: bool) -> dict:
    snap = rec.get(stage) or {}
    trackers = [t for t in rec.get("trackers", []) if t.get("phase") == stage]
    info = rec.get("consent") or {}
    cmp_ids = [c["id"] for c in rec.get("cmp_detected") or []]
    return {
        "hits": rec.get("hits", {}).get(stage, []),
        "ics": snap.get("ics"),
        "dataLayer": snap.get("dataLayer") or [],
        "cookies": snap.get("cookies") or [],
        "google_tag": static_tag or bool(snap.get("google_tag"))
                      or any(t.get("id") in ("gtm", "gtag") for t in rec.get("trackers", [])),
        "trackers": trackers,
        "clicked": info.get("clicked", False),
        "method": info.get("method", ""),
        "cmp": info.get("cmp_name") or (cmp_ids[0] if cmp_ids else ""),
    }


def _static_google_tag(ctx) -> bool:
    text = ctx.home.text if ctx.home is not None else ""
    return bool(re.search(r"GTM-[A-Z0-9]{4,}|gtag/js\?id=|['\"]G-[A-Z0-9]{6,}['\"]", text or ""))


def _probe_result(p: dict, status: str, msg: str, evidence: str = "") -> Result:
    return Result(id=p.get("id", "probe"), status=status, msg=msg, evidence=evidence,
                  severity=p.get("severity", ""), role=p.get("role", ""), method="rendered",
                  fix=p.get("fix", ""), source=p.get("source", ""))


def _eval_probe(p: dict, captures: list[dict], ctx) -> Result:
    stage = p.get("stage", "after")
    target = None
    if p.get("url"):
        u = urljoin(ctx.final_url, p["url"]).rstrip("/")
        target = next((c for c in captures if c["variant"] == "desktop" and c["url"].rstrip("/") == u), None)
    else:
        target = next((c for c in captures if c["variant"] == "desktop" and c["kind"] == "home"), None)
    if target is None or target.get("error") and not target.get("before"):
        return _probe_result(p, "error", "Stránka pro kontrolu se v renderu nenačetla.")
    snap = target.get(stage)
    if snap is None:
        return _probe_result(p, "error", f"Render nemá stav {'po souhlasu' if stage == 'after' else 'před souhlasem'}.")
    fail_msg = p.get("msg") or f"Kontrola {p.get('id')} neprošla."
    problems = []
    evidence = []
    try:
        if p.get("cookie"):
            ck = next((c for c in snap.get("cookies") or [] if c["name"] == p["cookie"]), None)
            if ck is None:
                problems.append(f"cookie {p['cookie']} chybí")
            elif p.get("expect_regex") and not re.search(p["expect_regex"], ck.get("value", "")):
                problems.append(f"cookie {p['cookie']}={ck.get('value', '')[:80]}")
            else:
                evidence.append(f"cookie {p['cookie']}={ck.get('value', '')[:80]}")
        html = snap.get("html") or ""
        if p.get("html_regex"):
            m = re.search(p["html_regex"], html, re.I | re.S)
            (evidence if m else problems).append(f"HTML {'obsahuje' if m else 'neobsahuje'} {p['html_regex']}")
        if p.get("forbid_html_regex"):
            m = re.search(p["forbid_html_regex"], html, re.I | re.S)
            (problems if m else evidence).append(f"HTML {'obsahuje ' + m.group(0)[:80] if m else 'neobsahuje zakázaný vzor'}")
        dom = snap.get("dom") or {}
        for sel in _as_list(p.get("dom_exists")):
            (evidence if dom.get(sel) else problems).append(f"{sel}: {dom.get(sel) or 0}×")
        for sel in _as_list(p.get("dom_absent")):
            (problems if dom.get(sel) else evidence).append(f"{sel}: {dom.get(sel) or 0}×")
        if p.get("datalayer_regex"):
            js = json.dumps(snap.get("dataLayer") or [], ensure_ascii=False)
            m = re.search(p["datalayer_regex"], js, re.I | re.S)
            (evidence if m else problems).append(f"dataLayer {'obsahuje' if m else 'neobsahuje'} {p['datalayer_regex']}")
    except re.error as e:
        return _probe_result(p, "error", f"Regex v kontrole {p.get('id')} je chybný: {e}.")
    if problems:
        return _probe_result(p, "fail", fail_msg, "; ".join(problems)[:400])
    return _probe_result(p, "pass", p.get("pass_msg") or "Kontrola prošla.", "; ".join(evidence)[:400])


def _expected_events(spec_expect) -> list[str]:
    if isinstance(spec_expect, dict):
        spec_expect = spec_expect.get("events") or spec_expect.get("product") or []
    if isinstance(spec_expect, str):
        spec_expect = re.findall(r"[a-z_]{4,}", spec_expect)
    events = [e for e in _as_list(spec_expect) if isinstance(e, str)]
    return events or ["view_item"]


def _evaluate(ctx, wanted, probes, captures, signature, geo, skipped) -> list[Result]:
    res: list[Result] = []
    desk = [c for c in captures if c["variant"] == "desktop"]
    home = next((c for c in desk if c["kind"] == "home"), None)
    home_ok = bool(home and home.get("before"))
    static_tag = _static_google_tag(ctx)
    W = set(wanted)

    def err(cid, msg):
        if cid in W:
            res.append(Result(id=cid, status="error", msg=msg, method="rendered"))

    if not home_ok:
        msg = (home or {}).get("error") or "Home se v prohlížeči nenačetla."
        for cid in wanted:
            err(cid, msg)
        res += [_probe_result(p, "error", msg) for p in probes]
        return res

    # dev.js_errors
    if "dev.js_errors" in W:
        perr, cerr = {}, {}
        for c in captures:
            for e in c.get("page_errors", []):
                perr.setdefault(e["text"], f"{c['variant']} {c['url']}")
            for e in c.get("console", []):
                if "Failed to load resource" in e["text"]:
                    continue
                cerr.setdefault(e["text"], f"{c['variant']} {c['url']}")
        data = {"page_errors": [{"text": k, "where": v} for k, v in list(perr.items())[:20]],
                "console_errors": [{"text": k, "where": v} for k, v in list(cerr.items())[:20]]}
        if perr:
            first = next(iter(perr))
            res.append(Result(id="dev.js_errors", status="fail", method="rendered", data=data,
                              msg=f"Stránky hlásí nezachycené chyby JS, počet: {len(perr)}. První: {first[:120]}",
                              evidence="; ".join(list(perr)[:3])[:400]))
        elif cerr:
            res.append(Result(id="dev.js_errors", status="warn", method="rendered", data=data,
                              msg=f"Konzole hlásí chyby, počet: {len(cerr)}. Nezachycenou výjimku stránky nehlásí.",
                              evidence="; ".join(list(cerr)[:3])[:400]))
        else:
            res.append(Result(id="dev.js_errors", status="pass", method="rendered", data=data,
                              msg=f"Konzole je bez chyb na {len(captures)} renderech."))

    # dev.failed_requests
    if "dev.failed_requests" in W:
        seen = {}
        for c in captures:
            for f in c.get("failed", []):
                if f.get("type") not in RESOURCE_TYPES:
                    continue
                seen.setdefault(f["url"], f)
        own = [f for f in seen.values() if same_site(f["url"], ctx.final_url)]
        ev = "; ".join(f"{f.get('status') or f.get('failure', '')} {f['url']}" for f in list(seen.values())[:5])
        data = {"failed": list(seen.values())[:50]}
        if own:
            res.append(Result(id="dev.failed_requests", status="fail", method="rendered", evidence=ev[:600], data=data,
                              msg=f"Soubory webu se nenačetly, počet: {len(own)}. Například {own[0]['url'][:120]} ({own[0].get('status') or own[0].get('failure', '')})."))
        elif seen:
            res.append(Result(id="dev.failed_requests", status="warn", method="rendered", evidence=ev[:600], data=data,
                              msg=f"Soubory z cizích domén se nenačetly, počet: {len(seen)}. Soubory webu se načetly."))
        else:
            res.append(Result(id="dev.failed_requests", status="pass", method="rendered", data=data,
                              msg="Všechny CSS, JS, obrázky a fonty se načetly."))

    # dev.layout_visual
    if "dev.layout_visual" in W:
        shots = {}
        for c in captures:
            for stage, path in (c.get("screenshots") or {}).items():
                if path:
                    shots.setdefault(c["url"], {})[f"{c['variant']}_{stage}"] = path
        res.append(Result(id="dev.layout_visual", status="manual", method="rendered",
                          msg="Prohlédni screenshoty desktopu a mobilu. Hledej rozbitý layout a překryvy.",
                          evidence=f"{sum(len(v) for v in shots.values())} screenshotů", data={"screenshots": shots}))

    # dev.captcha
    if "dev.captcha" in W:
        res.append(_captcha(desk))

    # dev.footer_signature
    if "dev.footer_signature" in W:
        res.append(_signature_result(ctx, signature))

    # analytics.cmp_present
    if "analytics.cmp_present" in W:
        res.append(_cmp_present(ctx, home))

    # souhlas
    consent_ids = [i for i in consent.CONSENT_IDS if i in W]
    if consent_ids:
        per_page = []
        for c in desk:
            if not c.get("before"):
                continue
            before = _state(c, "before", static_tag)
            after = _state(c, "after", static_tag) if c.get("after") else {"clicked": False}
            per_page.append((c["url"], consent.evaluate(before, after, ctx)))
        merged = consent.merge(per_page)
        res += [r for r in merged if r.id in W]
        if geo.get("loc") is None:
            for r in res:
                if r.id in consent.REGION_SENSITIVE and not r.note:
                    r.note = "Zemi výstupní IP se nepodařilo zjistit."

    # seo.rendered_content_match
    if "seo.rendered_content_match" in W:
        res.append(_content_match(ctx, home))

    # e-shop
    if "eshop.datalayer_ecommerce" in W:
        res.append(_ecommerce(ctx, desk))
    if "eshop.cz_conversions" in W:
        res.append(_cz_conversions(desk))

    # probes
    res += [_eval_probe(p, captures, ctx) for p in probes]
    if skipped:
        for r in res:
            if r.id in ("dev.js_errors", "dev.failed_requests", "dev.layout_visual"):
                r.note = (r.note + " " if r.note else "") + f"Render nestihl {len(skipped)} stránek v časovém limitu."
    return res


def _captcha(desk: list[dict]) -> Result:
    form_pages = [c for c in desk if (c.get("before") or {}).get("forms")]
    data = {"pages": []}
    if not form_pages:
        return Result(id="dev.captcha", status="skip", method="rendered", msg="Renderované stránky nemají formulář.")
    problems, ok = [], []
    for c in form_pages:
        snap = c["before"]
        rc, ts = snap.get("recaptcha") or {}, snap.get("turnstile") or {}
        console_txt = " ".join(e["text"] for e in c.get("console", []))
        frame_err = any(f.get("error") for f in c.get("captcha_frames", []))
        entry = {"url": c["url"], "forms": snap.get("forms"), "recaptcha": rc, "turnstile": ts, "frame_error": frame_err}
        data["pages"].append(entry)
        if not rc.get("script") and not rc.get("sitekeys") and not ts.get("script"):
            continue
        if rc.get("script") or rc.get("sitekeys"):
            keys = [k for k in rc.get("sitekeys", []) if k]
            if any(not k for k in rc.get("sitekeys", [])) or (rc.get("sitekeys") and not keys):
                problems.append(f"{c['url']}: reCAPTCHA má prázdný sitekey")
            elif frame_err or CAPTCHA_ERROR_RE.search(console_txt):
                problems.append(f"{c['url']}: reCAPTCHA hlásí neplatnou doménu klíče")
            else:
                ok.append(f"{c['url']}: reCAPTCHA {', '.join(keys)[:60] or 'bez klíče v DOM'}")
        if ts.get("script") or ts.get("sitekeys"):
            if ts.get("sitekeys") and not all(ts["sitekeys"]):
                problems.append(f"{c['url']}: Turnstile má prázdný sitekey")
            elif TURNSTILE_ERROR_RE.search(console_txt) or frame_err:
                problems.append(f"{c['url']}: Turnstile hlásí chybu domény")
            else:
                ok.append(f"{c['url']}: Turnstile")
    if problems:
        return Result(id="dev.captcha", status="fail", method="rendered", data=data, evidence="; ".join(problems)[:400],
                      msg=f"Captcha formuláře nefunguje: {problems[0].split(': ', 1)[1]}. Formulář nepůjde odeslat.")
    if not ok:
        return Result(id="dev.captcha", status="skip", method="rendered", data=data,
                      msg=f"Formuláře nemají reCAPTCHA ani Turnstile. Stránek s formulářem: {len(form_pages)}.")
    return Result(id="dev.captcha", status="pass", method="rendered", data=data, evidence="; ".join(ok)[:400],
                  msg="Captcha má klíč a nehlásí chybu domény.")


VARIANT_CZ = {"desktop": "Desktop", "mobile": "Mobil", "desktop-dark": "Tmavý režim"}


def _signature_result(ctx, signature: list[dict]) -> Result:
    if not ctx.plan.signature:
        return Result(id="dev.footer_signature", status="skip", method="rendered",
                      msg="Organizace nemá pravidlo podpisu v patičce.")
    if not signature:
        return Result(id="dev.footer_signature", status="error", method="rendered",
                      msg="Render nestihl změřit podpis v patičce.")
    worst = max(signature, key=lambda s: consent.STATUS_RANK.get(s.get("status", "error"), 2))
    crops = [s.get("crop") for s in signature if s.get("crop")]
    status = worst.get("status", "error")
    msg = f"{VARIANT_CZ.get(worst.get('variant'), worst.get('variant'))}: {worst.get('msg', '')}"
    if status == "pass" and all(s.get("status") == "pass" for s in signature):
        msg = worst.get("msg", "") + f" Ověřeno: {', '.join(VARIANT_CZ.get(s['variant'], s['variant']) for s in signature)}."
    data = {"variants": signature, "crops": crops}
    return Result(id="dev.footer_signature", status=status, method="rendered", msg=msg,
                  evidence=", ".join(f"{s.get('variant')}: {s.get('status')}" for s in signature),
                  note="Prohlédni výřezy podpisu a výsledek výpočtu potvrď." if crops else "", data=data)


def _cmp_present(ctx, home: dict) -> Result:
    info = home.get("consent") or {}
    detected = home.get("cmp_detected") or []
    expect = _cmp_expect_selectors(ctx)
    dom = (home.get("before") or {}).get("dom") or {}
    data = {"detected": detected, "consent": info}
    if expect:
        hits = {s: dom.get(s) for s in expect}
        if any(hits.values()):
            return Result(id="analytics.cmp_present", status="pass", method="rendered", data=data,
                          msg=f"Lišta podle profilu existuje ({', '.join(s for s, n in hits.items() if n)}).",
                          evidence=str(hits))
    name = info.get("cmp_name") or (detected[0]["name"] if detected else "")
    if info.get("clicked"):
        how = {"text": "podle textu tlačítka", "api": "přes JS API", "steps": "kroky z profilu",
               "profile": "selektorem z profilu", "cmp": "selektorem z katalogu",
               "modal_steps": "kroky pro dialog z profilu"}.get(info.get("method"), "")
        msg = f"Web má lištu {name}. Audit ji potvrdil {how}.".replace("lištu .", "lištu.").replace("  ", " ")
        r = Result(id="analytics.cmp_present", status="pass", method="rendered", msg=msg,
                   evidence=info.get("selector", ""), data=data)
        if info.get("method") == "text":
            r.note = "Klik podle textu ověř na screenshotu po souhlasu."
        return r
    if detected:
        return Result(id="analytics.cmp_present", status="warn", method="rendered", data=data,
                      msg=f"Web má lištu {name}, ale audit nenašel tlačítko pro přijetí. Ověř screenshot.")
    trackers = [t for t in home.get("trackers", []) if t.get("id") not in ("gtm", "gtag")]
    if not trackers and not home.get("hits", {}).get("before"):
        return Result(id="analytics.cmp_present", status="pass", method="rendered", data=data,
                      msg="Web nemá lištu, ale ani neposílá měřicí a reklamní požadavky.")
    return Result(id="analytics.cmp_present", status="fail", method="rendered", data=data,
                  msg="Audit lištu se souhlasem nenašel. Web přitom načítá měřicí kódy. Ověř screenshot.",
                  evidence=", ".join(sorted({t.get('name', t.get('id')) for t in trackers}))[:300])


def _content_match(ctx, home: dict) -> Result:
    if ctx.page is None:
        return Result(id="seo.rendered_content_match", status="skip", method="rendered",
                      msg="Chybí statické HTML home pro porovnání.")
    snap = home.get("before") or {}
    r_title, s_title = snap.get("title", ""), ctx.page.title
    r_h1 = (snap.get("h1") or [""])[0] if snap.get("h1") else ""
    s_h1 = ctx.page.h1[0] if ctx.page.h1 else ""
    data = {"static": {"title": s_title, "h1": ctx.page.h1[:5]}, "rendered": {"title": r_title, "h1": snap.get("h1", [])[:5]}}
    problems = []
    if _norm(r_title) != _norm(s_title):
        problems.append(("title", s_title, r_title))
    if _norm(r_h1) != _norm(s_h1) and not (not r_h1 and not s_h1):
        problems.append(("H1", s_h1, r_h1))
    if not problems:
        return Result(id="seo.rendered_content_match", status="pass", method="rendered", data=data,
                      msg="Title a H1 jsou ve statickém HTML stejné jako v renderu.")
    what, s, r = problems[0]
    if not s and r:
        return Result(id="seo.rendered_content_match", status="fail", method="rendered", data=data,
                      msg=f"Statické HTML nemá {what}. Doplní ho až JavaScript, roboti ho nemusí vidět.",
                      evidence=f"render: {r[:120]}")
    return Result(id="seo.rendered_content_match", status="warn", method="rendered", data=data,
                  msg=f"{what} se po renderu liší od statického HTML.",
                  evidence=f"statické: {s[:100]} | render: {r[:100]}")


def _ecommerce(ctx, desk: list[dict]) -> Result:
    prod = next((c for c in desk if c["kind"] == "product" and c.get("before")), None)
    if prod is None:
        prod = next((c for c in desk if (c.get("before") or {}).get("product")), None)
    if prod is None:
        return Result(id="eshop.datalayer_ecommerce", status="skip", method="rendered",
                      msg="Audit nenašel produktovou stránku. Zadej ji volbou render_pages.")
    raw_expect = (ctx.spec("eshop.datalayer_ecommerce") or {}).get("expect")
    # {ga4_hits: [...]} = hledej jen hity /g/collect s en=…, {events: [...]} = jen dataLayer, jinak obojí.
    source = "both"
    if isinstance(raw_expect, dict) and raw_expect.get("ga4_hits"):
        source, raw_expect = "ga4", raw_expect["ga4_hits"]
    elif isinstance(raw_expect, dict) and raw_expect.get("events"):
        source, raw_expect = "datalayer", raw_expect["events"]
    elif isinstance(raw_expect, dict):
        raw_expect = None
    expect = _expected_events(raw_expect)
    on_view = [e for e in expect if e.startswith("view_") or e == "page_view"] or [expect[0]]
    later = [e for e in expect if e not in on_view]
    events = consent.datalayer_events((prod.get("before") or {}).get("dataLayer") or [])
    events += consent.datalayer_events((prod.get("after") or {}).get("dataLayer") or [])
    ga4_events = [e for st in ("before", "after") for h in prod.get("hits", {}).get(st, []) for e in h.get("events", [])]
    found = {"both": set(events) | set(ga4_events), "ga4": set(ga4_events), "datalayer": set(events)}[source]
    where = {"both": "do dataLayer ani do GA4", "ga4": "v hitu GA4", "datalayer": "do dataLayer"}[source]
    missing = [e for e in on_view if e not in found]
    data = {"url": prod["url"], "expected": expect, "source": source, "datalayer_events": sorted(set(events)),
            "ga4_events": sorted(set(ga4_events)), "not_tested": later}
    note = f"Události {', '.join(later)} vyžadují akci na stránce. Ověř je ručně." if later else ""
    if missing:
        return Result(id="eshop.datalayer_ecommerce", status="fail", method="rendered", data=data, note=note,
                      msg=f"Produkt {prod['url']} neposlal {', '.join(missing)} {where}.",
                      evidence=f"události: {', '.join(sorted(found))[:300] or 'žádné'}")
    return Result(id="eshop.datalayer_ecommerce", status="pass", method="rendered", data=data, note=note,
                  msg=f"Produkt poslal {', '.join(on_view)}.", evidence=prod["url"])


def _cz_conversions(desk: list[dict]) -> Result:
    findings: list[tuple[str, str]] = []
    tools: set[str] = set()
    for c in desk:
        src = c.get("cz") if c.get("cz") is not None else c.get("trackers", [])
        urls = [t["url"] for t in src if t.get("phase") == "before"]
        for u in urls:
            if CZ_SCRIPT_RE.search(u):
                tools.add("Seznam" if "seznam" in u else "Heureka")
                continue
            if SKLIK_HIT_RE.search(u):
                tools.add("Sklik")
                q = parse_qs(urlparse(u).query)
                val = (q.get("consent") or [None])[0]
                if val == "1":
                    findings.append(("fail", f"Sklik poslal před souhlasem požadavek s consent=1. {u[:120]}"))
                elif val is None:
                    findings.append(("fail", f"Sklik poslal požadavek bez parametru consent. {u[:120]}"))
                continue
            for rx, tool, st, msg in CZ_RULES:
                if rx.search(u):
                    tools.add(tool)
                    findings.append((st, f"{msg} {u[:120]}"))
                    break
    data = {"tools": sorted(tools), "findings": [f[1] for f in findings]}
    note = "Konverzní kódy na děkovací stránce audit neověří. Ověř je testovací objednávkou."
    if findings:
        st, msg = max(findings, key=lambda f: consent.STATUS_RANK[f[0]])
        return Result(id="eshop.cz_conversions", status=st, method="rendered", msg=msg.split(" http")[0],
                      evidence="; ".join(f[1] for f in findings[:3])[:500], data=data, note=note)
    if not tools:
        return Result(id="eshop.cz_conversions", status="pass", method="rendered", data=data, note=note,
                      msg="Stránky nenačítají Sklik, Heureku ani Zboží.")
    return Result(id="eshop.cz_conversions", status="pass", method="rendered", data=data, note=note,
                  msg=f"{', '.join(sorted(tools))} před souhlasem neposlal žádný měřicí požadavek.")


# ---------------------------------------------------------------------------
# Uložení
# ---------------------------------------------------------------------------

def _save(ctx, run_dir: Path, captures, signature, geo, budget: Budget, skipped, results) -> None:
    clean = []
    for c in captures:
        x = {k: v for k, v in c.items() if not k.startswith("_")}
        for st in ("before", "after"):
            if isinstance(x.get(st), dict):
                x[st] = {k: v for k, v in x[st].items() if k != "html"}
                x[st]["html_bytes"] = len((c.get(st) or {}).get("html") or "")
        clean.append(x)
    duration = round(time.monotonic() - budget.t0, 1)
    payload = {"geo": geo, "duration_s": duration, "skipped_pages": skipped, "pages": clean, "signature": signature}
    path = run_dir / "render.json"
    try:
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    except OSError:
        path = None
    summary = []
    for c in captures:
        hits = [h for st in ("before", "after") for h in c.get("hits", {}).get(st, [])]
        summary.append({
            "url": c["url"], "kind": c["kind"], "variant": c["variant"], "status": c.get("status"),
            "error": c.get("error", ""), "load_ms": c.get("load_ms"), "networkidle": c.get("networkidle"),
            "title": (c.get("before") or {}).get("title", ""), "h1": (c.get("before") or {}).get("h1", [])[:3],
            "screenshots": c.get("screenshots", {}),
            "consent": {k: v for k, v in (c.get("consent") or {}).items() if k != "errors"},
            "cmp_detected": c.get("cmp_detected", []),
            "trackers": sorted({t.get("id") for t in c.get("trackers", [])}),
            "ga4_ids": sorted({h.get("tid") for h in hits if h.get("kind") == "ga4" and h.get("tid")}),
            "js_errors": len(c.get("page_errors", [])), "console_errors": len(c.get("console", [])),
            "failed": len(c.get("failed", [])),
        })
    ctx.shared["render"] = {
        "geo": geo, "duration_s": duration, "json": str(path) if path else "", "pages": summary,
        "skipped_pages": skipped,
        "signature": [{k: v for k, v in s.items() if k in ("variant", "status", "msg", "crop")} for s in signature],
        "statuses": {r.id: r.status for r in results},
    }
