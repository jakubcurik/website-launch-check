---
id: webflow
name: Webflow
extends: generic

detect:
  - {type: html, match: '<html[^>]*\bdata-wf-site="[0-9a-f]{24}"', weight: 100}
  - {type: header, name: x-wf-region, match: '.', weight: 60}
  - {type: html, match: 'cdn\.prod\.website-files\.com/[0-9a-f]{24}/', weight: 60}
  - {type: html, match: '<html[^>]*\bdata-wf-page="[0-9a-f]{24}"', weight: 40}
  - {type: header, name: surrogate-key, match: '\b[0-9a-f]{24}\b.*pageId:', weight: 40}
  - {type: html, match: 'd3e54v103j8qbb\.cloudfront\.net/js/jquery-[0-9.]+\.min\.[0-9a-f]+\.js\?site=', weight: 40}
  - {type: meta_generator, match: '^Webflow$', weight: 40}
  - {type: html, match: '/js/webflow\.(?:schunk\.)?[0-9a-f.]+\.js', weight: 30}

addons:
  # Hosting u Webflow. Bez hlavičky jde o exportovaný kód a postupy v Site settings neplatí.
  webflow_hosting:
    - {type: header, name: x-wf-region, match: '.', weight: 100}
  consent_pro:
    - {type: html, match: 'api\.consentpro\.com/v2/cdn/runtime/|fs-consent-element', weight: 100}
  finsweet_cc_v1:
    - {type: html, match: '@finsweet/cookie-consent@1/fs-cc\.js|type="fs-cc"', weight: 100}
  ecommerce:
    # Neověřeno na živém e-shopu. Třídy w-commerce-* používá Webflow Ecommerce.
    - {type: html, match: '\bw-commerce-commerce', weight: 50}

markers:
  password:
    - 'action="/\.wf_auth"'
    - '<title>Protected page'

consent:
  accept_selectors:
    - '[fs-consent-element="allow"]'
    - '[fs-cc="allow"]'

variables:
  # ID webu a slug stagingu z názvu CSS souboru: …/<id>/css/<slug>(.webflow).shared.<hash>.min.css
  wf_site_id: {from: html, regex: '<html[^>]*\bdata-wf-site="([0-9a-f]{24})"'}
  wf_slug: {from: html, regex: 'cdn\.prod\.website-files\.com/[0-9a-f]{24}/css/([a-z0-9-]+?)(?:\.webflow)?\.(?:shared|[0-9a-f]{24})\.'}
  wf_css_hash: {from: html, regex: 'cdn\.prod\.website-files\.com/[0-9a-f]{24}/css/[a-z0-9.-]+?\.shared\.([0-9a-f]+)\.min\.css'}

crawl:
  exclude:
    - '/\.wf_auth'
    - '^https?://[^/]+/(?:401|404)/?$'
    - '/checkout/?$'
    - '/order-confirmation'

