# Specifikace platformy: Webflow

Stav: návrh, 2026-12-17. ID profilu: `webflow`. ID kontrol jsou z katalogu v `spec/00-architektura.md`.

Ověřené weby (HTML, hlavičky, `robots.txt`, sitemapa, 404, přesměrování, stažené 2026-12-17):

| Zkratka | Produkce | Staging subdoména | Poznámka |
| :-- | :-- | :-- | :-- |
| W1 | `https://finsweet.com/` | `finsweet.webflow.io` | reverse proxy přes `wf.finsweet.com`, Consent Pro + GTM |
| W2 | `https://www.jasper.ai/` | `jasper-new.webflow.io` | default doména www, GTM |
| W3 | `https://www.flowbase.co/` | `flowbase-stage.webflow.io` | reverse proxy přes `marketing.flowbase.co`, sitemap index z jiného systému |
| W4 | `https://webflow.com/` | `marketing-main.webflow.io` | sitemapa mimo Webflow |
| W5 | `https://www.digidop.com/` | `digidop-com.webflow.io` | Localization (en + fr) |
| W6 | — | `finsweet-attributes.webflow.io` | jen staging, indexace stagingu zapnutá |

Dokumentace: Webflow Help Center (`help.webflow.com`). Web nápovědy vrací pro roboty 403. Texty článků jsem proto četl přes veřejné Zendesk API `https://help.webflow.com/api/v2/help_center/en-us/articles/<id>.json`. Odkazy níže vedou na lidskou verzi článku.

Zdroje (dále jen zkratkou):

- [D-idx] Disable search engine indexing: https://help.webflow.com/hc/en-us/articles/33961368603539
- [D-sm] Create a sitemap in Webflow: https://help.webflow.com/hc/en-us/articles/33961355371667
- [D-stg] Webflow staging subdomain: https://help.webflow.com/hc/en-us/articles/33961419650067
- [D-cstg] Add a custom staging domain: https://help.webflow.com/hc/en-us/articles/46651756818323
- [D-pub] Publishing workflow: https://help.webflow.com/hc/en-us/articles/46651740529811
- [D-can] Set canonical tags to improve SEO: https://help.webflow.com/hc/en-us/articles/33961263684115
- [D-dom] Set a default domain: https://help.webflow.com/hc/en-us/articles/33961339571475
- [D-root] Set the root domain as the default domain: https://help.webflow.com/hc/en-us/articles/33961368398099
- [D-301] How do I set up redirects in Webflow?: https://help.webflow.com/hc/en-us/articles/33961294898835
- [D-loc] Localized SEO and locale routing: https://help.webflow.com/hc/en-us/articles/33961235675155
- [D-pwd] Password protect your site or web pages: https://help.webflow.com/hc/en-us/articles/33961298873235
- [D-404] 404 error page: https://help.webflow.com/hc/en-us/articles/33961393564435
- [D-url] Page URLs: https://help.webflow.com/hc/en-us/articles/33961362705171
- [D-ga] How do I connect my Webflow site to Google Analytics?: https://help.webflow.com/hc/en-us/articles/33961293143059
- [D-gst] Connect Google site tools to your Webflow site: https://help.webflow.com/hc/en-us/articles/33961193954835
- [D-code] Custom code in head and body tags: https://help.webflow.com/hc/en-us/articles/33961357265299
- [D-cons] Manage site tracking consent: https://help.webflow.com/hc/en-us/articles/34272466616083
- [D-priv] Analyze & Optimize compliance with privacy laws: https://help.webflow.com/hc/en-us/articles/34273101581715
- [D-form] Form submissions: https://help.webflow.com/hc/en-us/articles/33961344521235
- [D-og] Control the look of social shares with Open Graph: https://help.webflow.com/hc/en-us/articles/33961370297107
- [D-schema] Add schema markup in Webflow: https://help.webflow.com/hc/en-us/articles/45766917223955
- [D-ecom] Webflow Ecommerce overview: https://help.webflow.com/hc/en-us/articles/33961345384339
- [API-cons] Consent management (Browser API): https://developers.webflow.com/browser/reference/consent-management
- [API-smi] Sitemap indexing, update item: https://developers.webflow.com/data/v2.0.0-beta/reference/sitemap-indexing/cms-items/update-item
- [B-gtg] Google tag gateway: Now on Webflow: https://webflow.com/blog/google-tag-gateway-now-on-webflow
- [FS-cc] Finsweet Cookie Consent README: https://cdn.jsdelivr.net/npm/@finsweet/cookie-consent@1/README.md
- [FS-cp] Consent Pro, HTML Attributes Reference: https://fs-consentpro-docs.pages.dev/v2/developer/attributes

## 1. Rozpoznání platformy

Nejspolehlivější signál je atribut `data-wf-site` s 24místným hex ID na `<html>`. Měly ho všechny ověřené weby W1 až W6, i ty za reverse proxy.

