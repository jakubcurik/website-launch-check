---
id: wordpress
name: WordPress (včetně WooCommerce)
extends: generic

detect:
  - {type: header, name: link, match: 'rel="https://api\.w\.org/"', weight: 100}
  - {type: probe, url: /wp-json/, status: 200, match: '"namespaces".*"wp/v2"', weight: 100}
  - {type: meta_generator, match: '^WordPress \d', weight: 100}
  - {type: html, match: '["''](?:https?://[^"''/]+)?/wp-content/(?:themes|plugins|uploads)/', weight: 70}
  - {type: probe, url: /xmlrpc.php, status: 405, match: 'XML-RPC server accepts POST requests only', weight: 60}
  - {type: header, name: x-pingback, match: 'xmlrpc\.php', weight: 60}
  - {type: html, match: '<link[^>]+rel=["'']https://api\.w\.org/["'']', weight: 60}
  - {type: header, name: x-redirect-by, match: '^WordPress$', weight: 50}
  - {type: html, match: '/wp-includes/', weight: 40}
  - {type: html, match: '_wpemojiSettings|wp-emoji', weight: 40}
  - {type: html, match: '<body[^>]+class=["''][^"'']*\b(?:wp-theme-|page-id-\d+)', weight: 30}

# Doplňek se zapne při součtu vah 50 a víc.
addons:
  woocommerce:
    - {type: html, match: '\bwoocommerce-no-js\b', weight: 25}
    - {type: html, match: '/wp-content/plugins/woocommerce/', weight: 25}
    - {type: html, match: 'wc-add-to-cart-js|woocommerce_params|wc_add_to_cart_params', weight: 25}
    - {type: probe, url: /wp-json/wc/store/v1, status: 200, weight: 25}
  yoast:
    - {type: html, match: 'This site is optimized with the Yoast SEO|class=["'']yoast-schema-graph', weight: 100}
  rankmath:
    - {type: html, match: 'Rank Math|class=["'']rank-math-schema', weight: 100}
  aioseo:
    - {type: html, match: 'All in One SEO|class=["'']aioseo-schema', weight: 100}
  seopress:
    - {type: html, match: 'SEOPress|/wp-content/plugins/wp-seopress', weight: 50}
  the_seo_framework:
    - {type: html, match: 'The SEO Framework', weight: 100}
  xml_sitemap_generator:
    - {type: probe, url: /sitemap.xml, status: 200, match: 'google-sitemap-generator/sitemap\.xsl', weight: 100}
  elementor:
    - {type: html, match: '/wp-content/plugins/elementor/|\belementor-kit-\d+', weight: 100}
  wpml:
    - {type: meta_generator, match: 'WPML ver:', weight: 100}
    - {type: html, match: '/wp-content/plugins/sitepress-multilingual-cms/', weight: 50}
  polylang:
    - {type: html, match: '/wp-content/plugins/polylang/', weight: 50}
  mioweb:
    - {type: header, name: x-powered-by, match: 'Mioweb', weight: 100}
    - {type: html, match: '\bwp-theme-mioweb', weight: 100}
  gtm4wp:
    - {type: html, match: 'Google Tag Manager for WordPress by gtm4wp\.com', weight: 100}
  site_kit:
    - {type: meta_generator, match: 'Site Kit by Google', weight: 100}
    - {type: html, match: 'snippet added by Site Kit', weight: 100}
  wc_google_analytics:
    - {type: html, match: 'woocommerce-google-analytics-integration', weight: 100}
  complianz:
    - {type: html, match: '/wp-content/plugins/complianz-gdpr/|cmplz-cookiebanner', weight: 100}
  cookieyes:
    - {type: html, match: 'cdn-cookieyes\.com|/wp-content/plugins/cookie-law-info/', weight: 100}
  cookie_notice:
    - {type: html, match: '/wp-content/plugins/cookie-notice/|id=["'']cookie-notice["'']', weight: 100}
  moove_gdpr:
    - {type: html, match: '/wp-content/plugins/gdpr-cookie-compliance/|moove-gdpr', weight: 100}
  real_cookie_banner:
    - {type: html, match: '/wp-content/plugins/real-cookie-banner/', weight: 100}
  borlabs:
    - {type: html, match: '/wp-content/plugins/borlabs-cookie/|BorlabsCookieBox|brlbs-', weight: 100}
  wp_rocket:
    - {type: html, match: 'This website is like a Rocket', weight: 100}
  wp_super_cache:
    - {type: header, name: x-wp-super-cache, match: '.', weight: 100}
  w3_total_cache:
    - {type: header, name: x-powered-by, match: 'W3 Total Cache', weight: 100}

