# website-launch-check

Plugin pro Claude Code, který provede spuštění webu nebo e-shopu ve 3 fázích a ke každé vrátí report podle rolí (vývoj, SEO, analytika, e-shop, projektové řízení).

| Fáze | Co kontroluje |
| :-- | :-- |
| Příprava | přístupy k doméně, registr domény (RDAP), DNS a jeho snímek, TTL, poštovní a ověřovací záznamy, CAA, cílový server před přepnutím DNS, staging, inventář starých URL a mapa 301 |
| Den spuštění | šíření DNS, certifikát, HTTPS a www, přesměrování starých URL a stagingu, indexace, měření |
| Po spuštění | celý audit: indexace, sitemapa, canonical, hreflang, strukturovaná data, render v prohlížeči, Consent Mode v2 (`gcs`, `gcd`, `google_tag_data.ics`), lišta se souhlasem, procházení až 20 000 stránek, rozbité a zapomenuté odkazy, zbytky testovacího obsahu, PageSpeed |

Platformy s vlastním profilem: WordPress (včetně WooCommerce), Shoptet, Webflow. Ostatní weby dostanou obecné kontroly.

## Instalace

Potřebuješ Claude Code a [uv](https://docs.astral.sh/uv/) (`winget install astral-sh.uv`, na macOS `brew install uv`). Python a knihovny si uv stáhne sám.

```
/plugin marketplace add <adresa marketplace>
/plugin install website-launch-check@<marketplace>
```

Při prvním použití skill spustí `wlc doctor --fix` a stáhne Chromium pro Playwright (asi 130 MB).

Volitelně nastav proměnnou prostředí `GOOGLE_PSI_API_KEY`. Bez ní má PageSpeed Insights nízký denní limit.

## Organizace

Organizace je firma, pro kterou web spouštíš: má vlastní systém pro úkoly, úložiště, staging domény, podpis v patičce a kontroly navíc. Organizace je složka s `org.yaml` a `org.md`:

```
orgs/<id>/org.yaml        detekce (složky, platformy), staging, podpis, úpravy kontrol, probes
orgs/<id>/org.md          instrukce pro Clauda: úkoly, úložiště, komunikace
orgs/<id>/profiles/*.md   vlastní profily platforem (např. interní CMS)
```

Organizace může ležet:

- v pluginu ve složce `orgs/` (tak ji dostane celý tým), nebo
- mimo plugin ve složce z nastavení `org_dir` (zůstane jen na tvém počítači).

Skill vybere organizaci podle volby `--org`, pracovní složky, platformy, nebo výchozí hodnoty `default_org`. Formát popisuje `docs/spec/00-architektura.md`.

## Fork pro organizaci

Firma si udělá fork a přidá jen složku `orgs/<id>/`. Ostatní soubory ve forku neměň. Opravy obecné části patří sem do upstreamu, fork je jen stáhne:

```
git remote add upstream <adresa tohoto repozitáře>
git pull upstream main
```

Když fork mění jen vlastní složku, stažení proběhne bez konfliktů.

## Vývoj

```
uv sync
uv run pytest
uv run wlc audit https://example.com --no-crawl
```

Struktura: `src/wlc/` (kód), `src/wlc/data/` (katalog kontrol, profily, data o lištách a měřicích kódech), `skills/website-launch-check/` (skill pro Clauda), `docs/spec/` (specifikace).

## Licence

MIT