| Typ | Vzor | Váha | Jde vypnout? | Důkaz |
| :-- | :-- | --: | :-- | :-- |
| `html` | `<html[^>]*\bdata-wf-site="[0-9a-f]{24}"` | 100 | ne, generuje ho Webflow | W1 až W6 |
| `html` | `<html[^>]*\bdata-wf-page="[0-9a-f]{24}"` | 40 | ne | W1 až W6 |
| `header` | `x-wf-region` (jakákoli hodnota, viděno `us-east-1`) | 60 | jen proxy ji může zahodit | W1 až W6, i `robots.txt` |
| `header` | `surrogate-key` obsahuje `\b[0-9a-f]{24}\b` a `pageId:` | 40 | jen proxy | W1 až W5 |
| `html` | `cdn\.prod\.website-files\.com/[0-9a-f]{24}/` | 60 | ne, Webflow tam dává CSS, JS i obrázky | W1 až W5 |
| `html` | `d3e54v103j8qbb\.cloudfront\.net/js/jquery-[0-9.]+\.min\.[0-9a-f]+\.js\?site=` | 40 | ne | W1, W2, W3, W5 |
| `html` | `/js/webflow\.(schunk\.)?[0-9a-f.]+\.js` | 30 | ne | W1, W2, W4 |
| `meta_generator` | `^Webflow$` | 40 | ano, chybí na W3, W5 a `www.relume.ai` | W1, W2, W4, W6 |

Další atribut `data-wf-domain` na `<html>` ukazuje doménu, na kterou Webflow stránku publikoval. Na W1 je to `wf.finsweet.com` a na W3 `marketing.flowbase.co`. Pokud se liší od auditované domény, web běží přes reverse proxy. Skript to zapíše do důkazů, ale neboduje to.

Rozlišení od podobných platforem:

- **Webflow hosting vs. export:** Exportovaný kód poběží jinde a nemá hlavičku `x-wf-region`. Profil proto nastaví `hosting: webflow` jen při této hlavičce. Bez ní neplatí postupy oprav v Site settings (301, sitemapa, `robots.txt`). Jak vypadá exportované HTML, jsem neověřil (část 10).
- **Webflow vs. Framer, Wix:** Ty nemají `data-wf-site` ani CDN `website-files.com`.
- **Webflow Ecommerce:** Detekce stejná, typ webu `eshop` určí uživatel nebo reservované cesty `/checkout`, `/order-confirmation` [D-url].

## 2. Indexace a URL

Webflow má dvě oddělené domény: staging subdoménu `<slug>.webflow.io` a produkční vlastní domény [D-stg]. Staging je veřejně dostupný a je to hlavní zdroj chyb při spuštění.

### Staging subdoména `*.webflow.io`

- Indexaci stagingu vypne přepínač **Site settings → SEO → Indexing → Staging indexing** na off. Starší název je „Disable Webflow subdomain indexing“ [D-idx].
- Přepínač vyžaduje Site plan nebo placený Workspace [D-idx].
- Výsledek: jen na stagingu vznikne `robots.txt` s obsahem `User-agent: *` a `Disallow: /` [D-idx]. Ověřeno na W1, W2, W3, W4, W5 a `relume-library.webflow.io`.
- Při zapnuté indexaci stagingu vrací `robots.txt` stav 200 a prázdné tělo. Ověřeno na W6.
- HTML stránky stagingu nemají `noindex` v meta ani v `X-Robots-Tag`. Ověřeno na `jasper-new.webflow.io` a `finsweet.webflow.io`. Staging tedy chrání jen `robots.txt`.
- Staging slouží k testu custom code a ke schválení designu. Publikovat jde jen na staging bez produkce [D-stg].
- Enterprise může mít vlastní staging doménu místo `webflow.io` [D-cstg].
- Neexistující subdoména `*.webflow.io` vrací 404 se `surrogate-key: <host> 404req`. Ověřeno na `webflow-templates.webflow.io`.

**Jak audit najde staging subdoménu z produkce.** Název CSS souboru obsahuje slug stagingu. Ověřeno na W1 až W5:

| Produkce | CSS v `<link>` a v hlavičce `Link` | Staging |
| :-- | :-- | :-- |
| W1 | `/css/finsweet.webflow.shared.57a380258.min.css` | `finsweet.webflow.io` |
| W2 | `/css/jasper-new.webflow.shared.3b8b09f10.min.css` | `jasper-new.webflow.io` |
| W3 | `/css/flowbase-stage.shared.e97707000.min.css` | `flowbase-stage.webflow.io` |
| W4 | `/css/marketing-main.webflow.shared.83331d702.min.css` | `marketing-main.webflow.io` |
| W5 | `/css/digidop-com.shared.203912fce.min.css` | `digidop-com.webflow.io` |

Regex na HTML nebo hlavičku `Link`: `cdn\.prod\.website-files\.com/([0-9a-f]{24})/css/([a-z0-9-]+?)(?:\.webflow)?\.(?:shared|[0-9a-f]{24})\.`. Skupina 1 je ID webu, skupina 2 slug. Shodu potvrdí hlavička `surrogate-key` na `https://<slug>.webflow.io/robots.txt`. Ta obsahuje stejné 24místné ID jako `data-wf-site` na produkci. Ověřeno na W1 až W5.

### `robots.txt` na produkci