staging_patterns:
  - '\.wpcomstaging\.com$'
  - '\.instawp\.xyz$'

markers:
  maintenance:
    - 'Web je dočasně nedostupný kvůli plánované údržbě'
    - 'Briefly unavailable for scheduled maintenance'
  coming_soon:
    - '<meta\s+name=["'']woo-coming-soon-page["'']'
    - '<body[^>]+class=["''][^"'']*\belementor-maintenance-mode\b'

consent:
  accept_selectors:
    - '.cmplz-btn.cmplz-accept'
    - '.cmplz-cookiebanner .cmplz-accept'
    - '[data-cky-tag="accept-button"]'
    - '.cky-btn-accept'
    - '#cn-accept-cookie'
    - '.moove-gdpr-infobar-allow-all'
    - '.brlbs-btn-accept-all'
    - 'a[data-cookie-accept-all]'
    - 'div[consent-skip-blocker="1"] a[role="button"][id]'

variables:
  # Slug košíku z wc_add_to_cart_params ("cart_url":"https:\/\/example.cz\/kosik\/").
  wc_cart_slug: {from: html, regex: '"cart_url":"[^"]*\\?/([a-z0-9-]+)\\?/"'}

crawl:
  exclude:
    - '[?&]add-to-cart='
    - '[?&]remove_item='
    - '[?&]replytocom='
    - '[?&]s='
    - '/wp-admin/'
    - '/wp-login\.php'
    - '/wp-json/'
    - '/xmlrpc\.php'
    - '/feed/?$'
    - '/(?:kosik|pokladna|muj-ucet|cart|checkout|my-account)/'
  facet_params: [orderby, min_price, max_price, rating_filter, paged, replytocom]

overrides:
  seo.robots_blocks_all:
    note: 'WordPress od 5.3 při zákazu indexace nepíše Disallow: / do robots.txt. Prošlá kontrola neznamená otevřený web. Výsledek čti spolu s wp.discourage_search.'
  seo.meta_noindex:
    expect: {meta_regex: '<meta\s+name=["'']robots["'']\s+content=["'']([^"'']*)["'']'}
    note: 'Jádro píše meta robots v jednoduchých uvozovkách.'
  seo.sitemap_present:
    expect: {urls: [robots.txt, /sitemap_index.xml, /sitemap.xml, /sitemaps.xml, /wp-sitemap.xml], empty_urlset: fail}
    note: 'Každý SEO plugin má jinou URL. Sitemapa s prázdným <urlset> je fail.'
  seo.robots_sitemap_ref:
    expect: {each_sitemap_line_status: 200}
    note: 'Jádro řádek Sitemap: vynechá při zákazu indexace. Pokud chybí všechny řádky a web nemá SEO plugin, hodnoť jako critical.'
  seo.trailing_slash:
    note: 'WordPress přesměruje 301 podle struktury trvalých odkazů. Dvě odpovědi 200 znamenají vlastní pravidlo nebo plugin.'
  seo.canonical_present:
    note: 'Bez SEO pluginu chybí canonical na archivech a výpisu blogu. Oprava je nainstalovat SEO plugin.'
  seo.hreflang_valid:
    note: 'WPML a Polylang. Jazyk je v cestě /en/ nebo v parametru ?lang=en.'
  seo.schema_present:
    note: 'SEO plugin vypíše jeden blok @graph. Typy hledej uvnitř grafu.'
  dev.maintenance_mode:
    expect: {forbid_regex: 'woo-coming-soon-page|elementor-maintenance-mode|Web je dočasně nedostupný kvůli plánované údržbě'}
    note: 'Režimy „Coming soon“ (WooCommerce, Elementor, SeedProd) vrací 200. Hledej značky v HTML.'
  dev.staging_leak:
    expect: {extra_hosts: ['*.kinsta.cloud', '*.wpengine.com', '*.wpenginepowered.com', '*.wpcomstaging.com', '*.instawp.xyz', '*.ddev.site', '*.local', localhost], foreign_uploads: '/wp-content/uploads/'}
    note: 'Search-replace po migraci často vynechá část URL. Hledej i /wp-content/uploads/ z jiného hostu.'
  dev.status_404:
    note: 'Soft 404 (přesměrování na home) způsobuje plugin. Jádro vrací 404.'
  analytics.duplicate_tags:
    note: 'Hledej kombinace Site Kit + GTM, Google Analytics for WooCommerce + GTM, kód v šabloně + plugin.'
  analytics.consent_default_denied:
    note: 'Render musí běžet z IP v EHP. Site Kit a Google Analytics for WooCommerce posílají default jen pro regiony EHP.'
  eshop.datalayer_ecommerce:
    expect: {events: [view_item, add_to_cart]}
    note: 'GTM4WP posílá standardní názvy GA4. Google Analytics for WooCommerce posílá stejné názvy přes gtag, ale select_content místo select_item.'
  eshop.product_schema:
    note: 'WooCommerce generuje Product samo. Chybějící Product znamená, že ho odstranilo téma nebo plugin.'

