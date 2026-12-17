# Specifikace platformy: WordPress (včetně WooCommerce)

Stav: návrh, 2026-12-17. ID profilu: `wordpress`. WooCommerce není samostatná platforma. Je to příznak `woocommerce: true` uvnitř profilu `wordpress` a typ webu `eshop`.

Zdroje:

- Jádro WordPressu: větev `trunk` repozitáře `github.com/WordPress/wordpress-develop`, staženo 2026-12-17. Odkaz `core:soubor:řádek` znamená `https://github.com/WordPress/wordpress-develop/blob/trunk/src/<soubor>#L<řádek>`.
- WooCommerce: větev `trunk` repozitáře `github.com/woocommerce/woocommerce`, cesty od `plugins/woocommerce/`. Odkaz `wc:soubor:řádek`.
- Pluginy: stabilní verze z `https://downloads.wordpress.org/plugin/<slug>.latest-stable.zip` ze dne 2026-12-17. Odkaz `plugin <slug> <verze>:soubor:řádek`.
- České popisky administrace: překlady z `translate.wordpress.org`, projekty `wp/dev/admin/cs`, `wp/dev/cs` a `wp-plugins/<slug>/stable/cs`.
- Ověřené weby, staženo 2026-12-17 přes `curl` (home, hlavičky, `robots.txt`, sitemapa, sondy z části 6):

| Zkratka | URL | Co web ukazuje |
| :-- | :-- | :-- |
| W1 | `https://rostecky.cz/` (dříve `mladypodnikatel.cz`) | AIOSEO Pro, WP Rocket, Sucuri, CookieYes + CookieScript |
| W2 | `https://www.lukaspitra.cz/` | Yoast SEO, skrytá přihlašovací stránka |
| W3 | `https://www.smartemailing.cz/` | Rank Math Pro, WPML, Elementor, WP Super Cache |
| W4 | `https://vedos.cz/` (dříve `wedos.cz`) | Rank Math, GTM4WP, Astra |
| W5 | `https://www.mioweb.cz/` | Mioweb (český builder na WordPressu), XML Sitemap Generator |
| W6 | `https://www.kavalier.cz/` | WooCommerce, WPML, Yoast SEO Premium, Complianz Premium |
| W7 | `https://mamavkuchyni.cz/` | WooCommerce, XML Sitemap Generator, otevřený `readme.html` |

## 1. Rozpoznání platformy

Nejspolehlivější signál je hlavička `Link` s `rel="https://api.w.org/"` a sonda `/wp-json/`. Meta generator s WordPressem neměl ani jeden ze 7 ověřených webů, protože ho pluginy často odstraní.

| Typ | Vzor | Váha | Jde vypnout | Důkaz |
| :-- | :-- | :-- | :-- | :-- |
| `header` | `Link` odpovídá `rel="https://api\.w\.org/"` | 100 | ano, pluginem | core:wp-includes/rest-api.php:1205 (`rest_output_link_header`). Je na W2, W4, W5, W6. |
| `probe` | `/wp-json/` vrátí 200, JSON obsahuje `"namespaces"` a `"wp/v2"` | 100 | ano, vrací 401/403 | W1, W2, W3, W5, W6 vrací 200. W7 vrací 401. |
| `html` | regex `/wp-content/(themes\|plugins\|uploads)/` | 70 | těžko | 7 ze 7 webů |
| `probe` | `/xmlrpc.php` vrátí 405 a tělo `XML-RPC server accepts POST requests only.` | 60 | ano, často 403/404 | core:wp-includes/IXR/class-IXR-server.php:41–47. W1, W2, W3 vrací 403. W5 vrací 404. |
| `header` | `X-Pingback` obsahuje `xmlrpc.php` | 60 | ano | core:wp-includes/class-wp.php:543–545. Jen u příspěvků s povolenými pingy. W7 |
| `html` | `<link rel="https://api.w.org/"` | 60 | ano | core:wp-includes/default-filters.php (`rest_output_link_wp_head`). W3, W4, W6 |
| `header` | `X-Redirect-By: WordPress` | 50 | ne | Jen u přesměrování z `redirect_canonical`. W5 (`mioweb.cz` → `www.mioweb.cz`), W7 |
| `html` | `/wp-includes/` | 40 | ano, minifikací | 6 ze 7 webů |
| `html` | `_wpemojiSettings` nebo `wp-emoji` | 40 | ano | core:wp-includes/default-filters.php:364. 5 ze 7 webů |
| `html` | třída `<body>` obsahuje `wp-theme-` nebo `page-id-\d+` | 30 | ne | 5 ze 7 webů má `wp-theme-`. 6 ze 7 má `page-id-` (W2 ho nemá). |
| `meta_generator` | `^WordPress \d` | 100 | ano, často chybí | core:wp-includes/general-template.php:5560–5566. 0 ze 7 webů |

**WooCommerce** se pozná podle těchto signálů. Stačí dva z nich.

| Typ | Vzor | Důkaz |
| :-- | :-- | :-- |
| `html` | třída `<body>` obsahuje `woocommerce-no-js` | W6, W7. JavaScript ji po načtení změní na `woocommerce-js`. |
| `html` | `/wp-content/plugins/woocommerce/` | W6 (13×), W7 |
| `html` | `wc-add-to-cart-js`, `woocommerce_params`, `wc_add_to_cart_params` | W6 |
| `probe` | `/wp-json/wc/store/v1` vrátí 200 | W6 vrací 200. Weby bez WooCommerce (W2, W3, W5) vrací 404. |
| `probe` | `/wp-json/` obsahuje jmenný prostor `wc/store` | W6 |

