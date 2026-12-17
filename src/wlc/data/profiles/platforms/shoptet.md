---
id: shoptet
name: Shoptet
extends: generic

detect:
  - {type: html, match: 'cdn\.myshoptet\.com/prj/dist/', weight: 70}
  - {type: header, name: x-cache-pagetype, match: '.', weight: 60}
  - {type: html, match: 'dataLayer\.push\(\{''shoptet''\s*:', weight: 60}
  - {type: html, match: '<meta name="web_author" content="Shoptet\.cz">', weight: 50}
  - {type: html, match: 'shoptet\.config\.[a-zA-Z]+ = ', weight: 40}
  - {type: probe, url: /robots.txt, status: 200, match: 'Disallow: /\*:wysiwyg', weight: 40}
  - {type: html, match: 'class="siteCookies', weight: 30}
  - {type: header, name: x-cache-fix, match: '^YES$', weight: 20}

markers:
  password:
    - 'projectAccessPassword'
    - '/action/ProjectAccessPage/Authorize/'

consent:
  accept_selectors:
    - '[data-testid="buttonCookiesAccept"]'
    - '.js-cookiesConsentSubmit[value="all"]'

variables:
  # ID e-shopu z objektu shoptet v dataLayer. Z něj vznikne původní adresa <projectId>.myshoptet.com.
  projectId: {from: html, regex: '"projectId":\s*(\d+)'}

crawl:
  exclude:
    - '/action/'
    - '/admin/'
    - '/export/'
    - '/kosik/'
    - '/vyhledavani/'
    - '/ochrana-pristupu/'
    - ':wysiwyg'
    - ':diskuse'
    - '[?&]pv\d+='
    - '[?&](?:dd|order|priceMin|priceMax)='
  facet_params: [order, dd, priceMin, priceMax, stock]

overrides:
  dev.home_status:
    note: 'Po přesměrování zkontroluj, že výsledná URL není /ochrana-pristupu/. E-shop chráněný heslem projde jako 200 přes 302.'
  dev.maintenance_mode:
    note: 'Shoptet nemá stránku údržby. Hledej ochranu heslem (sonda shoptet.password_protection).'
  dev.staging_leak:
    expect: {forbid_regex: 'https?://[0-9]+\.myshoptet\.com', allow_regex: 'cdn\.myshoptet\.com/usr/'}
    note: 'CDN Shoptetu je produkční. Doplňky partnerů leží na cdn.myshoptet.com/usr/<partner>.myshoptet.com/.'
  dev.security_headers:
    note: 'Shoptet HSTS neposílá. Chybějící HSTS není chyba dodavatele.'
  seo.robots_blocks_all:
    note: 'Výchozí text nikdy neblokuje. Blokace je vždy vlastní text na konci souboru.'
  seo.sitemap_present:
    expect: {urls: [/sitemap.xml], accept: [urlset, sitemapindex]}
    note: 'Sitemapa je jeden urlset, nebo index s /sitemaps/sitemapN.xml.gz. Obě varianty jsou výchozí. Cache trvá 4 hodiny.'
  seo.www_redirect:
    expect: {from: root, status: 301, to: 'www.'}
    note: 'Hlavní doména musí mít www nebo subdoménu. Kořenová doména přesměruje 301, jen když její A záznamy míří na Shoptet.'
  seo.trailing_slash:
    expect: {from: '/<url>', status: 301, to: '/<url>/'}
  seo.h1_single:
    note: '<h1 class="sr-only"> na home je platná H1, ne chyba.'
  seo.canonical_present:
    note: 'Stránkování /strana-N/ a řazení ?order= nemají canonical záměrně. Vynech je ze vzorku.'
  seo.schema_present:
    method: static
    expect: {format: microdata}
    note: 'Shoptet generuje microdata (itemtype="https://schema.org/..."), ne JSON-LD.'
  eshop.product_schema:
    expect: {format: microdata, types: [Product, Offer]}
  analytics.ga4_in_html:
    note: 'Nativní GA4 = gtag/js?id=G- a "groups":"GA4". GA4 jen v GTM v HTML není.'
  analytics.ua_legacy:
    expect: {forbid_regex: 'UA-\d+-\d+'}
    note: 'Nehlásit "send_to": "UA" ani route.ua = "UA". Jsou to interní skupiny Shoptetu.'
  analytics.duplicate_tags:
    note: 'Nejčastější příčina je nativní GA4 + stejné G- ID v GTM.'
  analytics.cmp_present:
    expect: {dom: '.js-siteCookies, [data-testid="cookiesPopup"]'}
  analytics.consent_default_denied:
    expect: {gcs: G100}
    note: 'Nativní default je denied s wait_for_update 500. GTM se načte dřív než consent default, proto čti gcs prvního hitu.'
  analytics.consent_mode_v2:
    note: 'Nativní propojení Google má všechny 4 klíče. Fail znamená vlastní gtag nebo GTM bez v2.'
  eshop.datalayer_ecommerce:
    method: rendered
    expect: {ga4_hits: [view_item, add_to_cart]}
    note: 'Nativní GA4 posílá události přes gtag. Hledej /g/collect s en=view_item na produktu a en=add_to_cart po přidání do košíku. dataLayer má jen objekt shoptet.'
  eshop.cz_conversions:
    note: 'Načtení c.seznam.cz/js/rc.js před souhlasem je výchozí. Chyba je až retargetingový nebo konverzní požadavek před souhlasem.'
  eshop.feeds:
    method: probe
    expect: {url: /heureka/export/products.xml, expect_regex: '<SHOPITEM>'}
    note: 'Feed v generování vrací 200 s textem místo XML. Stav 200 nestačí.'
  eshop.test_order:
    note: 'GA4 purchase má value bez DPH, statistiky Shoptetu s DPH. Rozdíl není chyba.'