- Obsah píše uživatel do pole robots.txt v **Site settings → SEO → Indexing** [D-idx].
- Přepínače Traffic control ve stejné sekci generují pravidla pro skupiny botů (vyhledávače, AI boti) [D-idx].
- Jednou vytvořený `robots.txt` nejde smazat. Uživatel ho musí přepsat na `User-agent: *` a `Disallow:` [D-idx].
- Webflow sám přidá řádek `Sitemap:` s adresou `sitemap.xml` [D-sm]. Přepínač **Remove sitemap.xml from robots.txt** ho odebere, vyžaduje placený Site plan [D-sm].
- Odpověď `robots.txt` nese vždy hlavičku `x-robots-tag: noindex`. Ověřeno na W1, W2, W3, W5 a všech stagingách. Týká se jen souboru `robots.txt`, ne stránek webu.
- Za reverse proxy ukazuje `Sitemap:` na doménu, na kterou Webflow publikuje. Na W1 je to `Sitemap: https://wf.finsweet.com/sitemap.xml`, adresa přesměruje 301 na `https://finsweet.com/sitemap.xml`.

### Meta robots a noindex

- Webflow nevkládá `<meta name="robots">`, pokud ho uživatel nevypne. Ověřeno na W1, W2, W5.
- Přepínač **Page settings → SEO settings → Sitemap indexing** na off vloží `<meta content="noindex" name="robots">` a stránku vyřadí ze sitemapy [D-idx].
- Přepínač jde použít, jen když je zapnutá automatická sitemapa [D-idx].
- U CMS položky je stejný přepínač v **Item details → Sitemap Indexing**, jen na placeném Site planu [D-idx].
- Globální noindex celé produkce Webflow nemá. Celý web skryje jen heslo nebo `robots.txt` [D-idx], [D-pwd].

### Sitemapa

- URL je vždy `/sitemap.xml`. Zapíná ji **Site settings → SEO → Sitemap → Auto-generate sitemap** [D-sm].
- Webflow ji přegeneruje při každém publikování. Každá URL má `<lastmod>` [D-sm]. Ověřeno na W1, W2, W5.
- Content-Type je `application/xml` [D-sm]. Ověřeno na W2.
- Při vypnuté automatické sitemapě vloží uživatel vlastní XML do pole **Custom sitemap.xml** [D-sm].
- `/sitemap.xml` po prvním publikování nejde smazat [D-sm].
- Sitemapa obsahuje statické stránky a publikované CMS položky. Archivované položky a nikdy nepublikované koncepty vynechá [API-smi].
- Stránky blokované v `robots.txt` a stránky s `noindex` z custom code v sitemapě zůstanou [D-idx].
- Hosty v `<loc>` odpovídají Global canonical tag URL, ne doméně publikování. Na W1 je `<loc>` na `finsweet.com`, publikuje se na `wf.finsweet.com`. Je to odvozené z jednoho webu, viz část 10.
- Utility stránky `/401` a `/404` v sitemapě W1 nejsou.

### Canonical

- Canonical vzniká jen při vyplněném **Site settings → SEO → Global canonical tag URL**. Hodnota + slug stránky = canonical [D-can].
- Bez vyplněného pole Webflow canonical nevloží. Ověřeno na W6 (bez canonical) proti W1, W2, W5 (s canonical).
- Hodnota musí mít `https://`, musí odpovídat default doméně a nesmí končit lomítkem. Lomítko na konci vytvoří `//contact` [D-can].
- Canonical na stagingu míří na produkci, pokud je pole vyplněné. Ověřeno: `jasper-new.webflow.io` → `https://www.jasper.ai`, `finsweet.webflow.io` → `https://finsweet.com`.
- Canonical domovské stránky nemá koncové lomítko: `https://finsweet.com`, `https://www.jasper.ai`.
- Statická stránka může mít vlastní canonical v **Page settings → SEO settings → Page canonical URL** [D-can].
- Canonical vložený přes GTM spolu s globálním vytvoří dva canonical tagy [D-can].

### Hreflang a Localization

- Localization generuje hreflang v `<head>` a v automatické sitemapě. Obojí jde zapnout v **Localize panel → SEO** [D-loc].
- Sitemapa obsahuje `xhtml:link` pro každý jazyk a `x-default` na primární locale. Ověřeno na W5: `hreflang="x-default" href="https://www.digidop.com"`.
- Web může mít hreflang jen v sitemapě. W5 nemá hreflang v HTML domovské stránky.
- Do sitemapy jdou jen locales se zapnutým publikováním [D-loc].
- Směrování na locale používá 302 a nejde vypnout [D-loc].
- 301 pravidla neplatí pro lokalizované cesty. `/old-url` a `/es/old-url` potřebují dvě pravidla [D-301], [D-loc].

### Přesměrování