**Mioweb** je český page builder postavený na WordPressu. Má hlavičku `X-Powered-By: Mioweb` a třídu `wp-theme-mioweb3` (W5). Audit ho vede jako `wordpress` a v reportu uvede Mioweb jako builder.

**SEO plugin** profil rozpozná, protože určuje sitemapu, canonical a meta robots:

| Plugin | Značka v HTML | Jmenný prostor v `/wp-json/` | Sitemapa | Důkaz |
| :-- | :-- | :-- | :-- | :-- |
| Yoast SEO | komentář `This site is optimized with the Yoast SEO`, `<script … class="yoast-schema-graph">` | `yoast/v1` | `/sitemap_index.xml` | W2, W6 |
| Rank Math | komentář `Optimalizace pro vyhledávače podle Rank Math` (česky), třída `rank-math-schema` nebo `rank-math-schema-pro` | `rankmath/v1` | `/sitemap_index.xml` | W3, W4 |
| AIOSEO | komentář `All in One SEO`, `meta generator` `All in One SEO`, třída `aioseo-schema` | `aioseo/v1` | `/sitemap.xml` | W1 |
| SEOPress | neověřeno | neověřeno | `/sitemaps.xml` | plugin wp-seopress 10.5.1:inc/functions/options-robots-txt.php:36 |
| The SEO Framework | řetězec `The SEO Framework` | neověřeno | `/sitemap.xml` | plugin autodescription 5.2.3 |
| XML Sitemap Generator for Google | XSL `plugins/google-sitemap-generator/sitemap.xsl` v sitemapě | – | `/sitemap.xml` | W5, W7 |
| žádný | – | – | `/wp-sitemap.xml` (jádro od WP 5.5) | core:wp-includes/sitemaps/class-wp-sitemaps.php:136 |

Rozlišení od podobných platforem: Shoptet ani Webflow nemají cesty `/wp-content/` a `/wp-json/`. Pozor na web, který po migraci z WordPressu načítá obrázky ze staré WordPress domény. Signál `html` s `/wp-content/` se proto počítá jen pro URL na stejném hostu.

## 2. Indexace a URL

Přepínač „neindexovat“ od WordPressu 5.3 nezapisuje `Disallow: /` do `robots.txt`. Web se zapnutým přepínačem proto projde obecnou kontrolou `seo.robots_blocks_all`, i když je pro vyhledávače zavřený.

### Přepínač „neindexovat“ (`blog_public = 0`)

Česká administrace: **Nastavení → Zobrazování → Dostupnost pro vyhledávače**, zaškrtávátko „Zakázat prohledávání a indexování obsahu webu“. Na Nástěnce v boxu „Aktuální přehled“ se potom ukáže „Přístup pro vyhledávače zakázán“. Zdroj: překlady `msgid "Reading"`, `"Search engine visibility"`, `"Discourage search engines from indexing this site"`, `"Search engines discouraged"` (core:wp-admin/options-reading.php:49, core:wp-admin/includes/dashboard.php:408). Zadání uvádí „Viditelnost pro vyhledávače“. Tak se popisek v češtině nejmenuje.

Co přepínač zvenku udělá:

| Místo | `blog_public = 1` | `blog_public = 0` | Důkaz |
| :-- | :-- | :-- | :-- |
| meta robots na každé stránce | `max-image-preview:large` | `<meta name='robots' content='noindex, nofollow' />` | core:wp-includes/robots-template.php:68–72, 140–150, 190–195 |
| `robots.txt` | `Disallow: /wp-admin/`, `Allow: /wp-admin/admin-ajax.php`, řádek `Sitemap:` | stejné řádky bez `Sitemap:`, **bez** `Disallow: /` | core:wp-includes/functions.php:1849–1883, core:wp-includes/sitemaps/class-wp-sitemaps.php:283–287 |
| `/wp-sitemap.xml` | 200 | 404 | core:wp-includes/sitemaps/class-wp-sitemaps.php:88–104, 180–183 |

Meta tag z jádra používá jednoduché uvozovky. Regex pro meta robots proto musí přijmout `'` i `"`: `<meta\s+name=["']robots["']\s+content=["']([^"']*)["']`.

Přepínač je uložený v databázi (tabulka `wp_options`). Po přenosu databáze ze stagingu, kde byl zapnutý, platí i na produkci.

### `robots.txt`

WordPress generuje `robots.txt` virtuálně, pokud v kořeni webu neleží soubor `robots.txt`. Fyzický soubor má přednost, protože ho webový server vrátí dřív, než se spustí WordPress. Výchozí obsah jádra:

```
User-agent: *
Disallow: /wp-admin/
Allow: /wp-admin/admin-ajax.php

Sitemap: https://example.cz/wp-sitemap.xml
```

Ověřeno na W1, W5, W7. SEO pluginy obsah mění. Yoast přidá blok `# START YOAST BLOCK` (W6). Rank Math nahradí celý obsah (W3 má `Disallow: /?s=`). WooCommerce přidá `Disallow` pro `/wp-content/uploads/wc-logs/`, `/woocommerce_transient_files/`, `/woocommerce_uploads/`, `/*?add-to-cart=` a `/*?*add-to-cart=` (wc:includes/class-woocommerce.php:1350–1373, W6 má první tři řádky).

### Meta robots a `X-Robots-Tag`

Jádro od WordPressu 5.7 skládá meta robots přes filtr `wp_robots` (core:wp-includes/robots-template.php:20–49). Výchozí filtry (core:wp-includes/default-filters.php:277–280):

