# Specifikace: website-launch-check s profily platforem

Stav: návrh, 2026-12-17. Podle této specifikace se přepíše skill `website-launch-check`.

## Cíl

Skill zkontroluje spuštění jakéhokoli webu. Obecné kontroly platí pro každý web. Profil platformy je upraví podle toho, jak platforma funguje, a doplní postupy oprav v jazyce její administrace.

První platformy: WordPress, Webflow, Shoptet. Organizace může přidat profily vlastních CMS. Web bez rozpoznané platformy dostane profil `generic`.

## Vrstvy

Kontroly se skládají ze 4 vrstev. Pozdější vrstva přepíše dřívější.

1. `generic`: katalog obecných kontrol (tento dokument, část „Katalog kontrol“).
2. Profil platformy: `profiles/platforms/<id>.md`.
3. Typ webu: `profiles/types/eshop.md` nebo `profiles/types/web.md`.
4. Volby z příkazové řádky: `--platform`, `--type`, `--stage staging|production`.

Typ webu je samostatná vrstva, protože e-shop může běžet na WordPressu (WooCommerce), Shoptetu i na vlastním CMS.

## Soubory skillu

```
website-launch-check/
  SKILL.md
  checks/catalog.yaml          katalog kontrol s ID, rolí, závažností a metodou
  profiles/platforms/*.md      profil platformy: YAML hlavička + text pro Clauda
  profiles/types/*.md          vrstva e-shop / prezentační web
  scripts/detect_platform.py   rozpozná platformu
  scripts/audit_html.py        statické kontroly home, robots.txt, sitemapy
  scripts/crawl_sample.py      vzorek URL ze sitemapy
  scripts/render_check.py      Playwright: síť, souhlas, konzole, screenshoty
  scripts/check_psi.py         PageSpeed Insights
  scripts/run_audit.py         spustí vše, složí vrstvy, vyhodnotí, zapíše results.json
  references/report-template.md
  spec/                        specifikace (tento adresář), skill ji za běhu nečte
```

## Průběh auditu

1. `detect_platform.py <URL>` vrátí platformu, jistotu a důkazy.
2. Skill položí jednu úvodní otázku: typ webu, staging nebo produkce, jazykové mutace. Při nízké jistotě detekce se zeptá i na platformu.
3. `run_audit.py <URL> --platform X --type Y --stage Z --out <složka>` spustí statické kontroly, crawl, render a PSI. Složí vrstvy a vyhodnotí každou kontrolu z katalogu i kontroly navíc z profilu.
4. Claude projde screenshoty a výsledky. Potom položí otázky pro kontrolu s člověkem z katalogu a z profilu, všechny v jedné zprávě.
5. Claude zapíše report podle šablony. Postup opravy vezme z profilu, pokud ho profil má.
6. Pokud audit najde nový problém typický pro platformu, Claude navrhne doplnit ho do profilu. Do profilu zapíše až po souhlasu uživatele.

Mezivýsledky (JSON, screenshoty) jdou do `<pracovní složka>/.cache/launch-check/<doména>-<datum>/`. Report jde do pracovní složky jako `launch-report-<doména>-<datum>.md`. Skripty nepoužívají `/tmp`, protože na Windows z Pythonu neexistuje.

## Detekce platformy

Každý profil má v hlavičce seznam signálů. Signál má typ, vzor a váhu.

| Typ signálu | Co porovná |
| :-- | :-- |
| `header` | hlavičku odpovědi home (název + regex hodnoty) |
| `html` | podřetězec nebo regex v HTML home |
| `meta_generator` | regex v `<meta name="generator">` |
| `cookie` | název cookie nastavené při načtení (staticky i v renderu) |
| `probe` | stav a obsah jiné URL, např. `/wp-json/` |

Skript sečte váhy splněných signálů pro každý profil.

- Součet 100 a víc: vysoká jistota, platforma se použije bez otázky.
- Součet 40 až 99: střední jistota, skill se zeptá.
- Pod 40, nebo dva profily s rozdílem pod 30: skill se zeptá, výchozí volba je `generic`.