- **HTTPS:** `http://` přesměruje 301 na `https://`. Ověřeno na W2 a `jasper-new.webflow.io`.
- **www a root:** Ostatní připojené domény přesměruje 301 na default doménu. Default se nastaví v **Site settings → Publishing → Production → Make default** [D-dom]. Ověřeno: `jasper.ai` → 301 `https://www.jasper.ai/`, `www.finsweet.com` → 301 `https://finsweet.com/`.
- Quick connect nastaví default na `www` [D-dom]. Root jako default vyžaduje nové DNS záznamy Webflow [D-root].
- Doména přidaná po nastavení default domény se v menu Publish neobjeví. Default se musí nastavit znovu [D-dom].
- **Lomítko na konci:** `/blog/` přesměruje 301 na `/blog`. Ověřeno na W2.
- **301 pravidla:** **Site settings → Publishing → 301 redirects**, zástupné znaky `(.*)` a `%1`, import a export CSV. Vyžaduje placený plán. Doporučený strop je 1 000 pravidel [D-301].
- Pravidlo pro existující statickou stránku nefunguje, dokud stránku nesmažeš, nedáš do konceptu nebo jí nezměníš slug [D-301].
- Pravidla běží v pořadí vytvoření. Široké pravidlo se zástupným znakem přidané dřív zachytí konkrétní pravidlo přidané později [D-301].

### 404, heslo, utility stránky

- Neexistující URL vrací 404 a titulek `Not Found`. Ověřeno na W1, W2, W4.
- Utility stránka `/404` sama vrací 200. Ověřeno na W1. Pro `dev.status_404` proto nepoužívej cestu `/404`.
- Stránka hesla je utility stránka `/401` a přímý přístup vrací 200. Ověřeno na W1 (`<title>Protected page …</title>`, formulář na `/.wf_auth`).
- Heslo jde nastavit na stránku, složku, CMS šablonu nebo celý web v **Site settings → General → Website password** [D-pwd]. Jaký stav vrací chráněná URL, jsem neověřil (část 10).
- Režim údržby Webflow nemá. Web se „vypne“ jen zrušením publikace nebo heslem [D-pub], [D-pwd].

## 3. Měření a souhlas

Webflow má vestavěnou integraci jen pro Google tag. Ostatní měření jde přes custom code nebo GTM.

### Vkládání kódů

- **GA4 a Google tag:** **Site settings → Integrations → Google Analytics → Measurement ID**. Přijme ID `G-`, `GT-`, `AW-` i `GTM-` [D-ga]. Integrace funguje i bez placeného plánu [D-ga].
- Nápověda místy píše **Apps & Integrations** místo **Integrations** [D-gst]. Profil uvede obě varianty.
- Integrace běží přes Google tag gateway (GTG). GTG posílá data přes infrastrukturu webu, ne přímo na domény Googlu [D-ga], [B-gtg]. Platí i pro GTM ID vložené do integrace [B-gtg].
- **Aplikace Google site tools for Webflow** připojí GA4, GTM a Search Console. Po instalaci je nutné smazat Measurement ID z integrace, jinak se tag načte dvakrát [D-gst].
- **Custom code:** **Site settings → Custom code → Head code / Footer code**, každé pole max. 50 000 znaků. Kód se projeví až po publikování [D-code]. Custom code vyžaduje placený plán [D-ga].
- Webflow doporučuje GA4 jen na jednom místě: integrace, nebo Head code [D-ga].
- **Sklik, Heureka, Zboží, Meta Pixel:** vestavěnou integraci jsem v nápovědě nenašel. Patří do GTM nebo do Head code.
- Ověřené vložení na webech: W1 a W2 mají GTM v Head code, W3 má `gtag.js` v Head code.

### Webflow Analyze a Optimize

- Analyze má vlastní výchozí režim měření: **Always track visitors** (výchozí), **Let visitors opt out**, **Don't track by default** [D-priv].
- Jen **Don't track by default** čeká na souhlas [D-priv].
- Souhlas pro Analyze nastavuje Browser API: `wf.allowUserTracking()`, `wf.denyUserTracking()`, `wf.getUserTrackingChoice()` [API-cons].
- Toto API řídí jen Analyze a Optimize. Na Google Consent Mode nemá vliv [API-cons].

### Lišta se souhlasem

Vestavěnou lištu pro Google tagy Webflow nemá. Nápověda odkazuje na aplikace třetích stran: Finsweet a DataGrail [D-cons].

| CMP | Rozpoznání v HTML | Selektor „přijmout vše“ | Cookie | Důkaz |
| :-- | :-- | :-- | :-- | :-- |
| Finsweet Consent Pro (v2) | `api.consentpro.com/v2/cdn/runtime/<siteId>.js`, atribut `fs-consent-element` | `[fs-consent-element="allow"]` | `fs-consent` | [FS-cp], render W1 |
| Finsweet Cookie Consent (v1, starší) | `@finsweet/cookie-consent@1/fs-cc.js`, `type="fs-cc"` | `[fs-cc="allow"]` | neověřeno | [FS-cc] |
| Cookiebot, CookieYes, OneTrust, Usercentrics | viz obecný seznam v `render_check.py` | obecný seznam | obecné | `spec/00-architektura.md` |

Render W1 (Playwright, 2026-12-17): klik na `[fs-consent-element="allow"]` prošel. Potom vznikla cookie `fs-consent` a odešel `/g/collect` s `gcs=G111`.

### Consent Mode v2

- Webflow sám `consent default` neposílá. Integrace Google Analytics ani Browser API Consent Mode nezmiňují [D-ga], [API-cons].
- Blog o GTG doporučuje Advanced Consent Mode s výchozím `denied`, ale řeší ho GTM nebo CMP [B-gtg].
- **Consent Pro** nastaví výchozí stav přes šablonu v GTM. Na W1 nebyl v `dataLayer` žádný `consent default`. Výchozí stav byl jen v `google_tag_data.ics.entries`: `analytics_storage`, `ad_storage`, `ad_user_data`, `ad_personalization` = `denied`, region `CZ`.
- Po kliknutí poslal Consent Pro `consent update` se 7 klíči, včetně `ad_user_data` a `ad_personalization` = `granted`. Ověřeno renderem W1.