- `wp_robots_noindex`: `noindex, nofollow` při `blog_public = 0`
- `wp_robots_noindex_search`: `noindex, follow` na stránce vyhledávání (`?s=`)
- `wp_robots_noindex_embeds`: `noindex` na embed stránkách
- `wp_robots_max_image_preview_large`: `max-image-preview:large` na veřejném webu

WooCommerce přidá `noindex, follow` na stránky Košík, Pokladna a Můj účet a vyřadí je z jádrové sitemapy (wc:src/Internal/SearchEngineVisibility.php:40–42, 84). Ověřeno na W6: `/cart/` má `<meta name='robots' content='noindex, follow' />`.

SEO plugin filtr `wp_robots` přebírá. Na W1 (AIOSEO) nemá stránka `/?s=test` `noindex`, ačkoli jádro ho přidává. W2 (Yoast), W3 (Rank Math), W5 a W7 `noindex` na vyhledávání mají.

### Sitemapa

Jádro má sitemapu od WordPressu 5.5 na `/wp-sitemap.xml`. Podsitemapy mají tvar `/wp-sitemap-<provider>-<typ>-<n>.xml` (core:wp-includes/sitemaps/class-wp-sitemaps.php:136–148). Obsahuje příspěvky, stránky, veřejné typy obsahu, taxonomie a autory. URL `/sitemap.xml` jádro přesměruje na `/wp-sitemap.xml` (tamtéž, řádky 263–268).

SEO plugin jádrovou sitemapu vypne a `/wp-sitemap.xml` přesměruje. W2 a W6 (Yoast) přesměrují 301 na `/sitemap_index.xml`. W3 (Rank Math) přesměruje 301 na home. W1 (AIOSEO) vrací 302.

Dvě nalezené chyby:

- W5: `/wp-sitemap.xml` vrací 200, ale je to prázdný `<urlset></urlset>` z pluginu XML Sitemap Generator. Skutečná sitemapa je `/sitemap.xml`.
- W7: `robots.txt` uvádí `Sitemap: https://mamavkuchyni.cz/wp-sitemap.xml`, ale ta URL vrací 404. Druhý řádek `Sitemap:` vede na funkční `/sitemap.xml`.

### Canonical, hreflang a jazyk

Jádro vypíše canonical jen na jednotlivých příspěvcích a stránkách (`rel_canonical` končí, když `! is_singular()`, core:wp-includes/link-template.php:4148–4151). Archivy, výpis blogu a vyhledávání bez SEO pluginu canonical nemají. SEO plugin canonical doplní na všechny typy stránek (W2, W6).

Vícejazyčné weby používají WPML nebo Polylang. WPML vypíše `hreflang` pro každý jazyk a `x-default` (W3, W6). WPML má `meta generator` `WPML ver:` (W6). Atribut `<html lang>` jádro bere z nastavení „Jazyk webu“ (Nastavení → Obecné). Má tvar `cs-CZ` (W6).

### Přesměrování

Jádro dělá přesměrování přes `redirect_canonical` s hlavičkou `X-Redirect-By: WordPress`:

- host podle „Úvodní stránka webu (URL)“: `https://mioweb.cz/` → 301 `https://www.mioweb.cz/` (W5)
- lomítko na konci podle struktury trvalých odkazů: `/podminky-ochrany-osobnich-udaju` → 301 `/podminky-ochrany-osobnich-udaju/` (W2)
- `?author=1` → 301 `/author/<uživatelské jméno>/` (W5, W7, core:wp-includes/canonical.php:333–345)

Přesměrování z HTTP na HTTPS dělá většinou webový server, ne WordPress. W5 vrací 301 bez hlavičky `X-Redirect-By`.

Nová instalace zapne strukturu `/%year%/%monthnum%/%day%/%postname%/` („Datum a název“), pokud server umí přepisovat URL. Jinak zůstane „Základní“ s URL `?p=123` (core:wp-admin/includes/upgrade.php:498–517).

Stránky příloh (`?attachment_id=`) jsou od WordPressu 6.4 na nových instalacích vypnuté a přesměrují na soubor. Web aktualizovaný ze starší verze je má zapnuté (core:wp-admin/includes/upgrade.php:2373–2375, core:wp-includes/canonical.php:564).

### Stránka 404 a režim údržby

Neexistující URL vrací 404 (W5: `/neexistuje-xyz-123/` → 404). Režimy údržby vrací různé stavy. Pro kontrolu `dev.maintenance_mode` je to podstatné:

| Zdroj | HTTP stav | Značka v HTML | Důkaz |
| :-- | :-- | :-- | :-- |
| jádro při aktualizaci (soubor `.maintenance`) | 503, `Retry-After: 600` | „Web je dočasně nedostupný kvůli plánované údržbě. Zkuste to prosím za chvíli znovu.“ | core:wp-includes/load.php:412–426 |
| WooCommerce „Již brzy“ | **200**, `Cache-Control: max-age=60` | `<meta name='woo-coming-soon-page' content='yes'>` | wc:src/Internal/ComingSoon/ComingSoonRequestHandler.php:93, 196 |
| Elementor „Coming Soon“ | **200** | třída `<body>` `elementor-maintenance-mode` | plugin elementor 4.4.3:includes/maintenance-mode.php:88, 150–154 |
| Elementor „Maintenance“ | 503, `Retry-After: 600` | stejná třída | tamtéž |
| SeedProd (`coming-soon`) údržba | 503, `Retry-After: 86400` | – | plugin coming-soon 6.20.14:app/render-csp-mm.php:281–289 |
| SeedProd „Coming Soon“ | 200 | neověřeno | tamtéž, 503 posílá jen při `enable_maintenance_mode` |
| LightStart (`wp-maintenance-mode`) | 503 (filtr ho může změnit) | – | plugin wp-maintenance-mode 2.6.27:includes/classes/wp-maintenance-mode.php:768–782 |