Výstup: `{"platform": "shoptet", "score": 160, "confidence": "high", "evidence": [...], "candidates": [...]}`.

## Formát profilu

Profil je markdown s YAML hlavičkou. Hlavičku čtou skripty, text čte Claude.

```yaml
---
id: mycms
name: Vlastní CMS
extends: generic
detect:
  - {type: header, name: Sa-Version, match: "^6\\.", weight: 100}
  - {type: html, match: 'id="web2026-gtm-data"', weight: 60}
overrides:                       # klíč = ID kontroly z katalogu
  analytics.ga4_in_html: {skip: true, reason: "GA4 jde vždy přes GTM"}
  seo.www_redirect: {severity: critical, fix: "CMS nemá pravidlo pro www, nastav ho na hostingu."}
probes:                          # kontroly navíc, jen pro tuto platformu
  - id: mycms.sitemap_built
    role: seo
    url: /sitemap.xml
    expect_status: 200
    severity: critical
    msg: "Sitemap vrací {status}. Job web2026.rebuild-sitemap ještě neproběhl."
addons:                          # doplňky platformy, detekují se stejně jako platforma
  woocommerce: [{type: html, match: 'woocommerce', weight: 100}]
consent:                         # jak v renderu přijmout souhlas
  accept_selectors: ["...", "..."]   # zkouší se v pořadí
  steps:                         # volitelné, pro lišty bez tlačítka „přijmout vše“
    - {click: "[data-cookie-consent-category=statistics]"}
    - {click: "[data-cookie-consent-action=save]"}
variables:                       # hodnoty pro URL a regexy v probes
  data_lang: {from: html, regex: 'data-lang="(\d+)"'}
markers:                         # značky v HTML pro stavy, které vrací 200
  maintenance: ['<title>Probíhá údržba</title>']
fixes:                           # ID kontroly → postup opravy v administraci
  seo.robots_blocks_all: "Administrace → Nastavení → Web → indexace"
---
## Otázky pro kontrolu s člověkem
## Známé problémy při spuštění
## Poznámky k vyhodnocení
```

Klíče v `overrides`:

| Klíč | Význam |
| :-- | :-- |
| `skip` | kontrola se nespustí, v reportu je jako „nepoužito“ s důvodem |
| `severity` | `critical`, `optimal`, `nice` |
| `method` | `static`, `rendered`, `probe`, `manual` |
| `expect` | očekávaná hodnota, pokud se liší od obecné |
| `fix` | postup opravy pro tuto platformu |
| `note` | poznámka pro Clauda k vyhodnocení |
| `when` | podmínka: `type: eshop`, `stage: production`, `addon: woocommerce` |

Klíče v `probes`: `id`, `role`, `url`, `method` (jen `GET` a `HEAD`), `follow_redirects` (výchozí `true`), `expect_status` (číslo nebo seznam), `forbid_status`, `expect_regex`, `forbid_regex`, `expect_header`, `forbid_header`, `severity`, `msg`, `when`, `fix`, `for_each`. Regex se vyhodnocuje na těle odpovědi. Probes nikdy neposílají formuláře ani `POST`. Co vyžaduje akci na stránce, patří do renderu.

URL v `probes` může být relativní, nebo absolutní na jiném hostu (staging, `*.myshoptet.com`, `*.webflow.io`). URL a regexy smí obsahovat proměnné `{název}`:

- vestavěné: `{host}`, `{origin}`, `{random}` (náhodný řetězec pro test 404)
- z profilu (`variables`): hodnota z HTML home, hlavičky nebo jiné URL přes regex
- `for_each: hreflang` nebo `for_each: sitemap_children` spustí probe pro každou URL ze seznamu

Když proměnná nemá hodnotu, probe dostane stav `skip` s důvodem. Probe s `follow_redirects: false` posílá požadavek bez cookies, aby výsledek neovlivnila session.