Pro hodnocení to znamená: kontrola `analytics.consent_mode_v2` nesmí číst jen `dataLayer`. Musí číst i `google_tag_data.ics.entries` (část 5).

### dataLayer a Ecommerce

- S Webflow Ecommerce a GA integrací Webflow sleduje „viewed product“, „added product to cart“ a „purchased product“. Vyžaduje zapnuté Ecommerce tracking [D-ga].
- Názvy událostí v GA4 a jejich parametry jsem neověřil (část 10).
- Formuláře: viz `webflow.form_to_webflow` v části 6.

## 4. Strukturovaná data a sociální sítě

Webflow JSON-LD sám negeneruje. Uživatel ho vloží do pole **Page settings → Schema markup**, nebo přes custom code [D-schema].

- Pole Schema markup vypíše JSON-LD do `<head>`. Custom code „Before `</body>`“ ho vypíše na konec stránky [D-schema].
- Schema v obou místech zároveň vytvoří duplicitu [D-schema].
- Na W1, W2 a W5 je JSON-LD v `<head>`, vložený ručně.
- **Open Graph:** **Page settings → Open Graph settings**. Titulek a popis jde převzít ze SEO polí zaškrtávátkem. OG obrázek je JPG nebo PNG z assetů nebo URL [D-og].
- U CMS šablony se OG title, description a image skládají z polí kolekce. Bez pole typu Image OG obrázek nejde nastavit [D-og].
- Webflow vypíše `og:title`, `og:description`, `og:image`, `twitter:title`, `twitter:description`, `twitter:card`. Ověřeno na W2. OG obrázek leží na `cdn.prod.website-files.com`.

## 5. Úpravy obecných kontrol

| ID kontroly | Úprava | Důvod | Důkaz |
| :-- | :-- | :-- | :-- |
| `dev.status_404` | `note`: testuj náhodnou URL, ne `/404` ani `/401` | utility stránky `/404` a `/401` vrací 200 | W1 |
| `dev.maintenance_mode` | `note`: hledej i formulář hesla `action="/.wf_auth"` na home | Webflow nemá režim údržby, web skrývá heslo | [D-pwd], W1 `/401` |
| `dev.redirect_chain_home` | `note`: 302 z home na locale je u Localization očekávaná | směrování locale používá 302 a nejde vypnout | [D-loc] |
| `dev.staging_leak` | `expect`: HTML neobsahuje `https?://[a-z0-9-]+\.webflow\.io` | staging je vždy `*.webflow.io` | [D-stg] |
| `dev.security_headers` | `note`: HSTS a `X-Content-Type-Options` nastavuje hosting, uživatel je nemění | všechny ověřené produkce je mají | W1, W2, W3, W5 |
| `seo.robots_present` | `expect`: 200, prázdné tělo je `warn`, ne `fail` | Webflow vrací 200 i bez obsahu | W6 |
| `seo.robots_blocks_all` | `note`: pokud blokuje, uživatel nejspíš nechal pravidlo z vývoje | `robots.txt` nejde smazat, jen přepsat | [D-idx] |
| `seo.robots_sitemap_ref` | `note`: chybí, když je zapnuté Remove sitemap.xml from robots.txt | Webflow řádek přidává sám | [D-sm] |
| `seo.sitemap_present` | `expect`: jen `/sitemap.xml`. `severity: critical` | Webflow jinou cestu nepoužívá | [D-sm] |
| `seo.sitemap_urls_ok` | `note`: URL s `noindex` v sitemapě = `noindex` z custom code | Sitemap indexing toggle by stránku ze sitemapy vyřadil | [D-idx] |
| `seo.sitemap_host_match` | `note`: chybný host v `<loc>` = chybný Global canonical tag URL | sitemapa bere host z globálního canonical | W1 |
| `seo.meta_noindex` | `note`: hlavičku `x-robots-tag: noindex` na `robots.txt` ignoruj | Webflow ji posílá vždy | W1 až W6 |
| `seo.www_redirect` | `expect`: 301 na default doménu | Webflow přesměruje 301 sám, když je default nastavená | [D-dom], W1, W2 |
| `seo.trailing_slash` | `expect`: `/<slug>/` → 301 `/<slug>`. `severity: nice` | Webflow lomítko odstraní sám | W2 |
| `seo.canonical_present` | `severity: critical` | bez Global canonical tag URL Webflow canonical vůbec nevloží a staging zůstane bez canonical | W6, [D-can] |
| `seo.canonical_host_match` | `note`: canonical home bez koncového lomítka je v pořádku. `forbid_regex`: `https?://[^/]+//` | Webflow píše `https://domena.cz` bez lomítka. Lomítko v nastavení vytvoří `//` | W1, W2, [D-can] |
| `seo.hreflang_valid` | `method: static`, čti i `xhtml:link` v `/sitemap.xml` | hreflang může být jen v sitemapě | W5, [D-loc] |
| `seo.schema_present` | `severity: nice` pro prezentační web | Webflow JSON-LD negeneruje, je to ruční práce | [D-schema] |
| `analytics.ga4_hit_sent` | `note`: hledej cestu `/g/collect` na jakémkoli hostu | integrace jde přes Google tag gateway | [D-ga], [B-gtg] |
| `analytics.duplicate_tags` | `note`: typická příčina je integrace + Head code, nebo integrace + Google site tools | Webflow na to sám upozorňuje | [D-ga], [D-gst] |
| `analytics.consent_mode_v2` | `method: rendered`, čti `dataLayer` i `google_tag_data.ics.entries` | Consent Pro nastaví default přes GTM šablonu mimo `dataLayer` | render W1 |
| `analytics.consent_default_denied` | `note`: stejné jako výše, default může být jen v `ics.entries` s regionem | regionální default `CZ` | render W1 |
| `eshop.datalayer_ecommerce` | `note`: Webflow Ecommerce posílá události přes GA integraci, ne do `dataLayer` | události posílá integrace | [D-ga] |