Režimy „Coming soon“ vracejí 200. Kontrola podle stavu je proto nepozná a audit musí hledat značku v HTML.

## 3. Měření a souhlas

WordPress nemá vestavěné měření ani lištu se souhlasem. Všechno přidávají pluginy, téma nebo ručně vložený kód. Profil proto rozpozná konkrétní plugin a podle něj vyhodnotí měření i souhlas.

### Vložení GA4 a GTM

| Způsob | Značka v HTML | Důkaz |
| :-- | :-- | :-- |
| GTM4WP (Google Tag Manager for WordPress) | komentář `<!-- Google Tag Manager for WordPress by gtm4wp.com -->`, proměnná `dataLayer_content` | W4, plugin duracelltomi-google-tag-manager 2.1.2 |
| Site Kit by Google | `<meta name="generator" content="Site Kit by Google …">`, komentáře `… snippet added by Site Kit`, skript `google_gtagjs-js` | plugin google-site-kit 1.194.0:includes/Plugin.php:149 |
| Google Analytics for WooCommerce | skripty `woocommerce-google-analytics-integration-*` | plugin woocommerce-google-analytics-integration 2.5.1 |
| téma nebo builder (pole „kód do hlavičky“) | GTM snippet bez komentáře pluginu | W1, W2, W3, W5, W6 mají `GTM-` bez GTM4WP |

Ve vzorku mělo GTM 7 ze 7 webů. GA4 ID přímo v HTML měl jen W5.

GTM4WP standardně posílá do `dataLayer` i jméno autora stránky (`pagePostAuthor`). Na W4 je v něm login redaktora.

### Lišta se souhlasem

Výchozí seznam lišt v `render_check.py` už obsahuje Cookiebot, CookieYes a Complianz. Profil WordPressu přidá pluginy, které se na českých WordPress webech objevují:

| Plugin | Selektor „přijmout vše“ | Cookie se souhlasem | Důkaz |
| :-- | :-- | :-- | :-- |
| Complianz | `.cmplz-btn.cmplz-accept` | `cmplz_statistics`, `cmplz_marketing`, `cmplz_banner-status` | W6 (HTML), plugin complianz-gdpr 7.5.9 |
| CookieYes (`cookie-law-info`) | `.cky-btn-accept` nebo `[data-cky-tag="accept-button"]` | `cookieyes-consent` | plugin cookie-law-info 3.6.0, W1 |
| Cookie Notice | `#cn-accept-cookie` | `cookie_notice_accepted` | plugin cookie-notice 3.1.24 |
| GDPR Cookie Compliance (Moove) | `.moove-gdpr-infobar-allow-all` | `moove_gdpr_popup` | plugin gdpr-cookie-compliance 5.3.2 |
| Real Cookie Banner | neověřeno | neověřeno | plugin real-cookie-banner 5.5.0 vykresluje lištu Reactem |
| Borlabs Cookie | neověřeno | neověřeno | plugin není na wordpress.org |
| CookieScript (SaaS) | neověřeno | neověřeno | W1 načítá `cdn.cookie-script.com` |

Pokud selektor z tabulky nenajde tlačítko, render zkusí tlačítko podle textu: `getByRole('button', { name: /přijmout vše|povolit vše|souhlasím|accept all/i })`.

### Consent Mode v2

| Zdroj | Co pošle | Pozor | Důkaz |
| :-- | :-- | :-- | :-- |
| Complianz | `consent default` se 7 klíči včetně `ad_user_data` a `ad_personalization`, potom `dataLayer.push({event: 'default_consent'})` a `consent update` | – | W6, HTML home řádky 1398–1410 |
| Site Kit (volba Consent Mode zapnutá) | `consent default` se 7 klíči `denied`, `wait_for_update: 500`, parametr `region` | výchozí `denied` platí jen pro regiony ze seznamu | plugin google-site-kit 1.194.0:includes/Core/Consent_Mode/Consent_Mode.php:218–258 |
| Google Analytics for WooCommerce | `consent default` se 4 klíči `denied`, `wait_for_update: 500`, `region` se zeměmi EHP včetně `CZ` | stejně | plugin woocommerce-google-analytics-integration 2.5.1:includes/class-wc-google-gtag-js.php:249, 681–700 |
| GTM4WP | volitelný modul „Google Consent Mode v2“ pošle `default` pro CMP bez certifikace | – | readme pluginu, řádek 143 |
| CookieYes, Cookie Notice, Moove | kód obsahuje `ad_user_data` | jestli je volba zapnutá, ukáže jen render | zdrojové kódy pluginů |

Site Kit a Google Analytics for WooCommerce posílají `consent default` jen pro zadané regiony. Render spuštěný mimo EHP (například na serveru v USA) uvidí `gcs=G111` před souhlasem a nahlásí chybu, která na českém návštěvníkovi nenastane.

WordPress má rozhraní WP Consent API. Site Kit, CookieYes, Cookie Notice a Moove ho podporují. Real Cookie Banner ho v kódu nemá. WooCommerce Order Attribution čte souhlas přes WP Consent API a ukládá zdroj návštěvy do cookies Sourcebuster `sbjs_*` (wc:src/Internal/Orders/OrderAttributionController.php:8, 119, 292–300).

### dataLayer pro e-shop