overrides:
  dev.status_404:
    note: 'Testuj náhodnou URL, ne /404 ani /401. Utility stránky /404 a /401 vrací 200.'
  dev.maintenance_mode:
    note: 'Webflow nemá režim údržby. Web skrývá heslo: hledej formulář action="/.wf_auth" na home.'
  dev.redirect_chain_home:
    note: 'U Localization je 302 z home na locale očekávaná. Webflow ji nejde vypnout.'
  dev.staging_leak:
    expect: {forbid_regex: 'https?://[a-z0-9-]+\.webflow\.io'}
    note: 'Staging je vždy *.webflow.io.'
  dev.security_headers:
    note: 'HSTS a X-Content-Type-Options nastavuje hosting Webflow. Uživatel je nemění.'
  seo.robots_present:
    expect: {status: 200, empty_body: warn}
    note: 'Webflow vrací 200 i bez obsahu. Prázdné tělo je warn, ne fail.'
  seo.robots_blocks_all:
    note: 'robots.txt nejde smazat, jen přepsat. Blokace je nejspíš pravidlo z vývoje.'
  seo.robots_sitemap_ref:
    note: 'Řádek chybí, když je zapnuté Remove sitemap.xml from robots.txt.'
  seo.sitemap_present:
    severity: critical
    expect: {urls: [/sitemap.xml]}
    note: 'Webflow jinou cestu nepoužívá.'
  seo.sitemap_urls_ok:
    note: 'URL s noindex v sitemapě = noindex z custom code. Přepínač Sitemap indexing by stránku ze sitemapy vyřadil.'
  seo.sitemap_host_match:
    note: 'Chybný host v <loc> znamená chybný Global canonical tag URL.'
  seo.meta_noindex:
    note: 'Hlavičku x-robots-tag: noindex na robots.txt ignoruj. Webflow ji posílá vždy.'
  seo.www_redirect:
    expect: {status: 301, target: default_domain}
    note: 'Webflow přesměruje 301 na default doménu sám, když je nastavená.'
  seo.trailing_slash:
    severity: nice
    expect: {from: '/<slug>/', status: 301, to: '/<slug>'}
    note: 'Webflow lomítko na konci odstraní sám.'
  seo.canonical_present:
    severity: critical
    note: 'Bez Global canonical tag URL Webflow canonical vůbec nevloží.'
  seo.canonical_host_match:
    expect: {forbid_regex: 'https?://[^/]+//'}
    note: 'Canonical home bez koncového lomítka je v pořádku. Lomítko v nastavení vytvoří // v cestě.'
  seo.hreflang_valid:
    method: static
    note: 'Čti i xhtml:link v /sitemap.xml. Hreflang může být jen v sitemapě.'
  seo.schema_present:
    severity: nice
    when: {type: web}
    note: 'Webflow JSON-LD negeneruje, je to ruční práce.'
  analytics.ga4_hit_sent:
    note: 'Hledej cestu /g/collect na jakémkoli hostu. Integrace jde přes Google tag gateway.'
  analytics.duplicate_tags:
    note: 'Typická příčina je integrace + Head code, nebo integrace + Google site tools.'
  analytics.consent_mode_v2:
    method: rendered
    note: 'Čti dataLayer i google_tag_data.ics.entries. Consent Pro nastaví default přes GTM šablonu mimo dataLayer.'
  analytics.consent_default_denied:
    note: 'Default může být jen v ics.entries s regionem CZ.'
  eshop.datalayer_ecommerce:
    note: 'Webflow Ecommerce posílá události přes GA integraci, ne do dataLayer. Názvy událostí v GA4 nejsou ověřené.'

fixes:
  seo.canonical_present: 'Site settings → SEO → Global canonical tag URL = https://<default doména> bez lomítka na konci → Save → Publish.'
  seo.canonical_host_match: 'Site settings → SEO → Global canonical tag URL. U jedné stránky: Page settings → SEO settings → Page canonical URL. Potom Publish.'
  seo.robots_blocks_all: 'Site settings → SEO → Indexing → pole robots.txt. Přepiš na User-agent: * a Disallow: → Save → Publish. Smazání pole nestačí.'
  seo.robots_sitemap_ref: 'Site settings → SEO → Indexing → Remove sitemap.xml from robots.txt = Off. Za reverse proxy On a do robots.txt dopiš Sitemap: https://<doména>/sitemap.xml.'
  seo.sitemap_present: 'Site settings → SEO → Sitemap → Auto-generate sitemap = Yes → Save changes → Publish.'
  seo.sitemap_urls_ok: 'Stránka: Page settings → SEO settings → Sitemap indexing = off. CMS položka: Item details → Sitemap Indexing = off. Potom Publish.'
  seo.meta_noindex: 'Page settings → SEO settings → Sitemap indexing = on. Zkontroluj noindex v Page settings → Custom code a v Site settings → Custom code.'
  seo.www_redirect: 'Site settings → Publishing → Production → Make default u správné domény → Publish. Potom uprav Global canonical tag URL.'
  seo.sitemap_host_match: 'Site settings → Publishing → Production → Make default u správné domény → Publish. Potom uprav Global canonical tag URL.'
  seo.redirects_migration: 'Site settings → Publishing → 301 redirects → Old path, Redirect to path → Add redirect path → Publish. Hromadně přes import CSV. Jazykové verze potřebují vlastní pravidla.'
  seo.hreflang_valid: 'Localize panel → SEO → automatické generování hreflang. Ve vlastní sitemapě dopiš hreflang ručně.'
  seo.title: 'Statická stránka: Page settings → SEO settings. CMS: šablona kolekce → Page settings → SEO settings, vzor z polí kolekce.'
  seo.meta_description: 'Statická stránka: Page settings → SEO settings. CMS: šablona kolekce → Page settings → SEO settings, vzor z polí kolekce.'
  seo.og_tags: 'Page settings → Open Graph settings. U CMS šablony vyber pole typu Image pro OG obrázek.'
  seo.schema_present: 'Page settings → Schema markup. Neopakuj stejné schema v Custom code.'
  analytics.measurement_present: 'Site settings → Integrations (Apps & Integrations) → Google Analytics → Measurement ID → Save changes → Publish. Nebo GTM v Site settings → Custom code → Head code.'
  analytics.duplicate_tags: 'Nech GA4 jen na jednom místě: Integrations → Google Analytics, nebo Head code, nebo GTM. Po instalaci aplikace Google site tools smaž Measurement ID z integrace.'
  analytics.cmp_present: 'Webflow vlastní lištu nemá. Nainstaluj CMP (Consent Pro, Cookiebot, CookieYes) a nastav Consent Mode v2 přes šablonu v GTM.'
  analytics.consent_default_denied: 'Nastav Consent Mode v2 přes šablonu CMP v GTM. U Consent Pro: šablona „Finsweet Consent Pro - GTM Template“ na triggeru Consent Initialization - All Pages.'
  analytics.consent_mode_v2: 'Nastav Consent Mode v2 přes šablonu CMP v GTM. U Consent Pro: šablona „Finsweet Consent Pro - GTM Template“ na triggeru Consent Initialization - All Pages.'
  dev.maintenance_mode: 'Celý web: Site settings → General → Website password → Password protection = off → Publish. Stránka: Page settings → Access control → Restrict access = Public.'

