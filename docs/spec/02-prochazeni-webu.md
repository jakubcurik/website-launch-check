# Specifikace: procházení webu a kontrola odkazů

Stav: návrh, 2026-12-17. Nahrazuje `crawl_sample.py` (vzorek 8 URL) z `00-architektura.md` a dřívější kontrolu odkazů na staging.

## Cíl

Skill projde velký vzorek stránek webu, ve výchozím stavu až 2 000. Na každé stránce posbírá všechny odkazy a zdroje a každý cíl ověří jednou. Najde rozbité a zapomenuté odkazy, odkazy na starý web a staging a zbytky testovacího obsahu.

## Nástroj

Procházení dělá knihovna Scrapling 0.5.4. Je nainstalovaná ve stejném Pythonu jako Playwright (`Python312`). Ze Scraplingu skill použije:

| Část Scraplingu | K čemu |
| :-- | :-- |
| `CrawlSpider`, `LinkExtractor` | procházení, výběr odkazů podle pravidel |
| `SitemapSpider` | načtení všech URL ze sitemapy a sitemap indexu |
| `concurrent_requests`, `autothrottle_enabled` | souběh a zpomalení podle odezvy serveru, ústup při 429 a 503 |
| statický fetcher (`curl_cffi`) | rychlé stažení HTML s otiskem běžného prohlížeče, méně blokací od WAF |
| `DynamicFetcher` (Playwright) | render stránek, které bez JS nemají obsah |
| `crawldir` (checkpoint) | přerušení a pokračování dlouhého procházení |
| `RobotsTxtManager` | čtení `robots.txt` |

Vlastní kód skillu dělá jen kontroly nad posbíranými daty.

## Rozsah procházení

| Volba | Výchozí | Význam |
| :-- | :-- | :-- |
| `--max-pages` | 2 000 | nejvýš tolik stránek HTML |
| `--full` | vypnuto | celý web, strop 20 000 stránek |
| `--max-external` | 1 000 | nejvýš tolik unikátních externích cílů k ověření |
| `--concurrency` | 4 | souběžné požadavky na web |
| `--render` | auto | render přes Playwright, pokud `seo.rendered_content_match` selže |
| `--auth user:heslo` | žádné | HTTP Basic pro staging za heslem. Heslo se neukládá. |

**Výchozí body:** home, všechny URL ze sitemapy a v fázi `post` i inventář starého webu z `old-urls.json`.

**Hranice:** jen host webu a jeho varianta s `www` nebo bez. Odkazy jinam skill jen ověří, neprochází je.

**Pořadí:** do šířky od home. Sitemapa a menu tak dostanou přednost před hlubokými stránkami.

**Ochrana proti nekonečným URL:** Skill pozná šablonu cesty (čísla a slugy nahradí zástupným znakem). Jedna šablona dostane nejvýš 50 stránek. Parametry filtrů a řazení (`?sort=`, `?filter`, `?page=` nad 20) skill neprochází, jen je zapíše.

**Bezpečnost:** Skill posílá jen `GET` a `HEAD`. Neprochází URL, které mění stav: `logout`, `add-to-cart`, `/action/`, `?akce=`, `cart`, `checkout`, `wp-admin`, `/admin`. Profil platformy doplní vlastní vzory v klíči `crawl.exclude`. Formuláře skill nikdy neodesílá.

**Robots.txt:** Skill prochází i URL zakázané v `robots.txt`, protože audituje vlastní web klienta. U každé stránky ale zapíše, jestli je zakázaná. Odkaz z menu na zakázanou stránku je nález.

**Ohleduplnost:** User agent běžný Chrome s doplňkem `WebsiteLaunchCheck/2.0`. Po 3 odpovědích 429 nebo 403 za sebou skill souběh sníží na 1 a zvýší prodlevu. Pokud blokace trvá, procházení ukončí a vypíše, kolik stránek stihl.

## Co skill zapíše z každé stránky

- stav, řetěz přesměrování, výsledná URL, typ obsahu, doba odpovědi
- `<title>`, meta description, H1, canonical, meta robots, `X-Robots-Tag`, hreflang, `og:image`
- všechny odkazy `<a href>`: cíl, text odkazu, `rel`, umístění (`nav`, `header`, `footer`, `main`, ostatní podle nejbližšího předka)
- zdroje: `img` (`src` i `srcset`), `script`, `link[rel=stylesheet]`, `iframe`, `video`, `source`, odkazy na soubory (PDF, DOCX)
- URL v JSON-LD a v `style="background-image:"`
- e-maily a telefony (`mailto:`, `tel:` a text)
- viditelný text pro hledání zbytků obsahu

Každý unikátní cíl skill ověří jednou. Interní cíle ověří procházením. Externí cíle ověří přes `HEAD`. Pokud server `HEAD` nepodporuje (405), použije `GET` a stáhne nejvýš 64 kB.

## Kontroly

### Odkazy uvnitř webu

| ID | Kontrola | Závažnost |
| :-- | :-- | :-- |
| `links.internal_broken` | interní odkaz vede na 4xx nebo 5xx | 🔴 v menu, hlavičce nebo patičce, jinak 🟡 |
| `links.internal_redirect` | interní odkaz vede přes přesměrování. Odkaz má mířit rovnou na cíl. | 🟡 |
| `links.redirect_chain` | cíl má víc než 1 přesměrování nebo smyčku | 🔴 |
| `links.to_noindex` | odkaz z menu nebo obsahu vede na stránku s noindex, nebo zakázanou v `robots.txt` | 🟡 |
| `links.anchor_missing` | odkaz `#kotva` míří na id, které na stránce není | 🔵 |
| `links.placeholder` | `href="#"`, `href=""`, `javascript:void(0)` u odkazu s textem | 🟡 |