| Plugin | Události | Odchylka od GA4 | Důkaz |
| :-- | :-- | :-- | :-- |
| GTM4WP | `view_item_list`, `select_item`, `view_item`, `add_to_cart`, `remove_from_cart`, `view_cart`, `begin_checkout`, `add_shipping_info`, `add_payment_info`, `purchase` | žádná. Před každou událostí maže objekt `ecommerce`. | plugin duracelltomi-google-tag-manager 2.1.2, `src/` a `build/` |
| Google Analytics for WooCommerce | `view_item_list`, `select_content`, `view_item`, `add_to_cart`, `remove_from_cart`, `view_cart`, `begin_checkout`, `add_shipping_info`, `add_payment_info`, `purchase` | `select_content` místo `select_item`. Posílá přes `gtag`, ne do GTM. | plugin woocommerce-google-analytics-integration 2.5.1 |

Sklik, Heureka a Zboží jádro WordPressu ani WooCommerce neřeší. Na českých e-shopech je řeší pluginy, například Toret (W6 má `toret-toolkit`). Jejich značky jsem neověřil.

## 4. Strukturovaná data a sociální sítě

Jádro WordPressu JSON-LD ani OG tagy nevypisuje. Dělá to SEO plugin, který vypíše jeden blok `@graph` se třídou podle pluginu: `yoast-schema-graph` (W2, W6), `rank-math-schema-pro` (W3), `aioseo-schema` (W1). Typický obsah grafu: `WebSite` se `SearchAction`, `WebPage`, `BreadcrumbList`, `Organization` nebo `Person` (W6).

WooCommerce vypíše vlastní JSON-LD `Product` s `Offer` nebo `AggregateOffer`, `UnitPriceSpecification` a `Organization` jako prodejcem (wc:includes/class-wc-structured-data.php:249–583). Yoast WooCommerce SEO a Rank Math ho můžou sloučit do svého grafu. Jestli se tak stane, rozhoduje konfigurace.

Web bez SEO pluginu nemá OG tagy ani JSON-LD. Tak to vypadá na W5 (Mioweb má vlastní JSON-LD bez třídy).

## 5. Úpravy obecných kontrol

| ID | Úprava | Důvod | Důkaz |
| :-- | :-- | :-- | :-- |
| `seo.robots_blocks_all` | `note`: „Prošlá kontrola neznamená, že web je otevřený. Výsledek ber s `wp.discourage_search`.“ | WP ≥ 5.3 při zákazu indexace nepíše `Disallow: /` | core:wp-includes/functions.php:1849–1874 |
| `seo.meta_noindex` | `expect`: regex přijme `'` i `"`. `fix` z části 7. | jádro píše `name='robots'` | core:wp-includes/robots-template.php:49 |
| `seo.sitemap_present` | `expect`: zkus URL v pořadí `robots.txt` → `/sitemap_index.xml` → `/sitemap.xml` → `/sitemaps.xml` → `/wp-sitemap.xml`. Sitemapa s prázdným `<urlset>` je `fail`. | každý SEO plugin má jinou URL. W5 má prázdnou sitemapu na 200. | část 1, W5 |
| `seo.robots_sitemap_ref` | `expect`: každý řádek `Sitemap:` vrací 200. `severity`: `critical`, pokud chybí všechny řádky a web nemá SEO plugin. | jádro řádek vynechá při `blog_public = 0`. W7 odkazuje na 404. | core:wp-includes/sitemaps/class-wp-sitemaps.php:283–287, W7 |
| `seo.trailing_slash` | `note`: WordPress přesměruje 301 podle struktury trvalých odkazů. Dvě odpovědi 200 znamenají vlastní pravidlo nebo plugin. | `redirect_canonical` | W2 |
| `seo.canonical_present` | `note`: bez SEO pluginu chybí canonical na archivech a výpisu blogu. Oprava je nainstalovat SEO plugin. | `rel_canonical` jen pro `is_singular()` | core:wp-includes/link-template.php:4148–4151 |
| `seo.hreflang_valid` | `note`: WPML a Polylang. Jazyk je v cestě `/en/` nebo v parametru `?lang=en`. | W3 používá `?lang=en`, W6 `/en/` | W3, W6 |
| `seo.schema_present` | `note`: graf je v jednom bloku `@graph`. Typy hledej uvnitř grafu. | SEO pluginy | W1, W2, W3, W6 |
| `dev.maintenance_mode` | `expect`: navíc `forbid_regex` `woo-coming-soon-page\|elementor-maintenance-mode` a text údržby jádra | režimy „Coming soon“ vrací 200 | část 2 |
| `dev.staging_leak` | `expect`: navíc hledej hosty `*.kinsta.cloud`, `*.wpengine.com`, `*.wpenginepowered.com`, `*.wpcomstaging.com`, `*.instawp.xyz`, `*.ddev.site`, `*.local`, `localhost` a `/wp-content/uploads/` z jiného hostu | migrace přes search-replace často vynechá část URL | https://kinsta.com/docs/wordpress-hosting/staging-environment/, https://ddev.readthedocs.io/en/stable/users/usage/faq/ |
| `dev.status_404` | `note`: soft 404 (přesměrování na home) způsobuje plugin, jádro vrací 404 | – | W5 |
| `analytics.duplicate_tags` | `note`: hledej kombinace Site Kit + GTM, Google Analytics for WooCommerce + GTM, kód v šabloně + plugin | každý z nich vkládá GA4 samostatně | část 3 |
| `analytics.consent_default_denied` | `note`: render musí běžet z IP v EHP. Site Kit a Google Analytics for WooCommerce posílají `default` jen pro EHP. | parametr `region` | část 3 |
| `eshop.datalayer_ecommerce` | `expect`: GTM4WP `view_item`, `add_to_cart`. Google Analytics for WooCommerce stejné názvy přes `gtag`, ale `select_content` místo `select_item`. | část 3 | část 3 |
| `eshop.product_schema` | `note`: WooCommerce generuje `Product` samo. Chybějící `Product` znamená, že ho odstranilo téma nebo plugin. | wc:includes/class-wc-structured-data.php:249–275 | – |