fixes:
  dev.https_enforced: 'Nastavení → Administrace → Zabezpečení obchodu → záložka HTTPS certifikát → volba Přesměrování z HTTP na HTTPS.'
  dev.tls_valid: 'Smaž záznam CAA, nebo do něj povol vydavatele certifikátu Shoptetu. Potom počkej 20 minut.'
  seo.www_redirect: 'U registrátora nasměruj A záznamy kořenové domény na Shoptet. Jinak DNS a doména → záložka Přesměrování domén → Přidat.'
  seo.robots_blocks_all: 'Vzhled a obsah → Editor → HTML kód → sekce Robots.txt: smaž Disallow: /.'
  seo.meta_description: 'Globálně Marketing → Základní SEO → Meta Tagy. U položky záložka Pokročilé.'
  seo.title: 'Globálně Marketing → Základní SEO → Meta Tagy. U položky záložka Pokročilé.'
  seo.redirects_migration: 'Marketing → Základní SEO → Přesměrování adres (URL). Import CSV se středníkem: fromUrl;toUrl;automatic, relativní URL s lomítkem na konci. Při importu produktů zapni Aktivovat přesměrování u změněných URL adres na nové.'
  seo.gsc_verified: 'Sitemapu najdeš v Propojení → Google → záložka Search Console. Do GSC odešli https://www.<doména>/sitemap.xml.'
  analytics.duplicate_tags: 'Nech GA4 jen na jednom místě: Propojení → Google → Analytics, nebo GA4 značku v GTM. Druhé místo odstraň.'
  analytics.cmp_present: 'Vzhled a obsah → Cookies → záložka Nastavení → Zobrazit lištu.'
  analytics.consent_default_denied: 'Vlastní měřicí kódy přesuň do GTM. U značek zapni Požadovat další souhlas ke spuštění značky s ad_storage nebo analytics_storage.'
  eshop.cz_conversions: 'Sklik: Propojení → Seznam → záložka Sklik. Zboží: záložka Seznam Nákupy. Heureka: Propojení → Heureka. Vlastní kódy stejných služeb v GTM a v sekci Dokončená objednávka smaž.'
  eshop.feeds: 'Propojení → XML feedy. Jazyk a zemi vyber přes Filtr. Změna se ve feedu projeví do 2 hodin.'
  eshop.test_order: 'Testovací objednávku stornuj. Shoptet Premium: Propojení → Google → záložka Ads → sekce Stornované objednávky.'

