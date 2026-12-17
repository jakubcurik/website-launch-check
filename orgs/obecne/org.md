# Organizace: obecná

Tato organizace platí pro audit bez vazby na konkrétní firmu. Nemá systém úkolů ani podpis v patičce.

## Kam ukládat

- Report zapiš do pracovní složky jako `launch-report-<doména>-<datum>.md`.
- Stav projektu (fáze, snímek DNS, mapa 301, historie běhů) je v `~/.cache/website-launch-check/<doména>/`.
- Hesla nikdy nezapisuj do reportu, stavu ani do odpovědi.

## Úkoly a komunikace

- Systém úkolů není napojený. Na konci fáze nabídni krátké shrnutí, které si uživatel vloží, kam potřebuje.
- Shrnutí má nejvýš 10 řádků: výsledek jednou větou, blokery (co, kdo, do kdy), co je ověřené, cesta k reportu.
- Zprávu klientovi o chybějících přístupech jen připrav. Neodesílej ji.

## Otázky pro tým

Na začátku fáze `pre` se jednou zprávou zeptej:

1. Kdo spravuje doménu a DNS? Má tým přístup, nebo změnu udělá klient?
2. Kdy přesně se spouští a kdo je na příjmu?
3. Kdo vlastní účty GA4, GTM, Search Console a Ads?
4. Jde o redesign? Pokud ano, kde je mapa přesměrování 301?
5. Na jaký e-mail mají chodit formuláře?

Pokud firma používá vlastní systém úkolů nebo podpis v patičce, navrhni založit vlastní složku organizace (`org.yaml` a `org.md`).