## 6. Kontroly navíc

Všechny sondy na stagingu potřebují slug z části 2. Pokud slug nejde zjistit, nebo `surrogate-key` stagingu neobsahuje stejné ID webu, sondy dostanou stav `error` a otázku pro člověka.

### `webflow.staging_robots_disallow`

- Role: `seo`. Závažnost: `critical`. `when: stage: production`.
- URL: `https://<slug>.webflow.io/robots.txt`.
- Očekává: stav 200 a `expect_regex: (?m)^Disallow:\s*/\s*$`.
- Nález: „Staging `<slug>.webflow.io` jde indexovat. Vyhledávače najdou kopii webu na webflow.io.“
- Důkaz: [D-idx]. Ověřeno: W1 až W5 a `relume-library.webflow.io` mají `Disallow: /`. W6 má prázdné tělo.

### `webflow.staging_canonical`

- Role: `seo`. Závažnost: `critical`, pokud zároveň selže `webflow.staging_robots_disallow`. Jinak `optimal`.
- URL: `https://<slug>.webflow.io/`.
- Očekává: `expect_regex: <link[^>]+rel="canonical"[^>]+href="https://<produkční host>` (pořadí atributů v HTML je `href` před `rel`, regex musí brát obě pořadí).
- Nález: „Staging nemá canonical na produkci. Global canonical tag URL je prázdný nebo chybný.“
- Důkaz: [D-can]. Ověřeno: `jasper-new.webflow.io` a `finsweet.webflow.io` mají canonical na produkci. W6 canonical nemá.

### `webflow.global_canonical_value`

- Role: `seo`. Závažnost: `critical`. Metoda `static` na home a vzorku.
- Očekává: canonical začíná `https://`, host = výsledný host po přesměrování, neobsahuje `webflow.io`, `forbid_regex: https?://[^/]+//`.
- Nález: „Global canonical tag URL je `{value}`. Musí být `https://<default doména>` bez lomítka na konci.“
- Důkaz: [D-can].

### `webflow.staging_newer_than_production`

- Role: `dev`. Závažnost: `optimal`. `when: stage: production`.
- Metoda: porovnej hash CSS `…/css/<slug>(.webflow)?.shared.<hash>.min.css` na produkci a na stagingu.
- Očekává: stejný hash.
- Nález: „Staging má jiný CSS než produkce. Poslední publikování nejspíš šlo jen na staging.“
- Důkaz: při synchronní publikaci jsou hashe stejné na W1, W2, W3, W5. Rozdílný hash jsem nevyzkoušel (část 10). Proto `warn`, nikdy `fail`.

### `webflow.robots_sitemap_host`

- Role: `seo`. Závažnost: `optimal`.
- URL: `/robots.txt`.
- Očekává: host v řádku `Sitemap:` = produkční host.
- Nález: „`robots.txt` odkazuje na sitemapu na `{host}`. Za reverse proxy zapni Remove sitemap.xml from robots.txt a dopiš vlastní řádek.“
- Důkaz: [D-sm]. Ověřeno: W1 má `Sitemap: https://wf.finsweet.com/sitemap.xml`.

### `webflow.wf_domain_match`

- Role: `dev`. Závažnost: `nice` (informace).
- Metoda: `static`, atribut `data-wf-domain` na `<html>` home.
- Očekává: hodnota = auditovaný host. Hodnota `*.webflow.io` na produkci je `critical`.
- Nález: „Webflow publikuje na `{value}`, web běží přes reverse proxy. Postupy v Site settings platí jen částečně.“
- Důkaz: W1 `wf.finsweet.com`, W3 `marketing.flowbase.co`, `www.relume.ai` → `library-relume-io.relume.work`.

### `webflow.form_to_webflow`

- Role: `pm`. Závažnost: `optimal`. Metoda: `static` + `manual`.
- Metoda: najdi `<form>` s `data-wf-element-id` bez atributu `action`. Takový formulář odešle `webflow.js` na `https://webflow.com/api/v1/form/<data-wf-site>`.
- Nález: „Formulář `{data-name}` posílá data do Webflow. Ověř příjemce notifikací.“ Vygeneruje otázku 1 z části 8.
- Důkaz: kód `webflow.schunk.*.js` na W2 obsahuje `"https://webflow.com/api/v1/form/"+…attr("data-wf-site")`. Výchozí příjemce notifikací je e-mail účtu Webflow [D-form].