## 6. Kontroly navíc

URL jsou relativní k home. `{host}` je výsledný host home. Regexy se vyhodnocují na těle odpovědi bez rozlišení velikosti písmen.

| ID | Role | URL | Očekávání | Závažnost | Text nálezu | Důkaz |
| :-- | :-- | :-- | :-- | :-- | :-- | :-- |
| `wp.discourage_search` | seo | `/` | `forbid_regex` `<meta\s+name=["']robots["']\s+content=["']noindex,\s*nofollow["']` | 🔴 critical | „Web má zapnuté Zakázat prohledávání a indexování obsahu webu. Všechny stránky mají noindex, nofollow.“ | core:wp-includes/robots-template.php:68–72, 140–150 |
| `wp.core_sitemap_off` | seo | `/wp-sitemap.xml` | Pokud web nemá SEO plugin ani jinou sitemapu: `expect_status` 200 | 🔴 critical | „Jádrová sitemapa vrací {status}. Nejčastější příčina je zakázaná indexace.“ | core:wp-includes/sitemaps/class-wp-sitemaps.php:180–183 |
| `wp.sitemap_duplicate` | seo | `/wp-sitemap.xml` | Pokud existuje sitemapa pluginu: `expect_status` 301, 302 nebo 404. Při 200 `forbid_regex` `<urlset[^>]*>\s*</urlset>`. | 🟡 optimal | „Web má dvě sitemapy, nebo prázdnou `/wp-sitemap.xml`. Vypni jádrovou sitemapu.“ | W5, W7 |
| `wp.search_noindex` | seo | `/?s=launchcheck` | `expect_regex` `<meta\s+name=["']robots["'][^>]*noindex` | 🟡 optimal | „Stránka vyhledávání nemá noindex. SEO plugin přepsal výchozí chování jádra.“ | core:wp-includes/robots-template.php:116–123, W1 |
| `wp.logged_in_cache` | dev | `/` | `forbid_regex` `id=["']wpadminbar["']\|<body[^>]*class=["'][^"']*\blogged-in\b` | 🔴 critical | „Anonymní návštěvník dostal stránku přihlášeného uživatele. Cache uložila stránku s admin lištou.“ | core:wp-includes/post-template.php:802, core:wp-includes/admin-bar.php:1417, readme GTM4WP („Cache-safe data layer“) |
| `wp.php_errors` | dev | `/` a vzorek | `forbid_regex` `<b>(Warning\|Notice\|Deprecated\|Fatal error)</b>:` | 🟡 optimal | „Stránka vypisuje chyby PHP. Na produkci je zapnuté `WP_DEBUG_DISPLAY`.“ | https://developer.wordpress.org/advanced-administration/debug/debug-wordpress/ |
| `wp.mixed_content` | dev | `/` | `forbid_regex` `(src\|href)=["']http://{host}/` | 🟡 optimal | „HTML odkazuje na `http://` verzi webu. Search-replace po migraci vynechal část URL.“ | https://developer.wordpress.org/advanced-administration/upgrade/migrating/ |
| `wp.plain_permalinks` | seo | `/` | `forbid_regex` `href=["']https?://{host}/\?(p\|page_id)=\d+` | 🟡 optimal | „Web používá základní trvalé odkazy (`?p=`, `?page_id=`).“ | core:wp-admin/includes/upgrade.php:498–517 |
| `wp.xmlrpc_open` | dev | `/xmlrpc.php` | `forbid_regex` `XML-RPC server accepts POST requests only` | 🔵 nice | „XML-RPC je zapnuté. Pokud ho web nepotřebuje (Jetpack, mobilní aplikace), zablokuj ho.“ | core:wp-includes/IXR/class-IXR-server.php:41–47 |
| `wp.readme_exposed` | dev | `/readme.html` | `expect_status` 403 nebo 404 | 🔵 nice | „Soubor `readme.html` je veřejný a prozrazuje WordPress.“ | W5, W6, W7 vrací 200 |
| `wp.user_enum` | dev | `/wp-json/wp/v2/users` | `forbid_regex` `"slug"\s*:` | 🔵 nice | „REST API vypisuje uživatelská jména.“ | W2, W3, W4, W6 vrací 401, W1 403 |
| `woo.coming_soon` | dev | `/` a `/obchod/` | `forbid_regex` `woo-coming-soon-page`. `when: woocommerce` | 🔴 critical | „WooCommerce je v režimu Již brzy. Návštěvník vidí místo obchodu oznámení.“ | wc:src/Internal/ComingSoon/ComingSoonRequestHandler.php:196 |
| `woo.cart_noindex` | seo | URL z `wc_add_to_cart_params.cart_url` v HTML, jinak `/kosik/` | `expect_regex` `<meta\s+name=["']robots["'][^>]*noindex`. `when: woocommerce` | 🟡 optimal | „Košík nemá noindex. Plugin nebo téma odstranilo filtr WooCommerce.“ | wc:src/Internal/SearchEngineVisibility.php:40–42, W6 |
| `woo.store_api` | dev | `/wp-json/wc/store/v1` | `expect_status` 200. `when: woocommerce` | 🔵 nice | „Store API vrací {status}. Bloky Košík a Pokladna ho potřebují.“ | W6 vrací 200, W7 401 |