`markers` jsou regexy pro stavy, které platforma vrací se stavem 200: údržba, režim „Již brzy“, zámek heslem. Kontrola `dev.maintenance_mode` je hledá v HTML home a vzorku.

Role kontrol jsou `dev`, `seo`, `analytics`, `eshop` a `pm`. Bezpečnostní nálezy mají roli `dev` a v reportu značku 🔒.

## Kontrola ve vykresleném prohlížeči

`render_check.py` používá Playwright pro Python a Chromium bez okna (headless). Nahrazuje `browser-harness`.

Nastavení prohlížeče (`spec/generic.md`, část 1.4):

- **User agent běžného Chrome pro Windows**, ne výchozí `HeadlessChrome`. S ním některé lišty samy udělí souhlas nebo nevykreslí tlačítka.
- `locale="cs-CZ"`, `timezone_id="Europe/Prague"`.
- Skript zapíše zemi výstupní IP (`https://www.cloudflare.com/cdn-cgi/trace`, pole `loc=`). Výchozí stav souhlasu se liší podle regionu. Mimo EHP skript výsledek kontrol souhlasu označí jako `warn` s poznámkou o regionu.
- Každý render začíná v novém kontextu bez cookies.

Pro každou testovanou stránku (home + 1 až 2 typové stránky):

1. Otevře nový kontext s desktopovým viewportem 1366×900. Pro mobil otevře další nový kontext s profilem zařízení `iPhone 13`. Viewport se tedy nemění až po načtení stránky.
2. Před načtením zapne odposlech konzole (`console`, `pageerror`), neúspěšných požadavků (`requestfailed`, odpověď 4xx/5xx) a všech požadavků.
3. Načte stránku a počká na `networkidle`, nejvýš 20 s.
4. **Stav před souhlasem:** zapíše `window.dataLayer` (objekty `arguments` převede podle `generic.md` 4.1), `window.google_tag_data.ics`, požadavky na GA4 a Google Ads s parametry `gcs` a `gcd`, a požadavky na měřicí a reklamní domény podle `generic.md` část 2.
5. Uloží screenshot celé stránky.
6. **Souhlas:** Provede kroky z profilu (`consent.steps`). Bez nich zkusí selektory z profilu (`consent.accept_selectors`), potom katalog lišt z `generic.md` 1.2 a nakonec hledání podle textu z `generic.md` 1.3. Klik podle textu označí `method: "text"`, aby ho Claude ověřil na screenshotu. Když tlačítko nenajde, zapíše to a pokračuje.
7. **Stav po souhlasu:** znovu zapíše `dataLayer`, `google_tag_data.ics` a požadavky na GA4 a Ads s `gcs` a `gcd`.

**Vyhodnocení souhlasu** se řídí tabulkami v `spec/generic.md` 3.5. Hlavní zdroj stavu je `google_tag_data.ics.entries` a parametr `gcd`, ne `dataLayer`. Lišty nasazené šablonou v GTM do `dataLayer` volání `consent default` nezapíšou (`generic.md` 4.2). Consent Mode v2 je nastavený, pokud `entries.ad_user_data.default` a `entries.ad_personalization.default` existují. Bez hitu GA4 skript vyhodnotí `gcd` z hitu Google Ads.

## Katalog kontrol

Metoda: `static` = HTML a hlavičky staženého souboru, `rendered` = Playwright, `probe` = další HTTP požadavek, `manual` = otázka pro člověka.

Závažnost: 🔴 `critical` (blokuje spuštění nebo kazí data), 🟡 `optimal` (řešit), 🔵 `nice` (volitelné).

### Dev