probes:
  - id: shoptet.password_protection
    role: dev
    url: /
    follow_redirects: true
    forbid_regex: 'projectAccessPassword|/action/ProjectAccessPage/Authorize/'
    severity: critical
    launch: true
    msg: 'E-shop je zamčený heslem. Návštěvníci ani roboti se na něj nedostanou.'
    fix: 'Nastavení → Administrace → Zabezpečení obchodu → záložka Zabezpečení vstupu heslem: vypni ochranu.'

  - id: shoptet.myshoptet_redirect
    role: seo
    url: 'https://{projectId}.myshoptet.com/'
    follow_redirects: false
    expect_status: 301
    expect_header: {location: '^https://{host}/'}
    severity: critical
    launch: true
    when: {stage: production}
    msg: 'Původní adresa {projectId}.myshoptet.com vrací {status}. E-shop běží na dvou adresách.'
    fix: 'Prodejní kanály → Online obchody → DNS a doména → Připojit doménu. Průvodce dokonči tlačítkem Dokončit.'

  - id: shoptet.native_ga4_with_gtm
    role: analytics
    url: /
    forbid_regex: '(?s)\A(?=.*?"groups":"GA4")(?=.*?GTM-[A-Z0-9]+)'
    severity: optimal
    msg: 'Měří nativní GA4 i GTM. Ověř, že GTM neobsahuje stejné G- ID.'
    fix: 'Nech GA4 jen na jednom místě: Propojení → Google → Analytics, nebo GA4 značku v GTM.'

  - id: shoptet.heureka_feed_url
    role: eshop
    url: /heureka/export/products.xml
    max_bytes: 262144
    expect_regex: '<URL>https://{host}/'
    forbid_regex: 'myshoptet\.com/|File is already being generated'
    severity: optimal
    when: {type: eshop}
    msg: 'Heureka feed neobsahuje produkční URL, nebo se ještě generuje.'
    fix: 'Propojení → XML feedy. Změna se ve feedu projeví do 2 hodin.'

  - id: shoptet.robots_custom_block
    role: seo
    url: /robots.txt
    forbid_regex: '(?ms)^Disallow: /\*:wysiwyg[ \t]*$.*?^(?:User-agent|Disallow|Allow|Crawl-delay)[ \t]*:[^\n]*'
    severity: info
    msg: 'robots.txt má vlastní pravidla ze sekce Robots.txt. Content Signals z administrace neplatí.'
    fix: 'Vzhled a obsah → Editor → HTML kód → sekce Robots.txt.'
---
## Otázky pro kontrolu s člověkem

1. Kudy měří GA4: nativně v Propojení → Google → Analytics, v GTM, nebo obojím? Pokud obojím, má GTM jiné G- ID?
2. Obsahuje sekce Dokončená objednávka v HTML kód konverzní kódy? Duplikují nativní Ads, Sklik nebo Heureku?
3. Mají vlastní skripty v sekcích Záhlaví a Zápatí vazbu na souhlas (GTM se souhlasem nebo `data-cookiecategory`)?
4. Přechází e-shop z jiné platformy? Jsou staré URL nahrané v Přesměrování adres (URL)?
5. Má e-shop doplněk Pokročilé SEO se zapnutým Automatickým přesměrováním?
6. Jsou testovací objednávky stornované? Je stornování konverzí v Google Ads nastavené (jen Premium)?
7. Jsou XML feedy chráněné hashem? Mají Heureka, Zboží a Google Merchant Center nové URL feedů?
8. Je GA4 property ve vlastnictví klienta, ne účtu, přes který se propojení v Shoptetu přihlásilo?

## Známé problémy při spuštění

- **E-shop zůstal zamčený.** Home přesměruje na `/ochrana-pristupu/`. Kontrola `shoptet.password_protection`.
- **Dvě adresy e-shopu.** `<projectId>.myshoptet.com` vrací 200. Doména není připojená přes průvodce. Kontrola `shoptet.myshoptet_redirect`.
- **Staré URL vrací 404.** Po migraci chybí 301 v Přesměrování adres (URL). Automatické přesměrování je jen v placeném Pokročilém SEO.
- **Dvojí měření GA4.** Nativní GA4 a GA4 v GTM se stejným ID. Kontroly `analytics.duplicate_tags`, `shoptet.native_ga4_with_gtm`.
- **Dvojí konverze.** Kód v Dokončená objednávka nebo v GTM vedle nativního propojení. Jen ručně, otázka 2.
- **Měření před souhlasem.** Vlastní skript v Záhlaví bez `type="text/plain" data-cookiecategory`.
- **robots.txt blokuje web.** `Disallow: /` za výchozím blokem z vlastní sekce Robots.txt.
- **Feed bez dat.** Feed vrací 200 a text `File is already being generated`. Kontrola `shoptet.heureka_feed_url`.

## Poznámky k vyhodnocení

- `dataLayer` má objekt `shoptet` (`pageType`, `projectId`, `cart`, `order`), ne standardní e-commerce události GA4. Události posílá nativní GA4 přes `gtag()`.
- Do `dataLayer` jdou události `cookie_consent`, `default_consent` a `update_consent`. Po souhlasu Shoptet přepne Sklik retargeting z `consent=0` na `consent=1`.
- Hodnoty v GA4 jsou bez DPH u plátců DPH. Remarketing Ads nese hodnotu s DPH.
- H1 na home je skrytá (`h1.sr-only`). Produkt má viditelnou H1.
- Velká písmena v cestě vrací 404, ne přesměrování.
- `shoptet.robots_custom_block` je jen informace. Vypiš vlastní řádky za blokem `Disallow: /*:wysiwyg`.
- `shoptet.native_ga4_with_gtm` spoj s výsledkem `analytics.duplicate_tags`. Samo o sobě chyba není.
- Hned po připojení domény může sitemapa 4 hodiny obsahovat staré URL. Falešný fail `seo.sitemap_host_match` ověř znovu později.