Výchozí české slugy stránek WooCommerce jsou `obchod`, `kosik`, `pokladna`, `muj-ucet` a `produkt`. Zdroj: překlad WooCommerce, `msgctxt "Page slug"` a `msgctxt "slug"`. Web je může mít anglicky (W6 má `/cart/`). Proto má přednost URL z `wc_add_to_cart_params`.

## 7. Postupy oprav

Popisky jsou z české lokalizace administrace. Popisky pluginů bez českého překladu zůstávají anglicky.

| ID | Oprava |
| :-- | :-- |
| `wp.discourage_search`, `wp.core_sitemap_off`, `seo.meta_noindex` | Nastavení → Zobrazování → Dostupnost pro vyhledávače → odškrtni „Zakázat prohledávání a indexování obsahu webu“ → Uložit změny. Potom vymaž cache pluginu a CDN. |
| `seo.robots_blocks_all` | Pokud `robots.txt` nemá řádky `Disallow: /wp-admin/` a `Allow: /wp-admin/admin-ajax.php`, je to fyzický soubor ze stagingu. Smaž `robots.txt` z kořene webu přes FTP nebo správce souborů. WordPress pak vrátí virtuální `robots.txt`. U Yoastu uprav soubor v Yoast SEO → Nástroje → File editor (český popisek neověřen). |
| `seo.sitemap_present`, `wp.sitemap_duplicate` | Yoast: Yoast SEO → Nastavení → Vlastnosti webu → XML sitemapa. Rank Math: Rank Math SEO → Nastavení mapy stránek. Druhý plugin se sitemapou (XML Sitemap Generator) deaktivuj v Pluginy → Přehled pluginů. |
| `seo.robots_sitemap_ref` | Řádek `Sitemap:` doplní SEO plugin sám. Pokud odkazuje na 404, oprav fyzický `robots.txt`, nebo ho smaž. |
| `seo.www_redirect`, `seo.canonical_host_match` | Nastavení → Obecné → „Instalace WordPressu (URL)“ a „Úvodní stránka webu (URL)“. Obě hodnoty musí mít `https://` a produkční host. |
| `seo.trailing_slash`, `wp.plain_permalinks` | Nastavení → Trvalé odkazy → Struktura trvalých odkazů → „Název příspěvku“ → Uložit změny. |
| `wp.search_noindex` | Yoast: Yoast SEO → Nastavení → Typy obsahu. AIOSEO: Search Appearance → Archives (český popisek neověřen). Robots pro vyhledávání nastav na noindex. |
| `dev.maintenance_mode`, `woo.coming_soon` | WooCommerce → Nastavení → Viditelnost webu → „Živě“. Elementor: Elementor → Tools → Maintenance Mode → Disabled. SeedProd a LightStart: vypni režim v nastavení pluginu. Visí-li 503 s textem o plánované údržbě, smaž soubor `.maintenance` v kořeni webu. |
| `dev.staging_leak`, `wp.mixed_content` | Spusť search-replace staré domény na novou přes WP-CLI `wp search-replace 'https://staging.example' 'https://example.cz' --all-tables`, nebo pluginem Better Search Replace. Potom vymaž cache. |
| `wp.logged_in_cache` | Vymaž celou cache v cache pluginu (WP Rocket, W3 Total Cache, WP Super Cache, LiteSpeed Cache) i na CDN. Zkontroluj, že plugin necacheuje přihlášené uživatele. |
| `wp.php_errors` | Ve `wp-config.php` nastav `define( 'WP_DEBUG_DISPLAY', false );` a `@ini_set( 'display_errors', 0 );`. |
| `wp.xmlrpc_open` | Zablokuj `/xmlrpc.php` v bezpečnostním pluginu (Wordfence, Solid Security) nebo pravidlem webového serveru. Pokud web používá Jetpack, nech ho zapnuté. |
| `wp.readme_exposed` | Smaž `readme.html` a `license.txt` z kořene. Každá aktualizace jádra je vrátí, proto je lepší pravidlo webového serveru. |
| `wp.user_enum` | Bezpečnostní plugin → omez REST API `/wp/v2/users` na přihlášené. |
| `woo.cart_noindex` | WooCommerce → Nastavení → Pokročilý → Nastavení stránky: ověř, že „Stránka košíku“, „Stránka pokladny“ a „Stránka Můj účet“ jsou správné stránky. WooCommerce pak `noindex` přidá samo. |
| `analytics.duplicate_tags` | Nech jeden zdroj GA4. Pokud web měří přes GTM, vypni v Site Kitu vkládání značky Analytics a vypni Google Analytics for WooCommerce. |
| `analytics.consent_mode_v2` | Complianz: Complianz → Průvodce → Statistiky, zapni Consent Mode. Site Kit: Site Kit → Settings → Admin Settings → Consent Mode (český popisek neověřen). |

## 8. Otázky pro kontrolu s člověkem

1. Byl web před spuštěním na stagingu se zapnutým „Zakázat prohledávání a indexování obsahu webu“? Kdo ho po přenosu vypnul?
2. Proběhl po migraci search-replace staré domény v celé databázi, včetně serializovaných dat buildera?
3. Který plugin nebo šablona vkládá GA4 a GTM? Je to jen jeden zdroj?
4. Kterou sitemapu jste odeslali do Search Console? Je to sitemapa aktivního SEO pluginu?
5. Má web cache plugin nebo CDN? Vymazali jste cache po spuštění?
6. E-shop: Který plugin posílá ecommerce data (GTM4WP, Google Analytics for WooCommerce, jiný)? Proběhla testovací objednávka s událostí `purchase`?
7. E-shop: Který plugin generuje feedy pro Heureku, Zboží a Google? Jaké mají URL?
8. Má web automatické aktualizace a zálohy? Kdo je za ně po spuštění odpovědný?