### Zapomenuté staré odkazy

Tuto skupinu skill hodnotí jako hlavní výsledek procházení při redesignu a migraci.

| ID | Kontrola | Závažnost |
| :-- | :-- | :-- |
| `links.old_domain` | odkaz nebo zdroj míří na starou doménu webu. Starou doménu skill vezme z Centra nebo ze stavu projektu. | 🔴 |
| `links.old_url_unmapped` | odkaz míří na URL ze starého webu, která teď vrací 404. Chybí přesměrování 301. | 🔴 |
| `links.foreign_platform_path` | odkaz má tvar URL jiné platformy, než na které web běží, např. `/wp-content/` nebo `index.php?id=` na webu Webflow. Vzory jsou v `generic.md` část 6. | 🟡 |
| `links.staging` | odkaz, zdroj, canonical nebo `og:image` míří na staging (`*.webflow.io`, `*.myshoptet.com` a vzory z `generic.md` část 5) | 🔴 |
| `links.http_own` | odkaz nebo zdroj míří na `http://` verzi vlastního webu | 🟡 |

### Zdroje a soubory

| ID | Kontrola | Závažnost |
| :-- | :-- | :-- |
| `links.resource_broken` | obrázek, CSS, JS nebo PDF vrací 4xx nebo 5xx | 🔴 pro CSS a JS, 🟡 pro obrázky a soubory |
| `links.resource_mixed` | zdroj se načítá přes `http://` na stránce s HTTPS | 🔴 |
| `links.resource_external_upload` | obrázek se načítá z cizího webu nebo ze starého úložiště | 🟡 |

### Externí odkazy

| ID | Kontrola | Závažnost |
| :-- | :-- | :-- |
| `links.external_broken` | externí odkaz vrací 404, 410 nebo doména neexistuje | 🟡 |
| `links.external_blocked` | externí web vrací 403 nebo 429. Může to být ochrana proti robotům, ne rozbitý odkaz. Skill ho jednou ověří přes `DynamicFetcher`. | 🔵 |

### Obsah

| ID | Kontrola | Závažnost |
| :-- | :-- | :-- |
| `content.placeholder_text` | viditelný text obsahuje `lorem ipsum`, `dolor sit amet`, `TODO`, `XXX`, `test test`, `doplnit`, `example.com` | 🔴 |
| `content.test_contacts` | e-mail nebo telefon na doménách Animata, testovací adresa, `+420 123 456 789`, `000 000 000` | 🔴 |
| `seo.title_unique` | duplicitní title v celém procházení. Výsledek: skupiny stránek se stejným title. | 🟡 |
| `seo.description_unique` | duplicitní meta description | 🔵 |
| `seo.h1_single` | stránky bez H1 a s víc H1, v celém procházení | 🟡 |
| `links.orphan` | URL ze sitemapy, na kterou nevede žádný odkaz z prošlých stránek | 🟡 |
| `links.not_in_sitemap` | indexovatelná stránka se stavem 200, která chybí v sitemapě | 🟡 |
| `links.depth` | stránka je víc než 4 kliknutí od home | 🔵 |

Kontroly `seo.title`, `seo.meta_description` a `seo.h1_single` z `00-architektura.md` tak běží na celém procházení, ne na vzorku.

## Výstup

Do složky běhu (`runs/<datum-čas>/`):

- `crawl.jsonl`: jeden řádek na stránku
- `links.csv`: zdroj, cíl, stav cíle, text odkazu, umístění, typ (odkaz, obrázek, skript, …)
- `crawl-summary.json`: počty a výsledky kontrol pro `results.json`

V reportu skill **seskupí nálezy podle cíle**, ne podle zdrojové stránky. Rozbitý odkaz v patičce je 1 nález „na 1 240 stránkách“, ne 1 240 nálezů. U každého nálezu uvede nejvýš 5 zdrojových stránek, text odkazu a umístění. Celý seznam je v `links.csv`.

## Fáze a doba běhu

| Fáze | Co skill prochází | Rozsah |
| :-- | :-- | :-- |
| `pre` | starý web: inventář URL pro mapu 301 | celý web, strop 20 000 |
| `pre` | staging: odkazy, zdroje, zbytky obsahu | 2 000 stránek |
| `launch` | produkce: jen menu, patička a vzorek 50 stránek | rychlá kontrola |
| `post` (T+1) | produkce: všechny kontroly a porovnání se starým webem | 2 000 stránek, nebo `--full` |
| `post` (T+7, T+30) | produkce: rozdíl proti T+1 | 2 000 stránek |

Odhad doby: 2 000 stránek při souběhu 4 a odezvě 0,5 s trvá asi 5 minut, plus ověření externích odkazů asi 3 minuty. `--full` s 20 000 stránkami trvá asi 45 minut. Procházení nad 500 stránek běží na pozadí (`run_in_background`) a díky checkpointu jde po přerušení navázat.

## Změny v ostatních dokumentech

- `00-architektura.md`: `crawl_sample.py` nahradí `crawl_site.py`. Kontroly `seo.sitemap_urls_ok`, `seo.title`, `seo.meta_description` a `seo.h1_single` berou data z procházení.
- Profily platforem dostanou klíč `crawl.exclude` (URL, které mění stav) a `crawl.facet_params` (parametry filtrů).

## Otevřené otázky

- Je strop 2 000 stránek dobrý výchozí stav? Velké e-shopy mají desítky tisíc produktů, ale produktové stránky mají stejnou šablonu.
- Mají se externí odkazy ověřovat při každém běhu, nebo jen v `post` T+1?
- Staging za heslem (HTTP Basic) vyžaduje volbu `--auth`.