fixes:
  seo.meta_noindex: 'Nastavení → Zobrazování → Dostupnost pro vyhledávače → odškrtni „Zakázat prohledávání a indexování obsahu webu“ → Uložit změny. Potom vymaž cache pluginu a CDN.'
  seo.robots_blocks_all: 'Pokud robots.txt nemá řádky Disallow: /wp-admin/ a Allow: /wp-admin/admin-ajax.php, je to fyzický soubor ze stagingu. Smaž robots.txt z kořene webu přes FTP nebo správce souborů. U Yoastu uprav soubor v Yoast SEO → Nástroje → File editor.'
  seo.sitemap_present: 'Yoast: Yoast SEO → Nastavení → Vlastnosti webu → XML sitemapa. Rank Math: Rank Math SEO → Nastavení mapy stránek. Druhý plugin se sitemapou deaktivuj v Pluginy → Přehled pluginů.'
  seo.robots_sitemap_ref: 'Řádek Sitemap: doplní SEO plugin sám. Pokud odkazuje na 404, oprav fyzický robots.txt, nebo ho smaž.'
  seo.www_redirect: 'Nastavení → Obecné → „Instalace WordPressu (URL)“ a „Úvodní stránka webu (URL)“. Obě hodnoty musí mít https:// a produkční host.'
  seo.canonical_host_match: 'Nastavení → Obecné → „Instalace WordPressu (URL)“ a „Úvodní stránka webu (URL)“. Obě hodnoty musí mít https:// a produkční host.'
  seo.trailing_slash: 'Nastavení → Trvalé odkazy → Struktura trvalých odkazů → „Název příspěvku“ → Uložit změny.'
  dev.maintenance_mode: 'WooCommerce → Nastavení → Viditelnost webu → „Živě“. Elementor: Elementor → Tools → Maintenance Mode → Disabled. SeedProd a LightStart: vypni režim v nastavení pluginu. Při 503 s textem o plánované údržbě smaž soubor .maintenance v kořeni webu.'
  dev.staging_leak: 'Spusť search-replace staré domény na novou: wp search-replace ''https://staging.example'' ''https://example.cz'' --all-tables, nebo plugin Better Search Replace. Potom vymaž cache.'
  analytics.duplicate_tags: 'Nech jeden zdroj GA4. Pokud web měří přes GTM, vypni v Site Kitu vkládání značky Analytics a vypni Google Analytics for WooCommerce.'
  analytics.consent_mode_v2: 'Complianz: Complianz → Průvodce → Statistiky, zapni Consent Mode. Site Kit: Site Kit → Settings → Admin Settings → Consent Mode.'