| ID | Kontrola | Závažnost | Metoda |
| :-- | :-- | :-- | :-- |
| `dev.home_status` | home vrací 200 | 🔴 | static |
| `dev.maintenance_mode` | home ani vzorek nevrací 503 / stránku údržby | 🔴 | static |
| `dev.https_enforced` | `http://` přesměruje 301/308 na `https://` | 🔴 | probe |
| `dev.tls_valid` | certifikát platí pro doménu a do expirace zbývá víc než 14 dní | 🔴 | probe |
| `dev.redirect_chain_home` | home má nejvýš 1 přesměrování | 🟡 | static |
| `dev.status_404` | náhodná neexistující URL vrací 404 | 🔴 | probe |
| `dev.no_5xx_sample` | žádná URL ze vzorku nevrací 5xx | 🔴 | static |
| `dev.js_errors` | žádné chyby JS v konzoli (home + typové stránky) | 🟡 | rendered |
| `dev.failed_requests` | žádné prostředky stránky (CSS, JS, obrázky) nevrací 4xx/5xx | 🟡 | rendered |
| `dev.viewport_meta` | `<meta name="viewport">` s `width=device-width` | 🔴 | static |
| `dev.layout_visual` | layout na desktopu a mobilu není rozbitý | 🟡 | rendered + Claude |
| `dev.favicon` | favicon existuje | 🟡 | static |
| `dev.staging_leak` | HTML neobsahuje odkazy ani prostředky ze staging domény | 🔴 | static |
| `dev.security_headers` | HSTS, `X-Content-Type-Options` | 🔵 | static |

### SEO

| ID | Kontrola | Závažnost | Metoda |
| :-- | :-- | :-- | :-- |
| `seo.robots_present` | `/robots.txt` vrací 200 a text | 🟡 | probe |
| `seo.robots_blocks_all` | `User-agent: *` nemá `Disallow: /` | 🔴 | probe |
| `seo.robots_sitemap_ref` | `robots.txt` odkazuje na sitemapu | 🟡 | probe |
| `seo.sitemap_present` | sitemapa existuje a vrací 200 (hint z robots.txt, `/sitemap.xml`, `/sitemap_index.xml`) | 🔴 | probe |
| `seo.sitemap_urls_ok` | URL ze vzorku vrací 200, nepřesměrovávají a nemají noindex | 🔴 | static |
| `seo.sitemap_host_match` | URL v sitemapě jsou na produkční doméně a HTTPS | 🔴 | static |
| `seo.meta_noindex` | home a vzorek nemají `noindex` v meta ani v `X-Robots-Tag` | 🔴 | static |
| `seo.www_redirect` | jedna z variant www / bez www přesměruje 301 na druhou | 🔴 | probe |
| `seo.trailing_slash` | URL s lomítkem a bez lomítka nevrací obě 200 bez canonical | 🟡 | probe |
| `seo.title` | title existuje, 10 až 70 znaků, unikátní ve vzorku | 🔴 | static |
| `seo.meta_description` | description existuje, unikátní ve vzorku | 🟡 | static |
| `seo.h1_single` | právě jedna H1 | 🟡 | static |
| `seo.canonical_present` | canonical existuje a je absolutní | 🟡 | static |
| `seo.canonical_host_match` | canonical míří na stejný host a schéma jako výsledná URL | 🔴 | static |
| `seo.hreflang_valid` | odkaz sám na sebe, zpětné odkazy, `x-default` (jen vícejazyčné weby) | 🔴 | static |
| `seo.lang_attr` | `<html lang>` odpovídá jazyku | 🟡 | static |
| `seo.og_tags` | `og:title`, `og:description`, `og:image` | 🟡 | static |
| `seo.schema_present` | strukturovaná data (JSON-LD, microdata nebo RDFa) jdou parsovat, typy podle typu webu | 🟡 | static |
| `seo.images_alt` | obrázky ve vzorku mají `alt` | 🔵 | static |
| `seo.rendered_content_match` | title a H1 ve statickém HTML odpovídají renderu (web nezávisí jen na JS) | 🟡 | rendered |
| `seo.cwv_mobile` | PSI mobil: LCP < 2,5 s, CLS < 0,1, INP < 200 ms (INP jen z dat CrUX) | 🟡 | probe |
| `seo.gsc_verified` | doména je ověřená v Search Console a sitemapa odeslaná | 🟡 | manual |
| `seo.redirects_migration` | při redesignu vedou staré URL 301 na nové | 🔴 | manual |

