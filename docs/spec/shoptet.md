# Specifikace platformy: Shoptet

Stav: návrh, 2026-12-17. ID profilu: `shoptet`. Shoptet je hostovaná SaaS platforma pro e-shopy. Kód ani server nejsou v rukou agentury, proto profil hlavně upravuje očekávání a dává cesty v administraci.

Ověřené weby (staženo 2026-12-17: home, hlavičky, `robots.txt`, `sitemap.xml`, typové stránky):

| Zkratka | URL | Co z něj je |
| :-- | :-- | :-- |
| W1 | `https://www.zdravoslav.cz/` | home, produkt `/cizrna-500g-bio-country-life/`, kategorie `/zdrave-potraviny/`, feed, `175881.myshoptet.com` |
| W2 | `https://www.rituals.cz/` | home, `robots.txt`, sitemapa, `518799.myshoptet.com` |
| W3 | `https://www.koupelny-sen.cz/` | home, `robots.txt`, feed, `438533.myshoptet.com` |
| W4 | `https://classic.shoptet.cz/` | vzorový e-shop Shoptetu, jazyková mutace `/sk/` |
| W5 | `https://fvstudio.myshoptet.com/` | e-shop se zapnutým zabezpečením vstupu heslem |

Dokumentace je na `https://podpora.shoptet.cz/` (dřív `napoveda.shoptet.cz`, ta přesměruje 301) a `https://developers.shoptet.com/`.

## 1. Rozpoznání platformy

Shoptet jde poznat spolehlivě ze statického HTML a hlaviček. Žádný z níže uvedených signálů nejde v administraci vypnout, kromě lišty se souhlasem.

| Typ | Vzor | Váha | Jde vypnout | Důkaz |
| :-- | :-- | :-- | :-- | :-- |
| `html` | `cdn\.myshoptet\.com/prj/dist/` | 70 | ne, šablona z něj načítá jQuery, CSS a JS | W1 až W4, `<head>` |
| `header` | `X-Cache-PageType` (jakákoli hodnota, např. `index`, `productDetail`, `category`) | 60 | ne | W1 až W4, `curl -I` |
| `html` | `dataLayer\.push\(\{'shoptet'\s*:` | 60 | ne | W1 až W4, řádek 3 HTML |
| `html` | `<meta name="web_author" content="Shoptet\.cz">` | 50 | neověřeno, viz část 10 | W1 až W4 |
| `html` | `shoptet\.config\.[a-zA-Z]+ = ` | 40 | ne | W1, W4 |
| `probe` | `/robots.txt` obsahuje `Disallow: /*:wysiwyg` | 40 | ne, je ve výchozím textu | W1 až W5 |
| `html` | `class="siteCookies` | 30 | ano, lištu jde skrýt | W1 až W4 |
| `header` | `X-Cache-Fix: YES` | 20 | ne | W1 až W4 |

Typický e-shop na Shoptetu získá přes 300 bodů. Hlavička `Server: openresty` je slabý signál, protože ji používají i jiné služby. Proto v tabulce není.

Další užitečné hodnoty z HTML:

- `"projectId": <číslo>` v objektu `shoptet` je ID e-shopu. Z něj vznikne původní adresa `<projectId>.myshoptet.com`. Důkaz: W1 `175881`, W2 `518799`, W3 `438533`.
- `<body class="... template-11 type-index ...">`: číslo šablony a typ stránky (`type-index`, `type-product type-detail`). Důkaz: W1, W4.
- Soubory e-shopu leží na `https://cdn.myshoptet.com/usr/<host>/user/...`. Část `<host>` je produkční doména, např. `usr/www.zdravoslav.cz/`. Důkaz: W1, W3.

Odlišení od jiných českých platforem: Upgates, Eshop-rychlé a Shopsys nemají `cdn.myshoptet.com` ani hlavičku `X-Cache-PageType`. Upgates používá CDN `cdn-upgates.com` (viděno na `https://www.upgates.cz/`). Vlastní e-shopy těchto platforem jsem neověřil, viz část 10.

## 2. Indexace a URL