## 7. Postupy oprav

| ID kontroly | Oprava ve Webflow |
| :-- | :-- |
| `webflow.staging_robots_disallow` | Site settings → SEO → Indexing → Staging indexing = off → Save → Publish. Vyžaduje Site plan nebo placený Workspace. |
| `webflow.staging_canonical`, `seo.canonical_present`, `webflow.global_canonical_value` | Site settings → SEO → Global canonical tag URL = `https://<default doména>` bez lomítka na konci → Save → Publish. |
| `seo.canonical_host_match` | Stejné jako výše. U jedné stránky: Page settings → SEO settings → Page canonical URL. |
| `seo.robots_blocks_all` | Site settings → SEO → Indexing → pole robots.txt. Přepiš na `User-agent: *` a `Disallow:` → Save → Publish. Smazání pole nestačí. |
| `seo.robots_sitemap_ref`, `webflow.robots_sitemap_host` | Site settings → SEO → Indexing → Remove sitemap.xml from robots.txt = Off. Za reverse proxy On a do robots.txt dopiš `Sitemap: https://<doména>/sitemap.xml`. |
| `seo.sitemap_present` | Site settings → SEO → Sitemap → Auto-generate sitemap = Yes → Save changes → Publish. |
| `seo.sitemap_urls_ok` | Stránka s `noindex`: Page settings → SEO settings → Sitemap indexing = off. CMS položka: Item details → Sitemap Indexing = off. Potom Publish. |
| `seo.meta_noindex` | Page settings → SEO settings → Sitemap indexing = on. Zkontroluj i `noindex` v Page settings → Custom code a v Site settings → Custom code. |
| `seo.www_redirect`, `seo.sitemap_host_match` | Site settings → Publishing → Production → Make default u správné domény → Publish. Potom uprav Global canonical tag URL. |
| `seo.redirects_migration` | Site settings → Publishing → 301 redirects → Old path, Redirect to path → Add redirect path → Publish. Hromadně přes import CSV. Pro jazykové verze zvláštní pravidlo. |
| `seo.hreflang_valid` | Localize panel → SEO → automatické generování hreflang. Ve vlastní sitemapě dopiš hreflang ručně. |
| `seo.title`, `seo.meta_description` | Statická stránka: Page settings → SEO settings. CMS: šablona kolekce → Page settings → SEO settings, vzor z polí kolekce. |
| `seo.og_tags` | Page settings → Open Graph settings. U CMS šablony vyber pole typu Image pro OG obrázek. |
| `seo.schema_present` | Page settings → Schema markup. Neopakuj stejné schema v Custom code. |
| `analytics.measurement_present` | Site settings → Integrations (Apps & Integrations) → Google Analytics → Measurement ID → Save changes → Publish. Nebo GTM v Site settings → Custom code → Head code. |
| `analytics.duplicate_tags` | Nech GA4 jen na jednom místě: Integrations → Google Analytics, nebo Head code, nebo GTM. Po instalaci aplikace Google site tools smaž Measurement ID z integrace. |
| `analytics.cmp_present`, `analytics.consent_default_denied`, `analytics.consent_mode_v2` | Webflow vlastní lištu nemá. Nainstaluj CMP (Consent Pro, Cookiebot, CookieYes) a nastav Consent Mode v2 přes šablonu v GTM. U Consent Pro: šablona „Finsweet Consent Pro - GTM Template“ na triggeru Consent Initialization - All Pages. |
| `webflow.staging_newer_than_production` | Publish → zaškrtni vlastní doménu (nejen `*.webflow.io`) → Publish to selected domains. Ve workflow Enterprise: Publish to production. |
| `webflow.form_to_webflow` | Designer → vyber formulář → Form settings → Send to → Email Notifications → To. Výchozí hodnoty pro celý web: Site settings → Forms. |
| `dev.maintenance_mode` | Celý web: Site settings → General → Website password → Password protection = off → Publish. Stránka: Page settings → Access control → Restrict access = Public. |

## 8. Otázky pro kontrolu s člověkem

1. Kam chodí notifikace z formulářů? Výchozí příjemce je e-mail účtu Webflow, ne klient. Odeslal někdo testovací formulář na produkci?
2. Jsou v Site settings → Publishing → 301 redirects všechny staré URL? Mají jazykové verze vlastní pravidla?
3. Má každá CMS šablona vyplněný vzor SEO title, description a OG image z polí kolekce?
4. Má web placený Site plan na produkční doméně? Bez něj nejde vypnout Staging indexing, 301 ani custom code.
5. Používá web Webflow Analyze nebo Optimize? Pokud ano, je tracking default „Don't track by default“ a napojený na CMP?
6. E-shop: je v integraci Google Analytics zapnuté Ecommerce tracking a prošla testovací objednávka?
7. Localization: jsou všechny jazykové verze publikované a má každý obsah verzi v primárním jazyku?
8. Kdo vlastní Workspace s webem a má klient přístup do Site settings?