probes:
  - id: wp.discourage_search
    role: seo
    url: /
    forbid_regex: '<meta\s+name=["'']robots["'']\s+content=["'']noindex,\s*nofollow["'']'
    severity: critical
    launch: true
    msg: 'Web má zapnuté „Zakázat prohledávání a indexování obsahu webu“. Všechny stránky mají noindex, nofollow.'
    fix: 'Nastavení → Zobrazování → Dostupnost pro vyhledávače → odškrtni „Zakázat prohledávání a indexování obsahu webu“ → Uložit změny. Potom vymaž cache pluginu a CDN.'

  - id: wp.core_sitemap_off
    role: seo
    url: /wp-sitemap.xml
    expect_status: 200
    severity: optimal
    msg: 'Jádrová sitemapa vrací {status}. Pokud web nemá SEO plugin, nejčastější příčina je zakázaná indexace.'
    fix: 'Nastavení → Zobrazování → Dostupnost pro vyhledávače → odškrtni „Zakázat prohledávání a indexování obsahu webu“ → Uložit změny.'

  - id: wp.sitemap_duplicate
    role: seo
    url: /wp-sitemap.xml
    forbid_regex: '<urlset[^>]*>\s*</urlset>'
    severity: optimal
    msg: 'Web má prázdnou /wp-sitemap.xml vedle sitemapy pluginu. Vypni jádrovou sitemapu.'
    fix: 'Druhý plugin se sitemapou (XML Sitemap Generator) deaktivuj v Pluginy → Přehled pluginů. V SEO pluginu nech zapnutou jen jeho sitemapu.'

  - id: wp.search_noindex
    role: seo
    url: /?s=launchcheck
    expect_regex: '<meta\s+name=["'']robots["''][^>]*noindex'
    severity: optimal
    msg: 'Stránka vyhledávání nemá noindex. SEO plugin přepsal výchozí chování jádra.'
    fix: 'Yoast: Yoast SEO → Nastavení → Typy obsahu. AIOSEO: Search Appearance → Archives. Robots pro vyhledávání nastav na noindex.'

  - id: wp.logged_in_cache
    role: dev
    url: /
    forbid_regex: 'id=["'']wpadminbar["'']|<body[^>]*class=["''][^"'']*\blogged-in\b'
    severity: critical
    launch: true
    msg: 'Anonymní návštěvník dostal stránku přihlášeného uživatele. Cache uložila stránku s admin lištou.'
    fix: 'Vymaž celou cache v cache pluginu (WP Rocket, W3 Total Cache, WP Super Cache, LiteSpeed Cache) i na CDN. Zkontroluj, že plugin necacheuje přihlášené uživatele.'

  - id: wp.php_errors
    role: dev
    url: /
    forbid_regex: '<b>(?:Warning|Notice|Deprecated|Fatal error)</b>:'
    severity: optimal
    msg: 'Stránka vypisuje chyby PHP: {match}. Na produkci je zapnuté WP_DEBUG_DISPLAY.'
    fix: 'Ve wp-config.php nastav define( ''WP_DEBUG_DISPLAY'', false ); a @ini_set( ''display_errors'', 0 );.'

  - id: wp.mixed_content
    role: dev
    url: /
    forbid_regex: '(?:src|href)=["'']http://{host}/'
    severity: optimal
    msg: 'HTML odkazuje na http:// verzi webu. Search-replace po migraci vynechal část URL.'
    fix: 'Spusť wp search-replace ''http://{host}'' ''https://{host}'' --all-tables, nebo plugin Better Search Replace. Potom vymaž cache.'

  - id: wp.plain_permalinks
    role: seo
    url: /
    forbid_regex: 'href=["'']https?://{host}/\?(?:p|page_id)=\d+'
    severity: optimal
    msg: 'Web používá základní trvalé odkazy (?p=, ?page_id=).'
    fix: 'Nastavení → Trvalé odkazy → Struktura trvalých odkazů → „Název příspěvku“ → Uložit změny.'

  - id: wp.xmlrpc_open
    role: dev
    url: /xmlrpc.php
    forbid_regex: 'XML-RPC server accepts POST requests only'
    severity: nice
    msg: 'XML-RPC je zapnuté. Pokud ho web nepotřebuje (Jetpack, mobilní aplikace), zablokuj ho.'
    fix: 'Zablokuj /xmlrpc.php v bezpečnostním pluginu (Wordfence, Solid Security) nebo pravidlem webového serveru. S Jetpackem ho nech zapnuté.'

  - id: wp.readme_exposed
    role: dev
    url: /readme.html
    expect_status: [403, 404]
    severity: nice
    msg: 'Soubor readme.html je veřejný a prozrazuje WordPress.'
    fix: 'Smaž readme.html a license.txt z kořene. Aktualizace jádra je vrátí, proto je lepší pravidlo webového serveru.'

  - id: wp.user_enum
    role: dev
    url: /wp-json/wp/v2/users
    forbid_regex: '"slug"\s*:'
    severity: nice
    msg: 'REST API vypisuje uživatelská jména.'
    fix: 'V bezpečnostním pluginu omez REST API /wp/v2/users na přihlášené uživatele.'

  - id: woo.coming_soon
    role: dev
    url: /
    forbid_regex: 'woo-coming-soon-page'
    severity: critical
    launch: true
    when: {addon: woocommerce}
    msg: 'WooCommerce je v režimu Již brzy. Návštěvník vidí místo obchodu oznámení.'
    fix: 'WooCommerce → Nastavení → Viditelnost webu → „Živě“.'

  - id: woo.cart_noindex
    role: seo
    url: '/{wc_cart_slug}/'
    expect_regex: '<meta\s+name=["'']robots["''][^>]*noindex'
    severity: optimal
    when: {addon: woocommerce}
    msg: 'Košík {url} nemá noindex. Plugin nebo téma odstranilo filtr WooCommerce.'
    fix: 'WooCommerce → Nastavení → Pokročilý → Nastavení stránky: ověř „Stránka košíku“, „Stránka pokladny“ a „Stránka Můj účet“. WooCommerce pak noindex přidá samo.'

  - id: woo.store_api
    role: dev
    url: /wp-json/wc/store/v1
    expect_status: 200
    severity: nice
    when: {addon: woocommerce}
    msg: 'Store API vrací {status}. Bloky Košík a Pokladna ho potřebují.'