probes:
  - id: webflow.staging_robots_disallow
    role: seo
    url: 'https://{wf_slug}.webflow.io/robots.txt'
    expect_status: 200
    expect_regex: '(?m)^Disallow:\s*/\s*$'
    expect_header: {surrogate-key: '{wf_site_id}'}
    severity: critical
    launch: true
    when: {stage: production}
    msg: 'Staging {wf_slug}.webflow.io jde indexovat. Vyhledávače najdou kopii webu na webflow.io.'
    fix: 'Site settings → SEO → Indexing → Staging indexing = off → Save → Publish. Vyžaduje Site plan nebo placený Workspace.'

  - id: webflow.staging_canonical
    role: seo
    url: 'https://{wf_slug}.webflow.io/'
    expect_regex: '<link[^>]+rel="canonical"[^>]+href="https://{host}|<link[^>]+href="https://{host}[^"]*"[^>]+rel="canonical"'
    severity: optimal
    when: {stage: production}
    msg: 'Staging nemá canonical na produkci. Global canonical tag URL je prázdný nebo chybný.'
    fix: 'Site settings → SEO → Global canonical tag URL = https://<default doména> bez lomítka na konci → Save → Publish.'

  - id: webflow.global_canonical_value
    role: seo
    url: /
    expect_regex: '<link[^>]+rel="canonical"[^>]+href="https://{host}|<link[^>]+href="https://{host}[^"]*"[^>]+rel="canonical"'
    forbid_regex: 'rel="canonical"[^>]+href="https?://[^/"]+//|href="https?://[^/"]+//[^"]*"[^>]+rel="canonical"|rel="canonical"[^>]+href="[^"]*webflow\.io'
    severity: critical
    launch: true
    msg: 'Global canonical tag URL je chybný. Musí být https://{host} bez lomítka na konci.'
    fix: 'Site settings → SEO → Global canonical tag URL = https://<default doména> bez lomítka na konci → Save → Publish.'

  - id: webflow.staging_newer_than_production
    role: dev
    url: 'https://{wf_slug}.webflow.io/'
    expect_regex: '\.shared\.{wf_css_hash}\.min\.css'
    severity: optimal
    when: {stage: production}
    msg: 'Staging má jiný CSS než produkce. Poslední publikování nejspíš šlo jen na staging.'
    fix: 'Publish → zaškrtni vlastní doménu (nejen *.webflow.io) → Publish to selected domains. Ve workflow Enterprise: Publish to production.'

  - id: webflow.robots_sitemap_host
    role: seo
    url: /robots.txt
    forbid_regex: '(?mi)^Sitemap:\s*https?://(?!{host}/)[^\s]+'
    severity: optimal
    msg: 'robots.txt odkazuje na sitemapu na jiném hostu: {match}.'
    fix: 'Za reverse proxy zapni Site settings → SEO → Indexing → Remove sitemap.xml from robots.txt a dopiš vlastní řádek Sitemap: https://<doména>/sitemap.xml.'

  - id: webflow.wf_domain_staging
    role: dev
    url: /
    forbid_regex: '<html[^>]*\bdata-wf-domain="[^"]*\.webflow\.io"'
    severity: critical
    when: {stage: production}
    msg: 'Produkce je publikovaná na doméně webflow.io: {match}.'
    fix: 'Publish → zaškrtni vlastní doménu → Publish to selected domains.'

  - id: webflow.wf_domain_proxy
    role: dev
    url: /
    forbid_regex: '<html[^>]*\bdata-wf-domain="(?!{host}")[^"]+"'
    severity: info
    msg: 'Webflow publikuje na jinou doménu ({match}). Web běží přes reverse proxy. Postupy v Site settings platí jen částečně.'

  - id: webflow.form_to_webflow
    role: pm
    url: /
    forbid_regex: '<form\b(?![^>]*\baction=)[^>]*\bdata-wf-element-id='
    severity: optimal
    msg: 'Formulář posílá data do Webflow. Ověř, kam chodí notifikace.'
    fix: 'Designer → vyber formulář → Form settings → Send to → Email Notifications → To. Výchozí hodnoty pro celý web: Site settings → Forms.'
