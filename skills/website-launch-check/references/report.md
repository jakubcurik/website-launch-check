# Report kontroly spuštění

Report vychází z `report-draft.md`, který vytvoří `wlc report`. Koncept má souhrn podle rolí a nálezy podle rolí. Ty doplníš 3 věci.

## 1. Tři nejdůležitější kroky

Pod tabulku souhrnu napiš číslovaný seznam. Každý krok má roli, akci a místo:

1. Vývoj: vypni zákaz indexace. Nastavení → Zobrazování → Dostupnost pro vyhledávače.
2. Analytika: přidej do GTM šablonu souhlasu. Výchozí stav se teď nenastavuje.
3. SEO: doplň přesměrování 301 pro 14 starých URL. Seznam je v `links.csv`.

Pořadí: nejdřív kritické nálezy, které blokují spuštění nebo kazí data. Potom kritické nálezy ostatní. Potom k řešení.

## 2. Vizuální kontrola

Pod sekci Vývoj přidej tabulku z prohlédnutých screenshotů:

| Stránka | Desktop | Mobil | Poznámka |
| :-- | :-- | :-- | :-- |
| Home | ✅ | ⚠️ | Menu na mobilu překrývá logo. |

## 3. Kontext

- Pokud profil platformy v sekci „Známé problémy při spuštění“ popisuje nalezený problém, připoj k nálezu jednu větu s příčinou.
- Odpovědi na otázky „ověř ručně“ zapiš k otázce: ✅ potvrzeno, ❌ problém, ❓ bez odpovědi.

## Formulace

- Nález: co je špatně, kde, dopad. „Home má noindex. Vyhledávače web nezaindexují.“
- Oprava: rozkaz a místo. „Vypni zákaz indexace v administraci.“
- Nejistota: „Neověřeno, render neproběhl (timeout).“
- Nepiš obecné rady bez místa a hodnoty.