### Analytika

| ID | Kontrola | Závažnost | Metoda |
| :-- | :-- | :-- | :-- |
| `analytics.measurement_present` | stránka obsahuje GA4 nebo GTM | 🔴 | static + rendered |
| `analytics.ga4_in_html` | GA4 ID přímo v HTML (informace, kvůli ověření vlastníka) | 🔵 | static |
| `analytics.ga4_hit_sent` | po souhlasu odejde požadavek na `/g/collect` | 🔴 | rendered |
| `analytics.duplicate_tags` | stejné GA4 ID se neměří dvakrát (dvojí page_view) | 🔴 | rendered |
| `analytics.ua_legacy` | v HTML není starý UA kód | 🟡 | static |
| `analytics.cmp_present` | web má lištu se souhlasem | 🔴 | rendered |
| `analytics.consent_default_denied` | před souhlasem `gcs=G100` nebo žádný požadavek na GA4 | 🔴 | rendered |
| `analytics.consent_mode_v2` | `consent default` obsahuje `ad_user_data` a `ad_personalization` | 🔴 | rendered |
| `analytics.ga4_owner` | GA4 property patří klientovi | 🔴 | manual |
| `analytics.ga4_links` | GA4 propojené se Search Console a Google Ads | 🟡 | manual |
| `analytics.internal_traffic` | vyloučené IP adresy dodavatele a klienta | 🟡 | manual |
| `analytics.retention` | uchování dat 14 měsíců | 🟡 | manual |

### E-shop (jen `type: eshop`)

| ID | Kontrola | Závažnost | Metoda |
| :-- | :-- | :-- | :-- |
| `eshop.product_schema` | produktová stránka má `Product` + `Offer` s cenou a dostupností (JSON-LD nebo microdata) | 🟡 | static |
| `eshop.datalayer_ecommerce` | produkt pošle `view_item`, košík `add_to_cart` (podle názvů z profilu) | 🔴 | rendered |
| `eshop.test_order` | testovací objednávka poslala `purchase` s value, currency a items | 🔴 | manual |
| `eshop.cz_conversions` | Sklik, Heureka a Zboží konverze respektují souhlas | 🟡 | rendered + manual |
| `eshop.feeds` | XML feedy vrací 200 a obsahují produkční URL | 🟡 | probe |

### PM

| ID | Kontrola | Závažnost | Metoda |
| :-- | :-- | :-- | :-- |
| `pm.team_informed` | SEO a analytik vědí o spuštění a datu | 🔴 | manual |
| `pm.access_handover` | klient má přístupy do GA4, GSC a Ads | 🔴 | manual |

## Výsledek kontroly

Každá kontrola v `results.json` má tvar:

```json
{"id": "seo.robots_blocks_all", "role": "seo", "severity": "critical",
 "status": "fail", "method": "probe", "evidence": "robots.txt:2 Disallow: /",
 "msg": "...", "fix": "...", "source": "generic|shoptet|type:eshop|org:<id>"}
```

`status` je `pass`, `fail`, `warn`, `skip`, `manual` nebo `error`. Report z tohoto souboru čte fakta. Kontrola se stavem `error` jde do sekce „Neověřeno“, ne mezi chyby.

## Specifikace platforem

Každá platforma má v `spec/` vlastní dokument podle šablony `spec/sablona-platformy.md`. Z něj vznikne profil v `profiles/platforms/`.

## Fáze spuštění a organizace

Procházení webu přes Scrapling a kontrolu odkazů popisuje `spec/02-prochazeni-webu.md`. Skript `crawl_site.py` nahrazuje `crawl_sample.py`.

Fáze `pre`, `launch` a `post` popisuje `SKILL.md`. Napojení na systém pro úkoly a úložiště organizace popisuje `org.md` dané organizace.