---
## Otázky pro kontrolu s člověkem

1. Byl web na stagingu se zapnutým „Zakázat prohledávání a indexování obsahu webu“? Kdo ho po přenosu vypnul?
2. Proběhl po migraci search-replace staré domény v celé databázi, včetně serializovaných dat buildera?
3. Který plugin nebo šablona vkládá GA4 a GTM? Je to jen jeden zdroj?
4. Kterou sitemapu jste odeslali do Search Console? Je to sitemapa aktivního SEO pluginu?
5. Má web cache plugin nebo CDN? Vymazali jste cache po spuštění?
6. E-shop: Který plugin posílá ecommerce data (GTM4WP, Google Analytics for WooCommerce, jiný)? Prošla testovací objednávka s událostí `purchase`?
7. E-shop: Který plugin generuje feedy pro Heureku, Zboží a Google? Jaké mají URL?
8. Má web automatické aktualizace a zálohy? Kdo je za ně po spuštění odpovědný?

## Známé problémy při spuštění

- **Zakázaná indexace ze stagingu.** Všechny stránky mají `noindex, nofollow`, `robots.txt` je v pořádku a `/wp-sitemap.xml` vrací 404. Volba je v databázi a přenese se s ní. Kontroly: `wp.discourage_search`, `wp.core_sitemap_off`.
- **Fyzický `robots.txt` ze stagingu.** Soubor má `Disallow: /` a chybí řádky jádra. Fyzický soubor má přednost před virtuálním.
- **Staging URL v obsahu.** Search-replace vynechal tabulky, serializovaná data nebo nastavení buildera. Kontroly: `dev.staging_leak`, `wp.mixed_content`.
- **Cache vrací přihlášenou nebo starou verzi.** Kontrola `wp.logged_in_cache`. Značky cache: komentář `This website is like a Rocket`, hlavička `X-WP-Super-Cache`, `X-Powered-By: W3 Total Cache`.
- **Dvě sitemapy nebo prázdná sitemapa.** Jádrová sitemapa a sitemapa pluginu běží zároveň. Kontroly: `wp.sitemap_duplicate`, `seo.robots_sitemap_ref`.
- **Obchod v režimu „Již brzy“.** Home vrací 200 s `<meta name='woo-coming-soon-page'>`. Kontrola `woo.coming_soon`.
- **Dvojí měření GA4.** Site Kit nebo Google Analytics for WooCommerce vedle GTM s GA4 tagem.
- **Vyhledávání a autoři v indexu.** SEO plugin přepsal výchozí `noindex`. `?author=1` přesměruje na `/author/<login>/`.

## Poznámky k vyhodnocení

- Doplňky (`addons`) určují, kde hledat sitemapu, canonical a měření. Yoast a Rank Math mají `/sitemap_index.xml`, AIOSEO a XML Sitemap Generator `/sitemap.xml`, SEOPress `/sitemaps.xml`, jádro `/wp-sitemap.xml`.
- `wp.core_sitemap_off` má smysl jen bez SEO pluginu. Když web má Yoast, Rank Math nebo AIOSEO, výsledek ignoruj.
- `wp.sitemap_duplicate` hodnoť jen u webu se SEO pluginem nebo XML Sitemap Generatorem.
- `woo.cart_noindex` potřebuje proměnnou `wc_cart_slug`. Bez ní zkus ručně `/kosik/` nebo `/cart/`.
- `wp.php_errors` běží jen na home. Chyby PHP ve vzorku hledej i ve výsledcích procházení.
- Mioweb je český builder na WordPressu. Audit ho vede jako `wordpress` a v reportu ho uvede jako builder.
- Site Kit a Google Analytics for WooCommerce posílají `consent default` jen pro EHP. Render z IP mimo EHP uvidí `gcs=G111` před souhlasem.
- WooCommerce Order Attribution zapisuje cookies `sbjs_*`. Před souhlasem je zapiš jen jako informaci.
- Real Cookie Banner, Borlabs a CookieScript mají neověřené selektory. Při neúspěchu použij hledání podle textu a ověř klik na screenshotu.
