# Specifikace platformy: <název>

Šablona pro `spec/<id>.md`. ID kontrol jsou z katalogu v `spec/00-architektura.md`. Každé tvrzení má důkaz: `soubor:řádek` u CMS s dostupným kódem, URL dokumentace nebo ověřeného webu u ostatních platforem. Co nejde ověřit, patří do části 10.

## 1. Rozpoznání platformy

Tabulka signálů seřazená od nejspolehlivějšího. Sloupce: typ signálu (`header`, `html`, `meta_generator`, `cookie`, `probe`), přesný vzor (regex nebo podřetězec), navržená váha (0 až 100), jestli ho jde na webu vypnout, důkaz.

Uveď, čím se platforma liší od podobných (WordPress od WooCommerce, Shoptet od jiných českých e-shopů).

## 2. Indexace a URL

Popiš, jak platforma řeší a kde se to nastavuje:

- `robots.txt`: jak vzniká, výchozí obsah, přepínač „neindexovat“, co vypíše při blokaci
- meta robots a `X-Robots-Tag`, globální noindex, staging domény
- sitemapa: URL, jak a kdy vzniká, co obsahuje a co ne
- canonical, hreflang, `x-default`
- přesměrování: HTTPS, www, lomítko na konci, přípony URL
- stránka 404 a režim údržby: jaký HTTP stav vrací

## 3. Měření a souhlas

- jak se vkládá GA4, GTM, Sklik, Heureka, Zboží, Meta Pixel
- lišta se souhlasem: vestavěná nebo plugin, CSS selektor tlačítka „přijmout vše“, cookie se souhlasem
- Consent Mode v2: posílá platforma `consent default/update`? S jakými klíči?
- dataLayer: názvy událostí pro e-shop, odchylky od standardu GA4

## 4. Strukturovaná data a sociální sítě

JSON-LD typy, které platforma generuje. OG a Twitter tagy.

## 5. Úpravy obecných kontrol

Tabulka: ID kontroly → úprava (`skip`, `severity`, `method`, `expect`, `note`) → důvod → důkaz. Jen kontroly, u kterých se platforma chová jinak než obecný web.

## 6. Kontroly navíc

Kontroly, které má smysl dělat jen na této platformě. Pro každou: navržené ID (`<platforma>.<nazev>`), role, URL, co se očekává (stav, regex, zakázaný regex), závažnost, text nálezu, důkaz.

## 7. Postupy oprav

Tabulka: ID kontroly → přesná cesta v administraci nebo konfiguraci, jak problém opravit.

## 8. Otázky pro kontrolu s člověkem

Otázky, které automat neověří a které jsou na této platformě typické. Nejvýš 8.

## 9. Známé problémy při spuštění

Chyby, které se na této platformě při spuštění opakují. Ke každé: příznak zvenku, příčina, jak ji audit pozná.

## 10. Neověřené a otevřené otázky

Co se nepodařilo ověřit a proč.
