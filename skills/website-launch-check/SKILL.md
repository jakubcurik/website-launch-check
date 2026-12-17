---
name: website-launch-check
description: Kontrola spuštění webu nebo e-shopu ve 3 fázích. Příprava (přístupy k doméně a DNS, snímek DNS, inventář starých URL, audit stagingu), den spuštění (přepnutí DNS, certifikát, přesměrování, indexace, měření) a kontrola po spuštění (celý audit, procházení webu, odkazy, Consent Mode, rychlost). Rozpozná platformu (WordPress, Shoptet, Webflow a profily organizací) a vrátí report podle rolí. Použij, když uživatel spouští, předává nebo migruje web, chystá pre-launch nebo post-launch kontrolu, řeší „neměří GA na novém webu“, „web je spuštěný, zkontroluj ho“, změnu DNS nebo redesign.
---

# Kontrola spuštění webu

Skill provede projekt spuštěním webu ve 3 fázích. Skripty dělají kontroly a vrací fakta v `results.json`. Ty z nich píšeš report a komunikaci. Nic si nedomýšlej: co skript neověřil, je „ověř ručně“.

## Spuštění skriptů

Všechny příkazy spouštěj přes Bash takto (dál zkráceně `wlc`):

```bash
UV_PROJECT_ENVIRONMENT="$HOME/.cache/website-launch-check/venv" \
WLC_DEFAULT_ORG="${user_config.default_org}" WLC_ORG_DIRS="${user_config.org_dir}" \
uv run --frozen --project "${CLAUDE_PLUGIN_ROOT}" wlc <příkaz>
```

- Při prvním použití na počítači spusť `wlc doctor --fix`. Pokud chybí `uv`, řekni uživateli, ať ho nainstaluje (`winget install astral-sh.uv`, macOS `brew install uv`), a skonči.
- Audit trvá 1 až 10 minut. Audit s procházením webu nad 500 stránek spusť na pozadí (`run_in_background`).
- Výstup příkazu `audit` je krátké JSON shrnutí s cestou k `results.json`. Celý `results.json` čti po částech, je velký.

Příkazy:

| Příkaz | K čemu |
| :-- | :-- |
| `wlc detect <url>` | platforma, doplňky, organizace |
| `wlc audit <url> --phase pre\|launch\|post [volby]` | audit dané fáze |
| `wlc inventory <stará-url> --for-domain <nová-doména>` | inventář URL starého webu pro mapu 301 |
| `wlc report <results.json>` | koncept reportu `report-draft.md` |
| `wlc state <doména>` | složka stavu projektu a poslední běhy |

Volby auditu: `--stage staging`, `--type web|eshop`, `--platform`, `--org`, `--staging-url`, `--target-ip`, `--resolve host:ip`, `--auth user:heslo`, `--product-url`, `--old-domain`, `--page`, `--crawl-max N`, `--full`, `--no-render`, `--psi/--no-psi`, `--crawl/--no-crawl`, `--domain/--no-domain`.

## Postup

### 1. Kontext (jedna otázka)

Spusť `wlc detect <url>`. Potom se jednou zprávou zeptej jen na to, co nevíš:

- fáze: příprava, den spuštění, nebo po spuštění
- staging, nebo produkce. U přípravy i URL stagingu a IP cílového serveru, pokud je známá.
- typ webu, pokud ho detekce nepoznala (e-shop, nebo prezentační web)
- platforma, pokud má detekce jistotu `medium` nebo nižší
- organizace, pokud ji `detect` vrátil jako nejistou

### 2. Organizace

Shrnutí auditu obsahuje `instructions`: cesty k textům profilu platformy, typu webu a organizace (`org.md`). **Přečti `org.md` vybrané organizace před dalším krokem.** Popisuje systém pro úkoly, kam ukládat stav projektu, jak komunikovat s týmem a otázky navíc. Řiď se jím. Organizace `obecne` nemá systém pro úkoly a stav drží jen lokálně.

### 3. Fáze

**Příprava (`--phase pre`):**

1. `wlc audit <staging-url> --phase pre --stage staging` (audit stagingu, procházení, render)
2. `wlc audit <produkční-doména> --phase pre --no-render --no-crawl --domain` (doména, DNS, snímek DNS). Pokud produkční doména ještě nemá web, výsledky domény platí i tak.
3. Pokud jde o redesign: `wlc inventory <starý-web> --for-domain <nová-doména>`. Mapu přesměrování ulož jako `redirect-map.csv` (stará URL, nová URL) do složky stavu (`wlc state`).
4. Výsledek: rozhodnutí go / no-go a seznam blokerů s odpovědnou osobou. Chybějící přístupy jsou blokery.

**Den spuštění (`--phase launch`):** `wlc audit <doména> --phase launch --staging-url <url> --target-ip <ip>`. Spouštěj opakovaně, dokud nejsou kritické kontroly v pořádku. Uživateli piš jen změny proti minulému běhu.

**Po spuštění (`--phase post`):** `wlc audit <doména> --phase post` na T+1, T+7 a T+30 dní. Na T+1 přidej `--full` u menších webů do 5 000 stránek.

### 4. Vyhodnocení a report

1. Spusť `wlc report <results.json>`. Vznikne `report-draft.md` ve složce běhu.
2. Prohlédni screenshoty z renderu (cesty jsou v `results.json` u `dev.layout_visual` a `dev.footer_signature`). Rozbitý layout a nečitelný podpis zapiš jako nález.
3. Doplň do konceptu 3 nejdůležitější kroky (kdo, co, kde) a kontext z profilu platformy (sekce „Známé problémy při spuštění“).
4. Ulož report jako `launch-report-<doména>-<YYYY-MM-DD>-<fáze>.md` do pracovní složky a podle `org.md` i do úložiště organizace.
5. V chatu napiš jen: stav (go / no-go nebo počty nálezů), 3 nejdůležitější kritické nálezy a cestu k reportu.

Pravidla:

- **Nálezy beru jen z `results.json`.** Status `error` znamená, že kontrola neproběhla. Patří do „Nepodařilo se ověřit“, ne mezi chyby.
- **Otázky `manual` polož uživateli v jedné zprávě**, jako číslovaný seznam. Odpovědi zapiš do reportu.
- **Buď konkrétní:** „robots.txt, řádek 4: `Disallow: /`. Vypni zákaz indexace v administraci.“, ne „zkontrolujte robots.txt“. Postup opravy je v poli `fix`.
- **Hesla a tokeny nikdy nekopíruj** do reportu, komentářů ani chatu, ani když je najdeš v úkolech nebo dokumentech.
- Zápis do systému úkolů, odeslání zprávy nebo nahrání souboru dělej jen po souhlasu uživatele. Ukaž mu přesný text a cíl.

## Když něco chybí

- Detekce vrátila `generic` a `other`: web běží na platformě bez profilu. Audit proběhne s obecnými kontrolami. Řekni to uživateli.
- PageSpeed vrací chybu limitu: bez proměnné `GOOGLE_PSI_API_KEY` má Google nízký denní limit. Uživatel si klíč nastaví v proměnných prostředí.
- Web blokuje roboty (403, 429): procházení skončí dřív a výsledek to uvede. Zkus `--concurrency 1`.

## Další soubory

- `references/report.md`: struktura reportu a příklady formulací
- Profily platforem a katalog kontrol jsou v `src/wlc/data/` v kořeni pluginu. Specifikace v `docs/spec/`.