## 9. Známé problémy při spuštění

| Problém | Příznak zvenku | Příčina | Jak ho audit pozná |
| :-- | :-- | :-- | :-- |
| Zakázaná indexace přenesená ze stagingu | Všechny stránky mají `noindex, nofollow`. `robots.txt` je v pořádku. `/wp-sitemap.xml` vrací 404. | Volba `blog_public` je v databázi a přenese se s ní. | `wp.discourage_search`, `wp.core_sitemap_off` |
| Fyzický `robots.txt` ze stagingu | `robots.txt` má `Disallow: /` a chybí řádky jádra | Soubor v kořeni má přednost před virtuálním `robots.txt`. | `seo.robots_blocks_all` + chybí `Allow: /wp-admin/admin-ajax.php` |
| Staging URL v obsahu | Obrázky nebo odkazy vedou na staging host nebo `http://` | Search-replace vynechal tabulky, serializovaná data nebo nastavení buildera. | `dev.staging_leak`, `wp.mixed_content` |
| Cache vrací starou nebo přihlášenou verzi | HTML obsahuje admin lištu, starý host nebo starý obsah | Cache plugin nebo CDN uložily stránku před spuštěním nebo pro přihlášeného uživatele. | `wp.logged_in_cache`, `dev.staging_leak`. Značky cache: komentář `This website is like a Rocket` (W1), hlavička `X-WP-Super-Cache` (W3), `X-Powered-By: W3 Total Cache` |
| Dvě sitemapy nebo prázdná sitemapa | `robots.txt` uvádí dvě sitemapy, jedna vrací 404 nebo prázdný `<urlset>` | Jádrová sitemapa a sitemapa pluginu běží zároveň. | `wp.sitemap_duplicate`, `seo.robots_sitemap_ref` (W5, W7) |
| Obchod zůstal v režimu „Již brzy“ | Home vrací 200 s oznámením a `<meta name='woo-coming-soon-page'>` | Nový obchod WooCommerce je ve výchozím stavu „Již brzy“ (neověřeno, část 10). | `woo.coming_soon` |
| Dvojí měření GA4 | Dva požadavky `/g/collect` s `en=page_view` na jedno načtení | Site Kit nebo Google Analytics for WooCommerce vedle GTM s GA4 tagem | `analytics.duplicate_tags` |
| Vyhledávání a autoři v indexu | `/?s=` bez `noindex`, archiv autora odhaluje přihlašovací jméno | SEO plugin přepsal výchozí `noindex`. `?author=1` přesměruje na `/author/<login>/`. | `wp.search_noindex`, `wp.user_enum` (W1: `/?s=test` bez `noindex`, W5 a W7: `/author/<login>/`) |
| Výpis chyb PHP | Text `Warning:` nebo `Deprecated:` v HTML | Na produkci zůstalo `WP_DEBUG_DISPLAY` | `wp.php_errors` |

## 10. Neověřené a otevřené otázky

1. **Formát profilu pro více lišt.** Architektura má jeden `consent.accept_selector`. WordPress potřebuje seznam selektorů podle rozpoznaného pluginu. Navrhuji `consent.accept_selectors: [{plugin: complianz, selector: ".cmplz-btn.cmplz-accept"}, …]` s fallbackem podle textu tlačítka.
2. **Formát sond s podmínkou na jinou sondu.** `wp.core_sitemap_off` a `wp.sitemap_duplicate` závisí na tom, jestli web má SEO plugin. Formát `probes` takovou podmínku nemá. Navrhuji `when: {seo_plugin: none}`, kterou nastaví `detect_platform.py`.
3. **Selektory Real Cookie Banner, Borlabs Cookie a CookieScript** jsem neověřil. Real Cookie Banner vykresluje lištu Reactem, Borlabs není na wordpress.org a CookieScript se načítá z CDN. Ověřím je renderem na webu s daným pluginem.
4. **Výchozí stav „Již brzy“ ve WooCommerce.** Kód režimu jsem ověřil. Že nový obchod začíná ve stavu „Již brzy“, jsem neověřil ve zdrojovém kódu instalace.
5. **Chování meta robots s Yoastem, Rank Math a AIOSEO při `blog_public = 0`.** Jádro `noindex, nofollow` vypíše vždy. Jestli ho SEO plugin zachová, jsem na živém webu neověřil, protože veřejný web s touto volbou jsem nenašel.
6. **AIOSEO a vyhledávání.** Na W1 chybí `noindex` na `/?s=`. Nevím, jestli je to výchozí chování AIOSEO, nebo nastavení webu.
7. **Polylang a `x-default`.** Ověřil jsem jen WPML. Jestli Polylang vypisuje `x-default` ve výchozím nastavení, jsem neověřil.
8. **České popisky** u Elementoru, Site Kitu, AIOSEO, Rank Math („Titles & Meta“) a GTM4WP nemají v překladech shodu. Nechal jsem je anglicky.
9. **České hostingy.** Domény testovacích prostředí u Wedosu, Forpsi, Active24 a Websupportu jsem neověřil. Seznam pro `dev.staging_leak` je zatím jen ze zahraničních hostingů.
10. **Heureka, Zboží a Sklik na WooCommerce.** Značky českých pluginů (Toret a další) a URL jejich feedů jsem neověřil.
11. **Cookies `sbjs_*` před souhlasem.** WooCommerce Order Attribution čte WP Consent API. Co dělá s lištou bez WP Consent API, jsem neověřil. Render má cookies `sbjs_*` před souhlasem zapsat jako informaci.