---
## Otázky pro kontrolu s člověkem

1. Kam chodí notifikace z formulářů? Výchozí příjemce je e-mail účtu Webflow, ne klient. Odeslal někdo testovací formulář na produkci?
2. Jsou v Site settings → Publishing → 301 redirects všechny staré URL? Mají jazykové verze vlastní pravidla?
3. Má každá CMS šablona vzor SEO title, description a OG image z polí kolekce?
4. Má web placený Site plan na produkční doméně? Bez něj nejde vypnout Staging indexing, 301 ani custom code.
5. Používá web Webflow Analyze nebo Optimize? Pokud ano, je tracking default „Don't track by default“ a napojený na CMP?
6. E-shop: Je v integraci Google Analytics zapnuté Ecommerce tracking a prošla testovací objednávka?
7. Localization: Jsou všechny jazykové verze publikované?
8. Kdo vlastní Workspace s webem a má klient přístup do Site settings?

## Známé problémy při spuštění

- **Staging v Googlu.** `<slug>.webflow.io/robots.txt` je prázdný. Staging indexing zůstal zapnutý, nebo web nemá placený plán. Kontrola `webflow.staging_robots_disallow`.
- **Canonical chybí nebo míří jinam.** Global canonical tag URL je prázdný nebo chybný. Kontroly `seo.canonical_present`, `webflow.global_canonical_value`.
- **Produkce má starou verzi.** Publikace šla jen na `*.webflow.io`. Kontrola `webflow.staging_newer_than_production`.
- **www i root vrací 200.** Chybí Make default, nebo doména přibyla po nastavení default.
- **Staré URL vrací 404.** Chybí 301 mapa. Pravidlo pro existující stránku nefunguje, dokud stránka žije.
- **Duplicitní title u CMS stránek.** Šablona kolekce nemá vzor z polí.
- **Dvojí page_view.** GA4 v integraci i v Head code, nebo integrace + Google site tools.
- **Formuláře chodí na agenturu.** Výchozí příjemce je e-mail účtu Webflow. Kontrola `webflow.form_to_webflow`.

## Poznámky k vyhodnocení

- Sondy na stagingu potřebují proměnnou `wf_slug` z názvu CSS. Bez ní dostanou `skip`. Polož pak otázku na adresu stagingu.
- `webflow.staging_robots_disallow` ověřuje i hlavičku `surrogate-key` se stejným ID webu (`wf_site_id`). Neshoda znamená, že slug patří jinému webu. Hodnoť jako `error`, ne `fail`.
- `webflow.staging_newer_than_production` hodnoť jako `warn`. Rozdílný hash CSS nebyl na živém webu vyzkoušený.
- `webflow.staging_canonical` je `critical`, když zároveň selže `webflow.staging_robots_disallow`.
- Doplněk `webflow_hosting` chybí u exportovaného kódu. Postupy v Site settings pak neplatí.
- Stav stránky chráněné heslem není ověřený. Přímý přístup na `/401` vrací 200.
- Consent Pro: před souhlasem může odejít `google.com/ccm/collect` s `gcs=G111`. Rozhoduje hit `/g/collect`.