## 9. Známé problémy při spuštění

| Problém | Příznak zvenku | Příčina | Jak to audit pozná |
| :-- | :-- | :-- | :-- |
| Staging je v Google | `<slug>.webflow.io/robots.txt` je prázdný | Staging indexing zůstal on, nebo web nemá placený plán | `webflow.staging_robots_disallow` |
| Canonical chybí nebo míří jinam | žádný `rel="canonical"`, nebo host `webflow.io`, `http://`, `//` v cestě | Global canonical tag URL je prázdný nebo chybný | `seo.canonical_present`, `webflow.global_canonical_value` |
| Produkce má starou verzi | jiný CSS hash než staging, chybí kód z Head code | publikace jen na `*.webflow.io` | `webflow.staging_newer_than_production` |
| www i root vrací 200, nebo jiná doména | obě varianty 200, nebo 301 na starou doménu | Make default chybí, nebo nová doména přišla po nastavení default | `seo.www_redirect` |
| Staré URL vrací 404 | 404 na URL z původního webu | chybí 301 mapa. Pravidlo pro existující stránku nefunguje, dokud stránka žije | `seo.redirects_migration` (manual) |
| CMS stránky mají stejný title | duplicitní title a description ve vzorku | šablona kolekce nemá vzor z polí | `seo.title`, `seo.meta_description` |
| Stránka s `noindex` je v sitemapě | URL ze sitemapy má `noindex` | `noindex` přes custom code místo Sitemap indexing | `seo.sitemap_urls_ok` |
| `Disallow: /` po spuštění | `robots.txt` blokuje celý web | pravidlo z vývoje, pole jen vymazané | `seo.robots_blocks_all` |
| Dvojí page_view | 2× `/g/collect` se stejným `tid` | GA4 v integraci i v Head code, nebo integrace + Google site tools | `analytics.duplicate_tags` |
| Formuláře chodí na agenturu | — | výchozí příjemce = e-mail účtu Webflow | `webflow.form_to_webflow` + otázka 1 |
| Sitemap v robots.txt na proxy doméně | `Sitemap:` na jiném hostu | reverse proxy, Webflow píše doménu publikace | `webflow.robots_sitemap_host` |

Zdroje: [D-idx], [D-can], [D-stg], [D-dom], [D-301], [D-ga], [D-gst], [D-form], [D-sm]. Příklad proxy: W1.

## 10. Neověřené a otevřené otázky

1. **Stav chráněné stránky.** Nenašel jsem veřejnou URL s heslem. Nevím, jestli vrací 401, nebo 200 s formulářem. `/401` vrací 200 (W1). Ověřím na testovacím webu s heslem.
2. **Chybějící `meta generator`.** Na W3, W5 a `www.relume.ai` chybí, na W1, W2, W4, W6 je. Příčinu (plán, proxy, nastavení) jsem nenašel. Proto má váhu jen 40.
3. **HTML vestavěné integrace Google Analytics a cesta GTG.** Žádný z ověřených webů integraci nepoužívá. Nevím, z jakého hostu a cesty se načte `gtag.js` a kam jde `/g/collect`. Ověřím na webu s ID v Site settings → Integrations.
4. **Názvy událostí Webflow Ecommerce v GA4.** Nápověda píše jen „viewed product“, „added product to cart“, „purchased product“. Mapování na `view_item`, `add_to_cart`, `purchase` a parametry neznám. Ověřím renderem e-shopu na Webflow.
5. **Slug stagingu po přejmenování.** Nevím, jestli se název CSS souboru změní hned po změně subdomény. Sonda proto ověřuje ID webu v `surrogate-key` a při neshodě vrací `error`.
6. **Rozdílný CSS hash.** Nevyzkoušel jsem web, kde je staging novější než produkce. Sonda `webflow.staging_newer_than_production` je proto jen `warn`.
7. **Host v `<loc>` sitemapy.** Závěr „sitemapa bere host z Global canonical tag URL“ stojí na jednom webu (W1). Dokumentace to neříká.
8. **Consent Pro na W1.** Před souhlasem odešel `www.google.com/ccm/collect` s `gcs=G111`, i když `ics.entries` měl default `denied` pro `CZ`. Příčinu neznám. Na hodnocení `/g/collect` to nemá vliv, GA4 hit odešel až po souhlasu.
9. **Starší CDN domény** `assets.website-files.com`, `assets-global.website-files.com`, `uploads-ssl.webflow.com`. V ověřeném vzorku nejsou. Do detekce je nedávám, dokud je neuvidím na živém webu.
10. **Exportovaný web.** Neověřil jsem, jestli export zachová `data-wf-site` a `data-wf-page`. Pokud ano, detekce najde Webflow i bez Webflow hostingu. Proto rozhoduje hlavička `x-wf-region`.
11. **Cesta k nastavení Analyze.** Přesnou cestu k volbě tracking default v aktuálním UI jsem v nápovědě nenašel.
12. **Výchozí `robots.txt` na produkci.** Nevím, co vrací vlastní doména bez vyplněného pole a bez Traffic control. W5 vrací `User-agent: *`, `Disallow:` a `Content-Signal`, ale nevím, jestli to napsal uživatel.