Každý nový e-shop začíná na adrese `XXXXX.myshoptet.com` a vlastní doménu dostane až v ostré verzi s tarifem ([vlastní doména](https://podpora.shoptet.cz/spusteni-e-shopu-na-vlastni-domene/), [vznik e-shopu](https://podpora.shoptet.cz/proces-vzniku-noveho-e-shopu/)).

### Doména, www a HTTPS

- Hlavní doména musí mít tvar `www.domena.cz` nebo `subdomena.domena.cz`. Doménu bez `www` jako hlavní zadat nejde ([vlastní doména](https://podpora.shoptet.cz/spusteni-e-shopu-na-vlastni-domene/#domena-a-zpusob-nastaveni-dns)).
- Doména bez `www` přesměruje 301 na `www`. Ověřeno: `https://zdravoslav.cz/` → `https://www.zdravoslav.cz/`, `https://rituals.cz/` → `https://www.rituals.cz/`. Funguje to jen tehdy, když A záznamy kořenové domény míří na Shoptet ([přesměrování domén](https://podpora.shoptet.cz/presmerovani-domen/)).
- Po připojení domény přesměruje `<projectId>.myshoptet.com` 301 na vlastní doménu a cestu zachová. Ověřeno: `https://518799.myshoptet.com/kontakt/` → `https://www.rituals.cz/kontakt/`.
- Výjimka: `https://438533.myshoptet.com/robots.txt` vrací 200 bez přesměrování. Řádek `Sitemap:` ale míří na produkční doménu (W3). Pro SEO to nevadí.
- Certifikát vydá Shoptet automaticky do 20 minut po připojení domény. Záznam CAA ho může zablokovat ([vlastní doména](https://podpora.shoptet.cz/spusteni-e-shopu-na-vlastni-domene/#https-zabezpeceni), [HTTPS](https://podpora.shoptet.cz/https-zabezpeceni-a-ssl-certifikat/)). Vydavatel je ZeroSSL, ověřeno přes `openssl s_client` na W1 a W2.
- Přesměrování z HTTP na HTTPS je samostatná volba v administraci ([HTTPS](https://podpora.shoptet.cz/https-zabezpeceni-a-ssl-certifikat/)). Ověřeno: `http://www.zdravoslav.cz/` → 301 na `https://`.
- Shoptet neposílá hlavičku HSTS. Posílá `X-Content-Type-Options: nosniff` a `X-Frame-Options: SAMEORIGIN`. Ověřeno: W1, W4.

### robots.txt

Shoptet generuje `robots.txt` sám a obsah administrace jen přidá na konec souboru ([HTML kódy](https://podpora.shoptet.cz/html-kody/)).

- Výchozí obsah: `User-agent: *`, řádek `Content-Signal: search=yes, ai-train=no`, potom asi 40 řádků `Disallow` pro `/admin/`, `/action/`, `/export/`, `/kosik/`, `/vyhledavani/`, parametry filtrů (`?pv*`, `?dd=`, `?order`, `?priceMin`) a stránky typu `/*:diskuse`. Na konci je `Sitemap: https://<doména>/sitemap.xml`. Ověřeno: W1 až W4.
- Vlastní text se vkládá v sekci **Robots.txt**, nejvýš 8 192 znaků. Když sekce obsahuje vlastní text, nastavení Content Signals se neprojeví ([HTML kódy](https://podpora.shoptet.cz/html-kody/#content-signals)).
- Shoptet nemá přepínač „neindexovat“. Blokace celého webu vznikne jen tak, že někdo vloží `Disallow: /` do sekce Robots.txt. Pozná se to podle řádku `Disallow: /` za výchozím blokem.
- E-shop chráněný heslem vrací `robots.txt` normálně, bez blokace. Ověřeno: W5.

### Meta robots a stránky s parametry

- Běžné stránky mají `<meta name="robots" content="index,follow">`. Ověřeno: W1 home, produkt, kategorie.
- Řazení `?order=price` vrací `noindex,nofollow` bez canonical. Ověřeno: W1 `/zdrave-potraviny/?order=price`.
- Parametr `?utm_source=` vrací `index,follow` a canonical na URL bez parametru. Ověřeno: W1.
- Stránkování má tvar `/kategorie/strana-2/` s `index,follow`, `rel="prev"` a `rel="next"`, ale bez canonical. Ověřeno: W1 `/zdrave-potraviny/strana-2/`.
- Globální noindex ani hlavičku `X-Robots-Tag` Shoptet nepoužívá. Ověřeno: hlavičky W1 až W4.

### Sitemapa

- URL je vždy `/sitemap.xml`. Adresu ukazuje administrace v **Propojení → Google**, záložka **Search Console** ([Search Console](https://podpora.shoptet.cz/google-search-console/#sitemapxml)).
- Sitemapa je buď jeden `urlset`, nebo index s odkazy na `/sitemaps/sitemap0.xml.gz`, `/sitemaps/sitemap1.xml.gz` atd. Obě varianty jsou správné ([Search Console](https://podpora.shoptet.cz/google-search-console/#ruzne-zobrazeni-souboru-sitemapxml)).
- Shoptet sitemapu cachuje 4 hodiny ([Search Console](https://podpora.shoptet.cz/google-search-console/#ruzne-zobrazeni-souboru-sitemapxml)).
- Obsah: stránky, kategorie a produkty s `<priority>` (1, 0,9, 0,7) a `<image:image>`, bez `<lastmod>`. Ověřeno: W1 má 2 739 URL, W2 má 1 051 URL.
- Vícejazyčný e-shop má v sitemapě `xhtml:link` s `hreflang` a `x-default`. Ověřeno: W4.

### Canonical a hreflang

- Canonical je absolutní, na `https://www.` a s lomítkem na konci. Ověřeno: W1 až W4.
- Jazykové mutace běží na jedné doméně s předponou, např. `/sk/`. HTML obsahuje `hreflang` pro každý jazyk a `x-default` na výchozí jazyk. Ověřeno: W4 (`cs`, `sk`, `x-default`).
- Pro trhy na samostatných doménách Shoptet doporučuje samostatný e-shop ([jazykové mutace](https://podpora.shoptet.cz/jazykove-mutace/)). Hreflang mezi takovými e-shopy jsem neověřil, viz část 10.

### Lomítko, velikost písmen, 404

- URL bez lomítka na konci přesměruje 301 na URL s lomítkem. Ověřeno: W1 `/zdrave-potraviny` → `/zdrave-potraviny/`.
- Velká písmena v cestě vrací 404, ne přesměrování. Ověřeno: W1 `/ZDRAVE-POTRAVINY/`.
- Neexistující URL vrací 404. Ověřeno: W1 `/neexistuje-xyz-12345/`.

### Zabezpečení vstupu heslem

Shoptet nemá režim údržby s 503. Místo něj má zabezpečení vstupu heslem, které zablokuje návštěvníky i roboty ([zabezpečení heslem](https://podpora.shoptet.cz/zabezpeceni-vstupu-heslem/)).

- Home vrací `302` na `/ochrana-pristupu/`. Ta vrací `200` s `index,follow` a formulářem `action="/action/ProjectAccessPage/Authorize/"`. Ověřeno: W5.
- `robots.txt` i `sitemap.xml` vrací 200 a sitemapa obsahuje URL. Ověřeno: W5.
- Na e-shopu bez ochrany přesměruje `/ochrana-pristupu/` 302 na home. Ověřeno: W1.

## 3. Měření a souhlas

Shoptet má vestavěnou lištu se souhlasem a Consent Mode v2 pro nativní propojení Google. GA4, Google Ads, Sklik a Heureka se vkládají přes **Propojení**, ne kódem.

### Kde se měření vkládá

| Nástroj | Cesta v administraci | Zdroj |
| :-- | :-- | :-- |
| GA4 (nativně) | **Propojení → Google**, záložka **Analytics**, tlačítko **Napojit Google Analytics účet** | [GA](https://podpora.shoptet.cz/nastaveni-google-analytics/) |
| GTM | **Propojení → Google**, záložka **Tag Manager**, pole **Váš "Google Tag Manager id"**, volba **Použít Google Data Layer Helper** | [GTM](https://podpora.shoptet.cz/google-tag-manager/) |
| Google Ads | **Propojení → Google**, záložka **Ads**, `AW-CONVERSION_ID` a `AW-CONVERSION_LABEL` | [Ads](https://podpora.shoptet.cz/google-ads/) |
| Sklik | **Propojení → Seznam**, záložka **Sklik**: SEM ID, **Měření konverzí – Objednávky**, **Sklik retargeting ID** | [Sklik](https://podpora.shoptet.cz/sklik/) |
| Zboží / Seznam Nákupy | **Propojení → Seznam**, záložka **Seznam Nákupy**, sekce **Měření konverzí – objednávek** | [Zboží](https://podpora.shoptet.cz/seznam-nakupy-zbozicz/) |
| Heureka | **Propojení → Heureka**, záložka **Ověřeno zákazníky**, **Veřejný klíč pro kód měření konverzí** | [Heureka](https://podpora.shoptet.cz/heureka-certifikat-overeno-zakazniky-a-mereni-konverzi/) |
| Meta Pixel | spustí se až po souhlasu s profilujícími cookies | [Cookies](https://podpora.shoptet.cz/cookies/) |
| Vlastní kód | **Vzhled a obsah → Editor → HTML kód**, sekce **Záhlaví**, **Zápatí**, **Dokončená objednávka** | [HTML kódy](https://podpora.shoptet.cz/html-kody/) |

Nativní GA4 vypadá v HTML takto (W1:446 až 471, stejně W2 a W3):

- `gtag/js?id=G-XXXX`
- `gtag('config', 'G-XXXX', {"groups":"GA4","send_page_view":false, ...})`
- `gtag('event', 'page_view', {"send_to":"GA4", ...})`

Na produktu pošle `gtag('event', 'view_item', {"send_to":"GA4", ...})` ve formátu GA4 (`item_id`, `item_name`, `item_category` až `item_category4`). Ověřeno: W1 produkt, řádek 529. Událost `purchase` uvádí dokumentace ([GA](https://podpora.shoptet.cz/nastaveni-google-analytics/)).

Hodnoty v GA4 jsou bez DPH u plátců DPH ([GA](https://podpora.shoptet.cz/nastaveni-google-analytics/)). Ověřeno: W1 produkt má v GA4 `"value":52` a v remarketingu Ads `'ecomm_totalvalue': 58`.

Shoptet varuje, že měřicí kód na více místech najednou způsobí chyby v měření ([GA](https://podpora.shoptet.cz/nastaveni-google-analytics/)). U Skliku výslovně říká: po vyplnění SEM ID odstraň vlastní implementaci ([Sklik](https://podpora.shoptet.cz/sklik/)).

### Lišta se souhlasem

- Nastavení: **Vzhled a obsah → Cookies**, záložka **Nastavení**, tlačítko **Zobrazit lištu** ([Cookies](https://podpora.shoptet.cz/cookies/)).
- Kategorie: **Nezbytné**, **Analytické účely**, **Profilující účely (marketingové)** ([Cookies](https://podpora.shoptet.cz/cookies/)). V JS mají hodnoty `analytics` a `personalisation` (W1:3805).
- Kontejner lišty: `div.siteCookies.js-siteCookies[data-testid="cookiesPopup"]`. Ověřeno: W1 až W4.
- Tlačítko „přijmout vše“: `button.js-cookiesConsentSubmit[value="all"]`, také `[data-testid="buttonCookiesAccept"]`, text „Souhlasím“. Ověřeno: W1 až W4.
- Tlačítko „odmítnout“: `[data-testid="buttonCookiesReject"]`. Nastavení: `[data-testid="cookiesSettings"]`. Ověřeno: W4.
- Cookie se souhlasem: `CookiesConsent` (`shoptet.config.cookiesConsentName`). Ověřeno: W1, W4. Formát hodnoty jsem neověřil.
- Souhlas platí 6 měsíců ([Cookies](https://podpora.shoptet.cz/cookies/)).

### Consent Mode v2

Nativní propojení Google posílá Consent Mode v2 s výchozím stavem `denied` (W1:455, W2:252, W3:283):

```js
gtag('consent', 'default', {"ad_storage":"denied","analytics_storage":"denied",
  "ad_user_data":"denied","ad_personalization":"denied","wait_for_update":500});
```

Po kliknutí na lištu pošle `gtag('consent', 'update', ...)`. Kategorie `analytics` řídí `analytics_storage`. Kategorie `personalisation` řídí `ad_storage`, `ad_user_data` a `ad_personalization` (W1:501 až 517).

Microsoft Ads dostane `uetq.push('consent', 'default', { ad_storage:'denied' })` (W1 produkt:3101, W2:1704). Seznam SEM dostane `updateConsent` s klíči Consent Mode (W1:3980 až 3992).

Skripty vložené Shoptetem, které potřebují souhlas, mají `type="text/plain" data-cookiecategory="analytics"` nebo `"personalisation"` (W1:524, W1:549). Lišta je spustí až po souhlasu.

GTM se v HTML načte dřív než `gtag('consent', 'default')`. Ověřeno: W1 GTM na řádku 78, default na řádku 455. Stejně W2 a W3. Dopad na značky v GTM jsem neověřil, viz část 10.

### dataLayer

Shoptet vloží do `dataLayer` objekt `shoptet`, ne standardní e-commerce události GA4 ([DataLayer](https://developers.shoptet.com/tools-resources/datalayer/)).

- `dataLayer[0].shoptet` obsahuje `pageType`, `currency`, `language`, `projectId`, `cart`, `customer`, na produktu `product`, na děkovací stránce `order` (`orderNo`, `total`, `totalWithoutVat`, `shipping` a další).
- Hodnoty `pageType`: `homepage`, `article`, `cart`, `billingAndShipping`, `customerDetails`, `thankYou`, `category`, `parametricCategory`, `productDetail`, `section`, `unknown`.
- Při změně košíku Shoptet vyvolá na `document` událost `ShoptetDataLayerUpdated`. Do `dataLayer` událost nepushne.
- Do `dataLayer` jdou události `cookie_consent` (objekt `{marketing, analytics}`), `default_consent` a `update_consent`. Ověřeno: W1:51 až 67, W1:457, W1:517.

Důsledek: GA4 v GTM nemá z `dataLayer` hotové `view_item`, `add_to_cart` ani `purchase`. Implementátor je musí sestavit z objektu `shoptet`. Nativní GA4 je posílá přes `gtag()`.

## 4. Strukturovaná data a sociální sítě

Shoptet generuje strukturovaná data jako **microdata** (`itemtype`), ne JSON-LD. Ověřeno: W1 a W2 nemají žádný blok `application/ld+json`.

- Všechny stránky: `WebSite` se `SearchAction` (W1:683, W4:255).
- Produkt: `Product`, `Brand`, `Organization`, `Offer`, `OfferShippingDetails`, `ShippingDeliveryTime`, `BreadcrumbList` (W1 produkt:1235 až 1642).
- JSON-LD na W3 je vlastní kód v sekci Záhlaví (`Organization`, `Store`), ne výstup Shoptetu.
- OG tagy: `og:type`, `og:site_name`, `og:url`, `og:title`, `og:description`, `og:image` (W1 produkt:117, W4:72). Tagy `twitter:*` Shoptet negeneruje (W1 produkt).
- H1 na home je v šablonách skrytý: `<h1 class="sr-only">`. Ověřeno: W1:1179, W4:376. Produkt má viditelný `<h1>` (W1 produkt:1635).

## 5. Úpravy obecných kontrol

| ID kontroly | Úprava | Důvod | Důkaz |
| :-- | :-- | :-- | :-- |
| `dev.home_status` | `note`: po přesměrování zkontroluj, že výsledná URL není `/ochrana-pristupu/` | E-shop chráněný heslem projde jako 200 přes 302 | W5 |
| `dev.maintenance_mode` | `note`: Shoptet nemá stránku údržby, hledej ochranu heslem (probe `shoptet.password_protection`) | Ochrana heslem nevrací 503 | W5, [heslo](https://podpora.shoptet.cz/zabezpeceni-vstupu-heslem/) |
| `dev.staging_leak` | `expect`: staging = `https?://[0-9]+\.myshoptet\.com`. Nehlásit `cdn.myshoptet.com/usr/<cokoli>/` | CDN Shoptetu je produkční. Doplňky partnerů leží na `cdn.myshoptet.com/usr/<partner>.myshoptet.com/` | W1:194 až 205 |
| `dev.security_headers` | `note`: chybějící HSTS není chyba agentury | Shoptet HSTS neposílá | W1, W4 hlavičky |
| `seo.robots_blocks_all` | `note`: výchozí text nikdy neblokuje. Blokace je vždy vlastní text na konci souboru | Vlastní text se přidá na konec | [HTML kódy](https://podpora.shoptet.cz/html-kody/) |
| `seo.sitemap_present` | `expect`: `/sitemap.xml` jako `urlset`, nebo index s `/sitemaps/sitemapN.xml.gz` | Obě varianty jsou výchozí | [Search Console](https://podpora.shoptet.cz/google-search-console/#ruzne-zobrazeni-souboru-sitemapxml) |
| `seo.www_redirect` | `expect`: kořenová doména → 301 na `www.` | Hlavní doména musí být `www.` nebo subdoména | [doména](https://podpora.shoptet.cz/spusteni-e-shopu-na-vlastni-domene/), W1, W2 |
| `seo.trailing_slash` | `expect`: URL bez lomítka → 301 na URL s lomítkem | Výchozí chování | W1 |
| `seo.h1_single` | `note`: `<h1 class="sr-only">` na home je platná H1, ne chyba | Šablony mají skrytou H1 na home | W1, W4 |
| `seo.canonical_present` | `note`: stránkování `/strana-N/` a řazení `?order=` nemají canonical záměrně. Vynech je ze vzorku | Výchozí chování | W1 |
| `seo.schema_present` | `method: static`, `expect`: microdata (`itemtype="https://schema.org/..."`) stačí | Shoptet JSON-LD negeneruje | W1, W2 |
| `eshop.product_schema` | `expect`: microdata `Product` + `Offer` | Stejný důvod | W1 produkt |
| `analytics.ga4_in_html` | `note`: nativní GA4 = `gtag/js?id=G-` + `"groups":"GA4"`. GA4 jen v GTM v HTML není | Dva způsoby vložení | W1:446 až 463 |
| `analytics.ua_legacy` | `expect`: hledej jen `UA-\d+-\d+`. Nehlásit `"send_to": "UA"` ani `route.ua = "UA"` | Jsou to interní skupiny Shoptetu | W1 produkt:512, W1:3805 |
| `analytics.duplicate_tags` | `note`: na Shoptetu nejčastější příčina = nativní GA4 + stejné G- ID v GTM | Oba způsoby jsou v administraci vedle sebe | [GA](https://podpora.shoptet.cz/nastaveni-google-analytics/) |
| `analytics.cmp_present` | `expect`: `.js-siteCookies` nebo `[data-testid="cookiesPopup"]` | Vestavěná lišta | W1 až W4 |
| `analytics.consent_default_denied` | `expect`: `gcs=G100` před souhlasem | Nativní default je `denied` s `wait_for_update: 500` | W1:455 |
| `analytics.consent_mode_v2` | `expect`: pass u nativního propojení. Fail znamená vlastní gtag nebo GTM bez v2 | Nativní default má všechny 4 klíče | W1:455 |
| `eshop.datalayer_ecommerce` | `method: rendered`, `expect`: požadavek `/g/collect` s `en=view_item` na produktu a `en=add_to_cart` po přidání do košíku. Nehledat `event: view_item` v `dataLayer` | Nativní GA4 posílá události přes `gtag()`. `dataLayer` má jen objekt `shoptet` | W1 produkt:529, [DataLayer](https://developers.shoptet.com/tools-resources/datalayer/) |
| `eshop.cz_conversions` | `note`: načtení `c.seznam.cz/js/rc.js` před souhlasem je výchozí. Chyba je až retargetingový nebo konverzní požadavek před souhlasem | Shoptet načte skript vždy a hit řídí podle souhlasu | W1:3860 až 3880, [Sklik](https://podpora.shoptet.cz/sklik/) |
| `eshop.feeds` | `method: probe`, `url: /heureka/export/products.xml`, `expect_regex: <SHOPITEM>`. Stav 200 nestačí | Feed v generování vrací 200 s textem místo XML | W4 |
| `eshop.test_order` | `note`: GA4 `purchase` má value bez DPH, statistiky Shoptetu s DPH | Rozdíl není chyba | [GA](https://podpora.shoptet.cz/nastaveni-google-analytics/) |

## 6. Kontroly navíc

**`shoptet.password_protection`**

- Role: `dev`. Závažnost: `critical`.
- URL: `/` s následováním přesměrování.
- Zakázaný regex: `projectAccessPassword|/action/ProjectAccessPage/Authorize/`.
- Nález: „E-shop je zamčený heslem. Návštěvníci ani roboti se na něj nedostanou.“
- Důkaz: W5.

**`shoptet.myshoptet_redirect`**

- Role: `seo`. Závažnost: `critical`. Jen `stage: production`.
- URL: `https://{projectId}.myshoptet.com/` bez následování přesměrování. `{projectId}` je hodnota `"projectId"` z HTML home.
- Očekávání: stav `301` a `Location` začíná produkční doménou.
- Nález: „Původní adresa `{projectId}.myshoptet.com` vrací {status}. E-shop běží na dvou adresách.“
- Důkaz: W1, W2.

**`shoptet.native_ga4_with_gtm`**

- Role: `analytics`. Závažnost: `optimal`. Metoda `static`.
- Podmínka: HTML obsahuje `"groups":"GA4"` a zároveň `GTM-[A-Z0-9]+`.
- Nález: „Měří nativní GA4 i GTM. Ověř, že GTM neobsahuje stejné G- ID.“ Výsledek spoj s `analytics.duplicate_tags`.
- Důkaz: W1, W2, W3 mají obojí.

**`shoptet.heureka_feed_url`**

- Role: `eshop`. Závažnost: `optimal`. Jen `type: eshop`.
- URL: `/heureka/export/products.xml`. Čti nejvýš prvních 256 kB.
- Očekávání: `expect_regex: <URL>https://www\.<produkční doména>/`. Zakázaný regex: `myshoptet\.com/|File is already being generated`.
- Nález: „Heureka feed neobsahuje produkční URL, nebo se ještě generuje.“
- Důkaz: W1, W3, W4, [Heureka feedy](https://podpora.shoptet.cz/heureka-xml-feedy/).

**`shoptet.robots_custom_block`**

- Role: `seo`. Závažnost: `optimal`.
- URL: `/robots.txt`.
- Podmínka: za řádkem `Disallow: /*:wysiwyg` následuje vlastní blok.
- Nález (informace): „robots.txt má vlastní pravidla ze sekce Robots.txt. Content Signals z administrace neplatí.“ Vypiš vlastní řádky.
- Důkaz: W3 (`Disallow: /*?kid`), W2 (pravidla pro AI roboty), [HTML kódy](https://podpora.shoptet.cz/html-kody/#content-signals).

## 7. Postupy oprav

| ID kontroly | Oprava v administraci Shoptetu |
| :-- | :-- |
| `shoptet.password_protection` | **Nastavení → Administrace → Zabezpečení obchodu**, záložka **Zabezpečení vstupu heslem**: vypni ochranu ([zdroj](https://podpora.shoptet.cz/zabezpeceni-vstupu-heslem/)) |
| `shoptet.myshoptet_redirect` | **Prodejní kanály → Online obchody** → **DNS a doména** → **Připojit doménu**, průvodce dokonči tlačítkem **Dokončit** ([zdroj](https://podpora.shoptet.cz/spusteni-e-shopu-na-vlastni-domene/)) |
| `seo.www_redirect` | U registrátora nasměruj A záznamy kořenové domény na Shoptet. Jinak **DNS a doména** → záložka **Přesměrování domén** → **Přidat** ([zdroj](https://podpora.shoptet.cz/presmerovani-domen/)) |
| `dev.https_enforced` | **Nastavení → Administrace → Zabezpečení obchodu**, záložka **HTTPS certifikát**, volba **Přesměrování z HTTP na HTTPS** ([zdroj](https://podpora.shoptet.cz/https-zabezpeceni-a-ssl-certifikat/)) |
| `dev.tls_valid` | Smaž záznam CAA, nebo do něj povol vydavatele certifikátu Shoptetu. Potom počkej 20 minut ([zdroj](https://podpora.shoptet.cz/spusteni-e-shopu-na-vlastni-domene/#https-zabezpeceni)) |
| `seo.robots_blocks_all` | **Vzhled a obsah → Editor → HTML kód**, sekce **Robots.txt**: smaž `Disallow: /` ([zdroj](https://podpora.shoptet.cz/html-kody/)) |
| `seo.meta_description`, `seo.title` | Globálně **Marketing → Základní SEO → Meta Tagy**. U položky záložka **Pokročilé** ([zdroj](https://podpora.shoptet.cz/zakladni-seo/)) |
| `seo.redirects_migration` | **Marketing → Základní SEO → Přesměrování adres (URL)**. Import CSV se středníkem: `fromUrl;toUrl;automatic`, relativní URL s lomítkem na konci. Při importu produktů zapni **Aktivovat přesměrování u změněných URL adres na nové** ([zdroj](https://podpora.shoptet.cz/presmerovani-adres-url/), [přechod](https://podpora.shoptet.cz/prechod-na-shoptet-z-jineho-e-shopoveho-reseni/)) |
| `seo.gsc_verified` | Sitemapu najdeš v **Propojení → Google**, záložka **Search Console**. Do GSC odešli `https://www.<doména>/sitemap.xml` ([zdroj](https://podpora.shoptet.cz/google-search-console/)) |
| `analytics.duplicate_tags` | Nech GA4 jen na jednom místě: **Propojení → Google → Analytics**, nebo GA4 značku v GTM. Druhé místo odstraň ([zdroj](https://podpora.shoptet.cz/nastaveni-google-analytics/)) |
| `analytics.cmp_present` | **Vzhled a obsah → Cookies**, záložka **Nastavení**, **Zobrazit lištu** ([zdroj](https://podpora.shoptet.cz/cookies/)) |
| `analytics.consent_default_denied` | Vlastní měřicí kódy přesuň do GTM. U značek zapni **Požadovat další souhlas ke spuštění značky** s `ad_storage` nebo `analytics_storage` ([zdroj](https://podpora.shoptet.cz/cookies/)) |
| `eshop.cz_conversions` | Sklik: **Propojení → Seznam**, záložka **Sklik**. Zboží: záložka **Seznam Nákupy**. Heureka: **Propojení → Heureka**. Vlastní kódy stejných služeb v GTM a v sekci **Dokončená objednávka** smaž ([Sklik](https://podpora.shoptet.cz/sklik/)) |
| `eshop.feeds`, `shoptet.heureka_feed_url` | **Propojení → XML feedy**. Jazyk a zemi vyber přes **Filtr**. Změna se ve feedu projeví do 2 hodin ([zdroj](https://podpora.shoptet.cz/xml-feedy/)) |
| `eshop.test_order` | Testovací objednávku stornuj. Shoptet Premium: **Propojení → Google**, záložka **Ads**, sekce **Stornované objednávky** ([zdroj](https://podpora.shoptet.cz/google-ads-stornovani-konverzi/)) |

## 8. Otázky pro kontrolu s člověkem

1. Kudy měří GA4: nativně v **Propojení → Google → Analytics**, v GTM, nebo obojím? Pokud obojím, má GTM jiné G- ID?
2. Obsahuje sekce **Dokončená objednávka** v **HTML kód** konverzní kódy? Duplikují nativní Ads, Sklik nebo Heureku?
3. Mají vlastní skripty v sekcích **Záhlaví** a **Zápatí** vazbu na souhlas (GTM se souhlasem nebo `data-cookiecategory`)?
4. Přechází e-shop z jiné platformy? Jsou staré URL nahrané v **Přesměrování adres (URL)**?
5. Má e-shop doplněk Pokročilé SEO se zapnutým **Automatickým přesměrováním** při změně produktu a kategorie?
6. Jsou testovací objednávky stornované? Je stornování konverzí v Google Ads nastavené (jen Premium)?
7. Jsou XML feedy chráněné hashem? Mají Heureka, Zboží a Google Merchant Center nové URL feedů?
8. Je GA4 property ve vlastnictví klienta, ne účtu, přes který se propojení v Shoptetu přihlásilo?

## 9. Známé problémy při spuštění

| Problém | Příznak zvenku | Příčina | Jak to audit pozná |
| :-- | :-- | :-- | :-- |
| E-shop zůstal zamčený | Home přesměruje na `/ochrana-pristupu/` | Ochrana heslem z přípravy zůstala zapnutá | `shoptet.password_protection` |
| Dvě adresy e-shopu | `<projectId>.myshoptet.com` vrací 200 | Doména není připojená přes průvodce, nebo e-shop ještě není v ostré verzi | `shoptet.myshoptet_redirect` |
| Staré URL vrací 404 | Odkazy z Googlu a srovnávačů končí na 404 | Po migraci chybí 301 v **Přesměrování adres (URL)**. Automatické přesměrování je jen v placeném Pokročilém SEO | `seo.redirects_migration` (manuálně), 404 ve vzorku starých URL |
| Dvojí měření GA4 | Dva `page_view` se stejným `tid` | Nativní GA4 a GA4 v GTM se stejným ID | `analytics.duplicate_tags`, `shoptet.native_ga4_with_gtm` |
| Dvojí konverze | Sklik, Ads nebo Heureka hlásí víc konverzí než objednávek | Kód v **Dokončená objednávka** nebo v GTM vedle nativního propojení | manuálně, otázka 2 |
| Měření před souhlasem | Požadavek na Meta, Sklik nebo Srovnáme před kliknutím na lištu | Vlastní skript v **Záhlaví** bez `type="text/plain" data-cookiecategory` | `analytics.consent_default_denied`, síťové požadavky před souhlasem |
| robots.txt blokuje web | `Disallow: /` za výchozím blokem | Vlastní text v sekci **Robots.txt** | `seo.robots_blocks_all` |
| Feed bez dat | Feed vrací 200 a text `File is already being generated` | Feed se generuje nebo je chráněný | `shoptet.heureka_feed_url` |
| Úprava šablony rozbije H1 | Home nebo kategorie má 0 nebo 2 H1 | Vlastní kód nebo Návrhář šablon přidá H1 k `h1.sr-only` | `seo.h1_single` |

## 10. Neověřené a otevřené otázky

- **Zkušební verze na `myshoptet.com`:** Nevím, jestli e-shop bez tarifu posílá `noindex` nebo blokuje `robots.txt`. Žádný takový veřejný e-shop jsem nenašel a dokumentace to neuvádí.
- **Sitemapa po změně domény:** Cache trvá 4 hodiny. Neověřil jsem, jestli sitemapa v tu dobu obsahuje URL na `myshoptet.com`. Audit hned po připojení domény může dát falešný fail `seo.sitemap_host_match`.
- **GTM před `consent default`:** GTM se načte dřív než nativní `gtag('consent', 'default')`. Neověřil jsem, jestli značky v GTM se spouštěčem „All Pages“ odešlou hit bez stavu souhlasu. Ověří to render přes `gcs` prvního hitu.
- **Atribut `data-cookiecategory`:** Shoptet ho používá u svých skriptů. Dokumentace ho pro vlastní kód nepopisuje. Nevím, jestli lišta spustí i vlastní skript s tímto atributem.
- **Heureka a souhlas:** Dokumentace neříká, jestli konverzní kód Heureky čeká na souhlas.
- **Události nativního GA4:** Ověřil jsem `page_view` a `view_item`. `add_to_cart`, `begin_checkout` a `purchase` jsem neviděl, protože statické HTML je neobsahuje. Ověří je render.
- **URL feedů Zboží a Google:** Přesný tvar URL jsem nenašel. `/zbozi/export/products.xml` vrací 404 na W1. Neověřil jsem ani stav chráněného feedu bez hashe.
- **`meta web_author`:** Nevím, jestli jde tag odstranit. Proto má váhu jen 50.
- **HSTS:** Nevím, jestli ho jde zapnout přes Shoptet nebo jen přes Cloudflare proxy ([Cloudflare](https://podpora.shoptet.cz/cloudflare/), nečetl jsem).
- **Ostatní české platformy:** Signály Upgates, Eshop-rychlé a Shopsys jsem viděl jen na webech výrobců, ne na e-shopech klientů.
- **Stránkování a hreflang mezi doménami:** Chování stránkování jsem ověřil na 1 e-shopu (W1). Hreflang mezi samostatnými e-shopy na různých doménách jsem neověřil.
- **Architektura skriptů:** Probe `shoptet.myshoptet_redirect` potřebuje absolutní URL s proměnnou `{projectId}` z HTML. Probe `shoptet.heureka_feed_url` potřebuje limit čtení těla. Formát `probes` v `00-architektura.md` obojí zatím nemá.
