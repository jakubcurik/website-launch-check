# Specifikace: obecná vrstva `generic`

Stav: návrh, 2026-12-17. Dokument doplňuje `spec/00-architektura.md`. Nepoužívá šablonu platformy, protože `generic` platí pro každý web.

Z dokumentu vzniknou datové soubory skriptů: katalog lišt se souhlasem, vzory měřicích požadavků, dekodér `gcs` a `gcd`, vzory staging domén a otisky platforem. Každé tvrzení má zdroj. Značka **[PW]** znamená, že jsem tvrzení ověřil Playwrightem (Chromium headless, IP v ČR, 2026-12-17) na uvedeném webu. Pomocné skripty z ověření jsou v `C:\Users\curik\Desktop\plocha\wlc-research\` (`probe.py`, `dom.py`, výstupy `out*.json`).

## 0. Nálezy, které mění `00-architektura.md`

Tři nálezy mění návrh kontroly ve vykresleném prohlížeči. Podrobnosti jsou v částech 1, 3 a 4.

1. **Výchozí user agent headless Chromia mění chování lišt.** S user agentem `HeadlessChrome` lišta Real Cookie Banner nevykreslila tlačítka a lišta na `usercentrics.com` souhlas sama udělila. GA4 tam poslal `gcs=G111` s `gcd` písmenem `r` bez kliknutí. S běžným user agentem Chrome poslal stejný web `gcs=G100` a `gcd=13p3p3p2p5l1` **[PW]**. `render_check.py` proto musí nastavit `user_agent` běžného Chrome. Jinak audit hlásí falešné kritické chyby.
2. **Volání `consent default` často v `window.dataLayer` není.** Lišty nasazené šablonou v GTM volají `setDefaultConsentState`, které do `dataLayer` nic nezapíše. Google tuto cestu doporučuje pro šablony [g3]. Na 3 ze 4 webů s aktivním Consent Mode jsem `consent default` v `dataLayer` nenašel, ale `google_tag_data.ics.usedDefault` byl `true` (rockwool.com, rossignol.com, simon42.com) **[PW]**. Kontrola `analytics.consent_mode_v2` proto musí číst `google_tag_data.ics.entries` a parametr `gcd`, ne `dataLayer`.
3. **Pravidla pro `gcs` nepokrývají 3 časté stavy.** Požadavek GA4 před souhlasem bez `gcs` a s `gcd` plným písmen `l` znamená, že Consent Mode neběží a GA4 zapisuje cookies (simon42.com: `_ga` před souhlasem) **[PW]**. Hodnoty `G101` a `G110` před souhlasem znamenají měření bez souhlasu (rossignol.com: `G101`) **[PW]**. Hodnota s pomlčkou, například `G11-`, znamená nenastavený typ souhlasu **[PW]**. Nová pravidla jsou v části 3.5.

## 1. Katalog lišt se souhlasem (CMP)

Skript rozpozná lištu podle skriptu, globálního objektu nebo kořene v DOM. Potom přijme souhlas v tomto pořadí:

1. Selektor z profilu platformy (`consent.accept_selector`).
2. JS API lišty, pokud ho tabulka uvádí. API nezávisí na vzhledu lišty.
3. CSS selektor z tabulky 1.2.
4. Záložní hledání tlačítka podle textu (část 1.3).

Před každým pokusem skript počká, až bude tlačítko viditelné, nejvýš 6 s. Playwright prochází otevřené shadow DOM sám, proto selektory fungují i u Usercentrics v3 **[PW]**.

### 1.1 Rozpoznání lišty

| CMP | Skript (podřetězec URL) | Globální objekt | Kořen v DOM | Zdroj |
| :-- | :-- | :-- | :-- | :-- |
| Cookiebot | `consent.cookiebot.com/uc.js`, `consent.cookiebot.eu/uc.js`, `consentcdn.cookiebot.com` | `Cookiebot` | `#CybotCookiebotDialog` | [c1], **[PW]** rockwool.com |
| CookieYes | `cdn-cookieyes.com/client_data/` | `getCkyConsent` | `.cky-consent-container` | [c2], [c13], **[PW]** cookieyes.com |
| Complianz (WP) | `/wp-content/plugins/complianz-gdpr/` | `complianz`, `cmplz_set_cookie` | `#cmplz-cookiebanner-container` | [c3], **[PW]** simon42.com |
| OneTrust | `cdn.cookielaw.org/scripttemplates/otSDKStub.js` | `OneTrust`, `OnetrustActiveGroups` | `#onetrust-banner-sdk`, `#onetrust-consent-sdk` | [c4], **[PW]** doodle.com |
| Didomi | `sdk.privacy-center.org/` | `Didomi` | `#didomi-host` | [c5], [c14], **[PW]** boursorama.com |
| Usercentrics v2 | `app.usercentrics.eu/browser-ui/latest/loader.js` | `UC_UI` | `#usercentrics-root` | [c6], **[PW]** dm.de |
| Usercentrics v3 | `web.cmp.usercentrics.eu/ui/loader.js` | `__ucCmp` | `aside#usercentrics-cmp-ui` (otevřený shadow DOM) | [c15], **[PW]** usercentrics.com |
| Iubenda | `cdn.iubenda.com/cs/iubenda_cs.js`, `cs.iubenda.com` | `_iub` | `#iubenda-cs-banner` | [c7], **[PW]** rossignol.com |
| Cookie Script | `cdn.cookie-script.com/s/` | `CookieScript` | `#cookiescript_injected` | [c8], **[PW]** bes.co.uk |
| Termly | `app.termly.io/resource-blocker/`, `app.termly.io/embed` | `Termly` | `#termly-code-snippet-support` | [c9], **[PW]** shortform.com |
| Klaro | `klaro.js`, `api.kiprotect.com` | `klaro`, `klaroConfig` | `.klaro` | [c10], **[PW]** heyklaro.com |
| Borlabs Cookie (WP) | `/wp-content/plugins/borlabs-cookie/` | `BorlabsCookie` | `#BorlabsCookieBox` (v2), `.brlbs-cmpnt-dialog` (v3) | [c11], **[PW]** kesselheld.de |
| Real Cookie Banner (WP) | `/wp-content/plugins/real-cookie-banner/` | `consentApi`, `realCookieBanner` | `div[consent-skip-blocker="1"]` | [c12], **[PW]** schweiztipps.ch |
| orestbida cookieconsent v2 | `cookieconsent.js` (často `cdn.jsdelivr.net/gh/orestbida/`) | `initCookieConsent` | `#cc--main`, `#cc_div` | [c16], **[PW]** czechwealth.cz |
| orestbida cookieconsent v3 | `vanilla-cookieconsent@3` | `CookieConsent` | `#cc-main` | [c17], [c18], **[PW]** bookboon.com |
| Google CMP (Funding Choices) | `fundingchoicesmessages.google.com/` | `googlefc`, `__tcfapi` | `.fc-consent-root` | [c19], **[PW]** hbr.org |
| Shoptet (vestavěná) | žádný, lišta je v HTML | `shoptet` | `.js-siteCookies`, `[data-testid="cookiesPopup"]` | **[PW]** classic.shoptet.cz |

Shoptet a SA platformy mohou mít globál `initCookieConsent`, ale vlastní lištu. Rozhodují kořen v DOM a profil platformy. Na `classic.shoptet.cz` existoval globál `initCookieConsent` bez lišty orestbida **[PW]**.

### 1.2 Přijetí souhlasu, cookie a Consent Mode v2

| CMP | Selektor „přijmout vše“ | JS API pro přijetí | Cookie / úložiště se souhlasem | Consent Mode v2 |
| :-- | :-- | :-- | :-- | :-- |
| Cookiebot | `#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll`, starší `#CybotCookiebotDialogBodyButtonAccept`, `#CybotCookiebotDialogBodyLevelButtonAccept` | `Cookiebot.submitCustomConsent(true, true, true)` [c1] | cookie `CookieConsent` | ano, certifikovaný partner Google [c20] |
| CookieYes | `.cky-consent-container [data-cky-tag="accept-button"]` | není ověřené | cookie `cookieyes-consent` | ano [c20] |
| Complianz | `.cmplz-cookiebanner .cmplz-accept` | není ověřené | cookies `cmplz_banner-status`, `cmplz_statistics`, `cmplz_marketing`, `cmplz_preferences` | ano [c20] |
| OneTrust | `#onetrust-accept-btn-handler` | není ověřené | cookies `OptanonConsent`, `OptanonAlertBoxClosed`, u TCF `eupubconsent-v2` | ano [c20] |
| Didomi | `#didomi-notice-agree-button` | `Didomi.setUserAgreeToAll()` [c14] | cookie `euconsent-v2`, `didomi_dcs` (nahrazuje `didomi_token`) [c14] | ano [c20] |
| Usercentrics v2 | `[data-testid="uc-accept-all-button"]` (neověřeno) | `UC_UI.acceptAllConsents()` [c6] | localStorage `uc_settings` | ano [c20] |
| Usercentrics v3 | `#usercentrics-cmp-ui [data-action-type="accept"]` | `__ucCmp.acceptAllConsents()`, potom `__ucCmp.saveConsents('EXPLICIT')` [c15] | localStorage `ucData`, `ucString` | ano [c20] |
| Iubenda | `.iubenda-cs-accept-btn` | není ověřené | cookie `_iub_cs-<ID webu>` | ano [c20] |
| Cookie Script | `#cookiescript_accept` | není ověřené | cookie `CookieScriptConsent` | ano [c20] |
| Termly | `[data-tid="banner-accept"]` | není ověřené | localStorage `TERMLY_API_CACHE` | ano [c20] |
| Klaro | `.klaro .cookie-notice .cm-btn-success`, v modálu `.klaro .cm-btn-accept-all` | není ověřené | cookie `klaro` (název jde změnit) | jen přes GTM podle návodu [c21] |
| Borlabs Cookie | v3 `.brlbs-btn-accept-all`, v2 `a[data-cookie-accept-all]` | není ověřené | cookie `borlabs-cookie` | ano od verze 3.0 [c22] |
| Real Cookie Banner | `div[consent-skip-blocker="1"] a[role="button"][id]` (jediný odkaz s `id`, třídy jsou hashované) | dokumentované API pro přijetí jsem nenašel | cookies `real_cookie_banner-v:3_blog:1_path:<hash>`, `…-tcf`, `…-gcm` | ano, zapíná se v nastavení [c23] |
| orestbida v2 | `#c-p-bn` (primární tlačítko, role jde nastavit), v modálu nastavení `#s-all-bn` | instance není globální | cookie `cc_cookie` | jen ruční kód [c18] |
| orestbida v3 | `#cc-main .cm__btn[data-role="all"]` | `CookieConsent.acceptCategory('all')` [c17] | cookie `cc_cookie` [c18] | jen ruční kód, návod [c24] |
| Google CMP | `.fc-cta-consent` | není ověřené | cookies `FCCDCF`, `FCNEC`, TCF přes `__tcfapi` | ano, Google |
| Shoptet | `[data-testid="buttonCookiesAccept"]` = `.js-cookiesConsentSubmit[value="all"]` | není ověřené | cookie `CookiesConsent` | vlastní řešení, viz poznámka |

Všechny selektory v tabulce kromě Usercentrics v2 jsem ověřil kliknutím **[PW]**. Po kliknutí vznikla cookie se souhlasem a odešly měřicí požadavky.

Poznámky k vyhodnocení:

- **Shoptet** zapíše do `dataLayer` vlastní objekt `{"cookie_consent": {"marketing": "denied", "analytics": "denied"}}`. Po souhlasu přidá `{"cookie_consent": {...granted}, "event": "cookie_consent"}`. Zároveň přepne Sklik retargeting z `consent=0` na `consent=1` **[PW]**. Demo e-shop neměl Google tag, proto `consent default` na Shoptetu jsem neověřil. Patří to do specifikace `shoptet`.
- **CMP s TCF** (OneTrust, Didomi, Google CMP, Complianz, Real Cookie Banner) zapisují řetězec TCF do cookie `euconsent-v2` nebo `eupubconsent-v2` **[PW]**. Skript ho nemusí dekódovat. Stačí zapsat, že existuje.
- **Cookie se souhlasem před kliknutím** neznamená chybu. Cookie Script a CookieYes zapíšou cookie hned při načtení **[PW]**. Rozhoduje obsah, ne existence.

### 1.3 Záložní hledání podle textu

Pokud selektory selžou, skript hledá viditelné `button`, `a[role=button]` nebo `[role=button]` s textem podle regexu (bez rozlišení velikosti písmen):

```
^\s*(přijmout( vše| všechny( cookies)?)?|souhlasím( se vším)?|povolit (vše|všechny( cookies)?)|rozumím a přijímám|prijať všetko|súhlasím|accept( all( cookies)?)?|allow all( cookies)?|i agree|agree|alle akzeptieren|alle zulassen|tout accepter)\s*$
```

Texty jsou z lišt ověřených výše: „Přijmout vše a zavřít“ (Usercentrics), „Souhlasím“ (Shoptet), „Alle akzeptieren“ (Real Cookie Banner), „Tout accepter“ (Didomi) **[PW]**. Regex je návrh. Kliknutí podle textu skript v `results.json` označí jako `method: "text"`, aby Claude výsledek zkontroloval na screenshotu.

### 1.4 Požadavky na render

- **User agent:** Nastav běžný Chrome pro Windows, například `Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/<verze>.0.0.0 Safari/537.36`. Důvod je v části 0, bod 1. Changelog Real Cookie Banner uvádí nastavení „accept all for bots“ [c12]. To vysvětluje jeden ze dvou případů.
- **Země:** Zapiš zemi výstupní IP do `results.json`, například z `https://www.cloudflare.com/cdn-cgi/trace` (`loc=`). Výchozí stav souhlasu se může lišit podle regionu [g2]. Audit z IP mimo EHP vyhodnotí lištu jinak.
- **Jazyk a čas:** `locale="cs-CZ"`, `timezone_id="Europe/Prague"`. Lišty podle toho volí jazyk tlačítek **[PW]**.

## 2. Měřicí a reklamní požadavky

Skript zařadí každý požadavek podle regexu na URL. Hostitele u Google služeb nestačí porovnat, protože server-side GTM a Google tag gateway posílají data přes doménu webu [g4]. Rozhoduje cesta a parametry.

| Nástroj | Regex URL (návrh) | ID v požadavku | Souhlas v požadavku | Zdroj |
| :-- | :-- | :-- | :-- | :-- |
| GTM loader | `/gtm\.js\?(.*&)?id=GTM-[A-Z0-9]+` (libovolný host) | `id=GTM-…` | žádný | [g3], **[PW]** |
| Google tag (gtag.js) | `/gtag/js\?(.*&)?id=(G|AW|GT|DC)-[A-Z0-9]+` | `id=` | žádný | **[PW]** cookieyes.com (`GT-TQKCLGND`) |
| GA4 hit | cesta `/g/collect` a parametr `tid=G-` (libovolný host) | `tid=G-XXXXXXXXXX` | `gcs`, `gcd`, `npa`, `dma`, `dma_cps` | [g1], **[PW]** |
| Google Ads remarketing | `googleads\.g\.doubleclick\.net/pagead/viewthroughconversion/\d+/`, `google\.[a-z.]+/pagead/1p-user-list/\d+/`, `google\.com/rmkt/collect/\d+/` | číslo v cestě = `AW-<číslo>` | `gcd`, `npa`, `dma`, `dma_cps` | **[PW]** rockwool.com, czechwealth.cz |
| Google Ads, consent ping | `google\.com/ccm/collect`, `pagead2\.googlesyndication\.com/ccm/collect` | `tid=AW-…` | `gcd`, `npa`, `ep.ads_data_redaction` | [g1], **[PW]** |
| Google Ads konverze | `googleadservices\.com/pagead/conversion` | číslo v cestě | `gcs`, `gcd` | [t1] (jen skript), jinak neověřeno |
| Meta Pixel | skript `connect\.facebook\.net/[a-z_A-Z]+/fbevents\.js`, konfigurace `connect\.facebook\.net/signals/config/\d+`, hit `facebook\.com/tr/?\?` | `id=<pixel ID>` u hitu, číslo v cestě u konfigurace | v URL žádný, souhlas řídí `fbq('consent','revoke'|'grant')` | [t2], **[PW]** |
| Sklik retargeting (rc.js) | skript `c\.seznam\.cz/js/rc\.js`, hit `c\.seznam\.cz/retargeting\?` | `id=<rtgId>` | `consent=0` nebo `consent=1` | [t3], **[PW]** classic.shoptet.cz, czechwealth.cz |
| Sklik a Zboží konverze (rc.js) | skript `c\.seznam\.cz/js/rc\.js`, volání `window.rc.conversionHit({...})` | `id`, `zboziId` v konfiguraci | `consent: 0|1` v konfiguraci | [t4], [t5] |
| Seznam identity | `h\.seznam\.cz/(udid|sid)` | žádné | žádný | **[PW]** |
| Seznam Event Measurement (SEM) | skript `l\.seznam\.cz/sul\.js\?id=` | `id=<SEM ID>` | přes IAB TCF, jinak `SEM('updateConsent', {consent_mode: {...}})` | [t6], [t7] |
| Heureka měření konverzí (nové) | skript `heureka\.(cz|sk)/ocm/sdk\.js\?version=2&page=(product_detail|thank_you)`, data `harvester\.ocm\.heureka\.group` | API klíč ve volání `heureka('authenticate', …)` | skript souhlas řídí sám, cookie `hg_ocm_id` | [t8] |
| Heureka konverze přes GTM šablonu | `europe-west3-heu-one-conv-measure-prod\.cloudfunctions\.net/harvest` | `ak` v parametru `d` | cookie `ocm_consent`, klíč `oc` v datech | [t9] |
| Heureka Ověřeno zákazníky | server-server `api.heureka.cz/shop-certification/v2/` | API klíč | v prohlížeči není vidět | [t10] |
| Zboží konverze, backend | server-server `www.zbozi.cz/action/<SHOP_ID>/conversion/backend` | `SHOP_ID` | v prohlížeči není vidět | [t5] |
| Hotjar | `static\.hotjar\.com/c/hotjar-\d+\.js`, nově `static\.hj\.contentsquare\.net/c/csq-\d+\.js` | `hjid` v názvu souboru | žádný | [t11], [t12] |
| Microsoft Clarity | skript `clarity\.ms/tag/[a-z0-9]+`, hit `[a-z]\.clarity\.ms/collect` | ID projektu v cestě | v URL neověřeno, API `clarity('consentv2', {ad_Storage, analytics_Storage})` | [t13], **[PW]** |
| TikTok Pixel | skript `analytics\.tiktok\.com/i18n/pixel/events\.js\?sdkid=`, hit `analytics\.tiktok\.com/api/v2/pixel` | `sdkid=<ID>` | v URL neověřeno, API `ttq.holdConsent()`, `ttq.grantConsent()`, `ttq.revokeConsent()` | [t14], **[PW]** |
| LinkedIn Insight | skript `snap\.licdn\.com/li\.lms-analytics/insight\.min\.js`, hit `px\.ads\.linkedin\.com/collect` | `pid=<partner ID>` | v URL neověřeno | **[PW]** rockwool.com |

Poznámky k vyhodnocení:

- **GA4 přes `stats.g.doubleclick.net/g/collect`** je kopie hitu pro Google signály. Nemá parametr `en` **[PW]**. Kontrola `analytics.duplicate_tags` ji nesmí počítat jako druhé měření.
- **GA4 posílá dávky událostí metodou POST.** Parametr `en` pak je v těle požadavku, ne v URL. Skript proto čte i `request.post_data` a dělí ho po řádcích.
- **GA4 přes vlastní doménu:** `sstm.rossignol.com`, `ssa.om.dm.de`, `sst.usercentrics.com` jsou server-side GTM **[PW]**. Google tag gateway používá cestu na doméně webu, například `/metrics/` [g4]. Na bes.co.uk ji prozradil parametr `scrsrc=metrics.bes.co.uk` **[PW]**.
- **Meta Pixel:** Hit `facebook.com/tr` jsem v testu nezachytil, jen `fbevents.js` a konfiguraci. Spolehlivější důkaz aktivního pixelu je cookie `_fbp` **[PW]**. Cookie `_fbp` před souhlasem je nález pro `analytics.consent_default_denied`.
- **Sklik:** Parametr `consent` je povinný od 1. 8. 2024 [t3]. Hit `c.seznam.cz/retargeting` s `consent=1` před souhlasem je kritický nález pro `eshop.cz_conversions`. Hit bez parametru `consent` je také chyba [t3].
- **Heureka:** Starý skript `im9.cz/js/ext/1-roi-async.js` jsem v oficiální nápovědě nenašel. Nová nápověda ho nahrazuje skriptem `ocm/sdk.js` [t8]. Nález starého skriptu proto označ jako 🟡 „zastaralý kód“.
- **Ověřeno zákazníky** a backend konverze Zboží běží ze serveru. Audit je zvenku neověří. Patří do otázek pro člověka.

## 3. Parametry `gcs` a `gcd`

`gcs` nese jen `ad_storage` a `analytics_storage`. `gcd` nese všechny 4 typy souhlasu a k tomu, jestli stav vznikl výchozím nastavením (`default`) nebo aktualizací (`update`) [g1], [s1]. Google tyto parametry nedokumentuje do detailu a může je změnit [s1]. Tag Assistant je proto konečný arbitr [s1], [s3].

### 3.1 `gcs`

Formát je `G1xy`. `x` je `ad_storage`, `y` je `analytics_storage`. `1` = granted, `0` = denied [s1], [s2].

| Hodnota | `ad_storage` | `analytics_storage` | Zdroj |
| :-- | :-- | :-- | :-- |
| `G100` | denied | denied | [s1] |
| `G110` | granted | denied | [s1] |
| `G101` | denied | granted | [s1] |
| `G111` | granted | granted | [s1] |
| `-` na místě `x` nebo `y` | typ souhlasu není nastavený | | [s3], **[PW]** `G11-` na simon42.com a hbr.org |
| parametr chybí | Consent Mode pro tento hit neběží | | **[PW]** simon42.com, hbr.org |

`G100` vznikne jen v režimu Advanced. V režimu Basic se před souhlasem nepošle nic [s1], [g2].

### 3.2 Struktura `gcd`

Zdroje popisují formát `1<N><ad_storage><N><analytics_storage><N><ad_user_data><N><ad_personalization><konec>` [s1], [s4]. `<N>` jsou oddělovače a koncové znaky nesou další informace, které stav souhlasu nemění [s3]. Všechny zachycené hodnoty měly 12 znaků, například `13r3rPr2r5l1` **[PW]**. Na místě oddělovače se objevila i velká písmena `P` a `X` **[PW]**.

Pravidlo pro skript: písmena pro 4 typy souhlasu jsou na indexech 2, 4, 6 a 8 (od nuly). Ostatní znaky skript ignoruje. Regex dělení podle písmen nepoužívej, protože oddělovač může být písmeno.

| Index | Typ souhlasu |
| :-- | :-- |
| 2 | `ad_storage` |
| 4 | `analytics_storage` |
| 6 | `ad_user_data` |
| 8 | `ad_personalization` |

Znak na indexu 10 (v testu vždy `l`) a koncové číslice jsem neidentifikoval. Patří do části 7.

### 3.3 Písmena v `gcd`

Písmena tvoří mřížku 3 × 3. Řádek je výchozí stav, sloupec je aktualizace [s1], [s5].

| výchozí stav \ aktualizace | žádná | denied | granted |
| :-- | :-- | :-- | :-- |
| nenastaveno | `l` | `m` | `n` |
| denied | `p` | `q` | `r` |
| granted | `t` | `u` | `v` |

Tabulka pro implementaci:

| Písmeno | `default` | `update` | Výsledný stav |
| :-- | :-- | :-- | :-- |
| `l` | — | — | nenastaveno |
| `m` | — | denied | denied |
| `n` | — | granted | granted |
| `p` | denied | — | denied |
| `q` | denied | denied | denied |
| `r` | denied | granted | granted |
| `t` | granted | — | granted |
| `u` | granted | denied | denied |
| `v` | granted | granted | granted |

Velké písmeno na indexu 2, 4, 6 nebo 8 nese příznak, který Google nedokumentuje [s3]. Skript ho převede na malé, výsledek označí jako nejistý a do reportu dá poznámku. Neznámý znak vrátí stav `error`, ne `fail`.

### 3.4 Příklady ze zachycených webů

| Web | Fáze | `gcs` | `gcd` | Čtení |
| :-- | :-- | :-- | :-- | :-- |
| usercentrics.com (běžný UA) | před | `G100` | `13p3p3p2p5l1` | vše denied výchozím stavem, správně |
| rockwool.com | po | `G111` | `13r3rPr2r5l1` | denied → granted, správně (před souhlasem GA4 nic neposlal) |
| czechwealth.cz | před | `G111` | `13t3tPt2t5l1` | granted už výchozím stavem, měří bez souhlasu |
| rossignol.com | před | `G101` | `13p3t3p2p7l1` | `analytics_storage` granted výchozím stavem |
| simon42.com | před | chybí | `13l3l3l2l1l1` | Consent Mode neběží, `_ga` vznikla před souhlasem |
| simon42.com | po | `G11-` | `13n3l3n2n5l1` | jen aktualizace bez výchozího stavu, `analytics_storage` nenastaveno |

Všechny řádky **[PW]**.

### 3.5 Návrh nových pravidel pro `00-architektura.md`

Pravidla nahrazují seznam „Vyhodnocení souhlasu podle `gcs`“. Vyhodnocují se na hitech GA4 a Google Ads zvlášť pro fázi před souhlasem a po souhlasu.

Před souhlasem:

| Stav | Výsledek | Kontrola |
| :-- | :-- | :-- |
| žádný hit GA4 ani Ads | `pass`, poznámka „Basic, nebo tag čeká na souhlas“ | `analytics.consent_default_denied` |
| `gcs=G100` a všechna 4 písmena `gcd` jsou `p` | `pass` | `analytics.consent_default_denied`, `analytics.consent_mode_v2` |
| `gcs` chybí a písmena `gcd` jsou `l` | 🔴 `fail`: Consent Mode neběží | `analytics.consent_default_denied` |
| `gcs` je `G101`, `G110` nebo `G111` | 🔴 `fail`: měří bez souhlasu | `analytics.consent_default_denied` |
| některé písmeno je `t` | 🔴 `fail`: výchozí stav granted | `analytics.consent_default_denied` |
| `ad_storage` a `analytics_storage` jsou `p`, ale `ad_user_data` nebo `ad_personalization` je `l` | 🔴 `fail`: Consent Mode v1 | `analytics.consent_mode_v2` |
| písmeno `r`, `n` nebo `v` bez kliknutí | 🔴 `fail`, ale nejdřív ověř user agent (část 1.4) | `analytics.consent_default_denied` |

Po kliknutí na „přijmout vše“:

| Stav | Výsledek | Kontrola |
| :-- | :-- | :-- |
| `G111` a písmena `r` nebo `v` | `pass` | `analytics.ga4_hit_sent` |
| `G111` a písmena `n` | 🟡 `warn`: lišta posílá jen `update` bez výchozího stavu | `analytics.consent_mode_v2` |
| `gcs` obsahuje `-` | 🟡 `warn`: lišta nenastavuje některý typ souhlasu | `analytics.consent_mode_v2` |
| písmena `q`, `m` nebo `p` | 🔴 `fail`: lišta po souhlasu neposlala granted. Ověř na screenshotu, že klik proběhl. | `analytics.ga4_hit_sent` |
| žádný hit GA4 | 🔴 `fail`, pokud stránka má GTM nebo GA4 | `analytics.ga4_hit_sent` |

Pokud hit GA4 chybí, ale existuje hit Google Ads, vyhodnoť stejná pravidla na `gcd` z Ads. Ads `gcs` často nemá, `gcd` ano **[PW]**.

## 4. Consent Mode v2 ve `dataLayer` a v `google_tag_data.ics`

Spolehlivý zdroj stavu souhlasu je `window.google_tag_data.ics`, ne `window.dataLayer`. Do `dataLayer` se dostane jen volání `gtag('consent', …)`. Šablony GTM volají `setDefaultConsentState` a `updateConsentState`, které tam nic nezapíšou [g3], **[PW]**.

### 4.1 Tvar záznamu v `dataLayer`

Funkce `gtag()` vloží do `dataLayer` objekt `arguments`, ne pole [g2]. V JSON vypadá jako `{"0": "consent", "1": "default", "2": {...}}`. Skript ho pozná a převede takto:

```js
(window.dataLayer || []).map(e =>
  Object.prototype.toString.call(e) === '[object Arguments]'
    ? {args: Array.from(e)} : {obj: e});
```

Zachycený příklad z czechwealth.cz **[PW]**:

```json
{"args": ["consent", "default", {"analytics_storage": "granted", "ad_storage": "granted",
 "ad_user_data": "granted", "ad_personalization": "granted", "personalization_storage": "granted",
 "functionality_storage": "granted", "security_storage": "granted", "wait_for_update": 500}]}
```

Stejným tvarem přijdou `["set", "ads_data_redaction", true]` a `["set", "url_passthrough", true]` [g2]. Volání s regionem má v objektu klíč `region`, například `["CZ", "SK"]` [g2].

### 4.2 Struktura `google_tag_data.ics`

Objekt je interní a nedokumentovaný. Struktura níže je zachycená **[PW]** na 4 webech se shodnými klíči.

| Klíč | Typ | Význam |
| :-- | :-- | :-- |
| `entries` | objekt | klíč = typ souhlasu, hodnota = stav (tabulka níže) |
| `usedDefault` | bool | proběhlo výchozí nastavení |
| `usedUpdate` | bool | proběhla aktualizace |
| `active` | bool | Consent Mode je aktivní |
| `usedDeclare`, `usedImplicit`, `accessedDefault`, `accessedAny` | bool | interní příznaky, význam neověřený |
| `wasSetLate` | bool | podle názvu výchozí stav přišel pozdě, význam neověřený |
| `waitPeriodTimedOut` | bool | podle názvu vypršel `wait_for_update`, význam neověřený |

Záznam v `entries[<typ>]`:

| Klíč | Hodnota |
| :-- | :-- |
| `default` | `true` = granted, `false` = denied, chybí = výchozí stav nenastavený |
| `update` | `true` = granted, `false` = denied, chybí = bez aktualizace |
| `implicit`, `quiet` | interní příznaky |

Příklad z rockwool.com před souhlasem **[PW]**: `"ad_user_data": {"implicit": true, "default": false, "quiet": false}`. Po souhlasu přibude `"update": true`.

Pravidla pro skript:

- Výsledný stav typu je `update`, pokud existuje, jinak `default`.
- Consent Mode v2 je nastavený, pokud `entries.ad_user_data.default` a `entries.ad_personalization.default` existují.
- Klíče, které nejsou typ souhlasu, ignoruj. Na czechwealth.cz vznikl záznam `wait_for_update`, protože web ho poslal v příkazu `update` **[PW]**.
- `google_tag_data` chybí, pokud stránka nenačetla žádný Google tag. Na Shoptet demu bez GA chyběl **[PW]**.

### 4.3 Pasti

- **Výchozí stav po `config`:** Google vyžaduje `consent default` před každým příkazem, který posílá data (`config`, `event`) [g2]. Pozdní výchozí stav Tag Assistant hlásí jako „A tag read consent state before a default was set“ [g5]. V `ics` to nejspíš ukazuje `wasSetLate`. Ověřené to není.
- **`wait_for_update`:** Asynchronní lišta dostane zadaný počet milisekund na `update`, než tagy odešlou data [g2]. Hodnota 500 je běžná [g2]. Bez ní odejde první hit s výchozím stavem, i když uživatel souhlasil už dřív.
- **Výchozí stav podle regionu:** Příkaz s `region` platí jen pro návštěvníky z regionu. Příkaz bez `region` platí pro ostatní. Konkrétnější region vyhraje [g2]. Audit z IP mimo EHP proto uvidí jiný výchozí stav.
- **Update přes `gtag` v GTM:** Google upozorňuje, že `gtag('consent','update')` v GTM se zařadí za ostatní zprávy a nemusí se zpracovat před další událostí [g2]. Doporučuje `updateConsentState` [g2].
- **Update těsně před opuštěním stránky:** Prohlížeč může zrušit požadavky odeslané při odchodu ze stránky [g2]. Lišta, která po kliknutí hned přesměruje, ztratí hit po souhlasu.
- **CMP v GTM šabloně:** Viz úvod části 4. Kontrolu `analytics.consent_mode_v2` vyhodnoť z `ics` a `gcd`. Hledání v `dataLayer` dej jen jako důkaz navíc.

## 5. Staging a vývojové domény

Kontrola `dev.staging_leak` hledá cizí hosty v odkazech, ne v souborech z CDN. Platformy servírují soubory z vlastních domén legitimně (`cdn.myshoptet.com`, `cdn.shopify.com`, `static.golemos.com`) **[PW]**.

### 5.1 Kde hledat

| Místo | Závažnost nálezu |
| :-- | :-- |
| `<link rel="canonical">`, `hreflang`, `og:url` | 🔴 |
| `<loc>` v sitemapě, `Sitemap:` v `robots.txt` | 🔴 |
| `<a href>`, `action` formulářů | 🔴 |
| `url` a `@id` v JSON-LD | 🟡 |
| `src` skriptů, obrázků a stylů | 🟡, pokud host není na seznamu CDN v 5.3 |

### 5.2 Vzory domén

| Regex hostu | Platforma nebo nástroj | Zdroj |
| :-- | :-- | :-- |
| `\.webflow\.io$` | Webflow staging | [d1] |
| `^\d+\.myshoptet\.com$` | Shoptet, dočasná adresa e-shopu | [d2], **[PW]** odkazy `774474.myshoptet.com` na classic.shoptet.cz |
| `\.myshopify\.com$` | Shopify | [p1] |
| `\.wixsite\.com$` | Wix | neověřeno |
| `\.squarespace\.com$` | Squarespace | neověřeno |
| `\.wpengine\.com$`, `\.wpenginepowered\.com$` | WP Engine | [d3] |
| `\.kinsta\.cloud$` (`stg-`, `env-`, `staging-`) | Kinsta | [d4] |
| `\.vercel\.app$` | Vercel | [d5] |
| `\.netlify\.app$` | Netlify | [d6] |
| `\.pages\.dev$`, `\.workers\.dev$` | Cloudflare | [d7] |
| `\.ddev\.site$` | DDEV | [d8] |
| `\.lndo\.site$` | Lando | neověřeno |
| `\.(local|test|localhost)$`, `^localhost$` | lokální vývoj | konvence |
| `^127\.0\.0\.1$`, `^\d{1,3}(\.\d{1,3}){3}$` | adresa IP místo domény | konvence |
| `\.(github\.io|herokuapp\.com|onrender\.com|fly\.dev|web\.app|firebaseapp\.com)$` | hostingy pro náhledy | neověřeno |
| `\.ngrok(-free)?\.(io|app)$` | tunel | neověřeno |

### 5.3 Hosty, které nejsou únik

`cdn.myshoptet.com`, `cdn.shopify.com`, `static.golemos.com`, `*.s1.eshop-rychle.cz` (styly), `matomo.eshop-rychle.cz`, `static.wixstatic.com`, `static.parastorage.com`, `static1.squarespace.com` **[PW]**. Seznam je výchozí, profil platformy ho doplní.

### 5.4 Obecné heuristiky

1. **Štítek v subdoméně:** host má stejnou registrovanou doménu jako produkce a první štítek odpovídá `^(dev|devel|develop|test|testing|stage|staging|stg|preprod|pre-prod|uat|qa|demo|beta|preview|new|novy|old|stary|web2|www2)\d*$`. Příklad: `dev.klient.cz` na `klient.cz`.
2. **Port v URL:** absolutní URL s portem jiným než 80 a 443.
3. **Jiné schéma:** `http://` odkaz na produkční host je nález `seo.canonical_host_match`, ne únik stagingu.
4. **Ruční seznam:** volba `--staging-host <host>` přidá konkrétní staging doménu projektu. Agentura ji zná, automat ne.
5. **Chráněný staging:** odkaz na host, který vrací 401, je skoro jistě staging. Skript to ověří jedním požadavkem HEAD na každý podezřelý host.

## 6. Otisky dalších platforem

Otisk slouží jen pro větu „nejspíš X“ v reportu. Profil tyto platformy nemají, proto audit poběží jako `generic`. Signály jsou seřazené od nejspolehlivějšího.

| Platforma | Signály (typ: vzor) | Zdroj |
| :-- | :-- | :-- |
| Shopify | `header`: `powered-by: Shopify`. `html`: `cdn.shopify.com`, `Shopify.theme`. `cookie`: `_shopify_y`, `_shopify_essential` | [p1], **[PW]** allbirds.com, nothing.tech |
| Wix | `header`: `x-wix-request-id`. `meta_generator`: `Wix.com Website Builder`. `html`: `static.parastorage.com` | [p2], **[PW]** wix.com |
| Squarespace | `header`: `Server: Squarespace`. `html`: `static1.squarespace.com`, `SQUARESPACE_CONTEXT` | [p1], **[PW]** squarespace.com |
| Upgates | `cookie`: `UPGATES_PHPSESSID`. `html`: globál `upgates`. `meta`: `web_author` = `UPgates` | [p3], **[PW]** upgates.cz |
| Eshop-rychlé | `cookie`: `GOLEMOS_MASTER_SESSID`. `html`: `static.golemos.com`, `.s1.eshop-rychle.cz` | **[PW]** vlnenesestry.cz, matracezahubicku.cz |
| ShopSys | `meta`: `author` začíná `ShopSys.cz` | [p1], na živém webu neověřeno |
| PrestaShop | `meta_generator`: `PrestaShop`. `html`: `var prestashop`, `/modules/ps_`. `cookie`: začíná `PrestaShop-` | [p4] |
| Magento / Adobe Commerce | `html`: `text/x-magento-init`, `Magento_`, `/static/version`. `cookie`: `form_key`, `mage-messages`, `mage-cache-storage` | [p5], **[PW]** cookies na bes.co.uk |
| Joomla | `meta_generator`: `Joomla!`. `html`: `/media/system/`, `/media/templates/` | **[PW]** joomla.org |
| Drupal | `header`: `X-Generator: Drupal`, `X-Drupal-Cache`. `meta_generator`: `Drupal`. `html`: `drupal-settings-json` | **[PW]** drupal.org |
| Next.js | `header`: `X-Nextjs-*`, `x-powered-by: Next.js`. `html`: `/_next/static`, `__NEXT_DATA__` nebo `self.__next_f` | **[PW]** nextjs.org |
| Nuxt | `header`: `X-Powered-By: Nuxt`. `html`: `/_nuxt/`, `window.__NUXT__`, `__NUXT_DATA__` | **[PW]** nuxt.com |
| Ghost | `meta_generator`: `Ghost <verze>`. `html`: `/content/images/`. `header`: `X-Ghost-Cache-Status` | [p6], **[PW]** ghost.org |

Next.js a Nuxt jsou frameworky, ne CMS. Report napíše „web postavený na Next.js“ a platformu nechá `generic`. Nový storefront ShopSys používá Next.js. Otisk Next.js proto nevylučuje ShopSys. Tvrzení o ShopSys jsem neověřil.

## 7. Neověřené a otevřené otázky

- **Význam znaků v `gcd` mimo písmena:** Koncové znaky a znak na indexu 10 jsou nedokumentované [s3]. Skript je ignoruje. Pokud Google formát změní, dekodér selže stavem `error`.
- **`google_tag_data.ics` je interní objekt.** Struktura v části 4.2 je zachycená na 4 webech, ne z dokumentace. Význam `wasSetLate` a `waitPeriodTimedOut` neznám. Skript je proto zapíše, ale nevyhodnotí.
- **Usercentrics v2 selektor** `[data-testid="uc-accept-all-button"]` jsem neověřil. Na dm.de a hornbach.de se lišta v testu nezobrazila. Pro v2 použij API `UC_UI.acceptAllConsents()`.
- **Hit Meta Pixelu** `facebook.com/tr` jsem nezachytil. Ověř na webu klienta s aktivním pixelem, jestli hit odchází po 5 s, nebo jinou cestou.
- **Sklik konverze a SEM:** Neznám síťový endpoint `conversionHit` ani hitů ze `sul.js`. Dokumentace uvádí jen `*.seznam.cz` [t6]. Ověř na testovací objednávce v Sandboxu Skliku.
- **Heureka:** Neznám, jak `ocm/sdk.js` předává souhlas. Nápověda jen říká, že ho skript řídí sám [t8]. Starý skript `1-roi-async.js` a widget certifikátu Ověřeno zákazníky jsem neověřil.
- **Google Ads konverze:** Endpoint `googleadservices.com/pagead/conversion` mám jen ze seznamu technologií [t1], ne z požadavku.
- **Shoptet a Consent Mode:** Demo neobsahovalo Google tag. Jestli Shoptet posílá `consent default`, ověří specifikace `shoptet`.
- **Staging domény organizací:** Vlastní vzory staging domén doplní organizace v `org.yaml` (`staging_patterns`).
- **Auto-souhlas pro roboty:** Běžný user agent pomohl u 2 lišt. Jiné lišty mohou rozpoznat headless prohlížeč podle `navigator.webdriver`. Pokud se lišta nezobrazí, skript to zapíše a Claude zkontroluje screenshot.
- **Zdroje „neověřeno“ v tabulce 5.2** jsou běžné konvence hostingů, ne citovaná dokumentace.

## Zdroje

Lišty se souhlasem:

- [c1] Cookiebot Developer: https://www.cookiebot.com/en/developer/
- [c2] DuckDuckGo autoconsent, pravidlo CookieYes: https://github.com/duckduckgo/autoconsent/blob/main/rules/autoconsent/cookieyes.json
- [c3] autoconsent, Complianz: https://github.com/duckduckgo/autoconsent/blob/main/rules/autoconsent/complianz-banner.json
- [c4] autoconsent, OneTrust: https://github.com/duckduckgo/autoconsent/blob/main/lib/cmps/onetrust.ts
- [c5] autoconsent, Didomi: https://github.com/duckduckgo/autoconsent/blob/main/rules/autoconsent/didomi.json
- [c6] autoconsent, Usercentrics API: https://github.com/duckduckgo/autoconsent/blob/main/rules/autoconsent/usercentrics-api.json a https://github.com/duckduckgo/autoconsent/blob/main/lib/eval-snippets.ts
- [c7] autoconsent, Iubenda: https://github.com/duckduckgo/autoconsent/blob/main/rules/autoconsent/iubenda.json
- [c8] autoconsent, Cookie Script: https://github.com/duckduckgo/autoconsent/blob/main/rules/autoconsent/cookie-script.json
- [c9] autoconsent, Termly: https://github.com/duckduckgo/autoconsent/blob/main/rules/autoconsent/termly.json
- [c10] autoconsent, Klaro: https://github.com/duckduckgo/autoconsent/blob/main/lib/cmps/klaro.ts
- [c11] autoconsent, Borlabs: https://github.com/duckduckgo/autoconsent/blob/main/rules/autoconsent/borlabs.json
- [c12] autoconsent, Real Cookie Banner: https://github.com/duckduckgo/autoconsent/blob/main/rules/autoconsent/real-cookie-banner.json, changelog devowl: https://changelog.devowl.io/master/wordpress-plugins/real-cookie-banner/
- [c13] CookieYes `getCkyConsent()`: https://www.cookieyes.com/documentation/retrieving-consent-data-using-api-getckyconsent/
- [c14] Didomi Web SDK API: https://developers.didomi.io/cmp/web-sdk/reference/api, načtení SDK: https://developers.didomi.io/cmp/web-sdk/getting-started
- [c15] Usercentrics v3, ovládání a migrace: https://usercentrics.com/docs/control-functionality, https://usercentrics.com/docs/migrate-to-the-latest-version
- [c16] autoconsent, cookieconsent v2: https://github.com/duckduckgo/autoconsent/blob/main/rules/autoconsent/cookieconsent2.json
- [c17] orestbida cookieconsent v3, API: https://cookieconsent.orestbida.com/reference/api-reference.html
- [c18] orestbida cookieconsent v3, konfigurace: https://cookieconsent.orestbida.com/reference/configuration-reference.html
- [c19] autoconsent, Funding Choices: https://github.com/duckduckgo/autoconsent/blob/main/rules/autoconsent/fundingchoices.json
- [c20] Google CMP Partner Program: https://cmppartnerprogram.withgoogle.com/
- [c21] Klaro a Consent Mode v2: https://klaro.org/blog/klaro-and-google-consent-mode-v, https://klaro.org/docs/tutorials/google_tag_manager
- [c22] Borlabs, Consent Mode v2: https://borlabs.io/kb/google-consent-mode-v2/
- [c23] Real Cookie Banner, Consent Mode: https://devowl.io/knowledge-base/real-cookie-banner-google-consent-mode-setup/
- [c24] orestbida, Google Consent Mode: https://cookieconsent.orestbida.com/advanced/google-consent-mode.html

Google:

- [g1] Consent mode overview, HTTP parametry: https://developers.google.com/tag-platform/security/concepts/consent-mode
- [g2] Set up consent mode: https://developers.google.com/tag-platform/security/guides/consent
- [g3] Consent mode template, `setDefaultConsentState`: https://developers.google.com/tag-platform/tag-manager/templates/consent-apis
- [g4] Google tag gateway: https://developers.google.com/tag-platform/tag-manager/gateway/setup-guide
- [g5] Iubenda o pozdním souhlasu a hlášce Tag Assistant: https://www.iubenda.com/en/?p=220897

`gcs` a `gcd`:

- [s1] Simo Ahava, Consent Mode V2 for Google Tags: https://www.simoahava.com/analytics/consent-mode-v2-google-tags/
- [s2] CookieHub, Consent mode v2 signals: https://docs.cookiehub.com/advanced/consent-mode-v2-signals
- [s3] Measurebase, gcs a gcd: https://measurebase.com/resources/consent-mode-gcs-gcd
- [s4] consentmanager: https://help.consentmanager.net/books/cmp/page/working-with-google-consent-mode
- [s5] Giancampo, gcd v GA4: https://www.giancampo.com/blog/understanding-the-gcd-parameter-in-ga4-network-requests/

Měřicí nástroje:

- [t1] webappanalyzer, Google Ads Conversion Tracking: https://github.com/enthec/webappanalyzer/blob/main/src/technologies/g.json
- [t2] Meta Pixel a GDPR: https://developers.facebook.com/docs/meta-pixel/implementation/gdpr
- [t3] Sklik, retargetingový kód a povinný consent: https://napoveda.sklik.cz/en/tracking-scripts/retargeting-code/, https://blog.seznam.cz/en/2024/07/as-of-august-sklik-ad-codes-have-to-include-the-consent-parameter/
- [t4] Sklik, konverzní kód: https://napoveda.sklik.cz/en/tracking-scripts/conversion-code/
- [t5] Zboží konverze: https://github.com/seznam/zbozi-konverze
- [t6] Seznam Event Measurement: https://napoveda.sklik.cz/en/tracking-scripts/seznam-event-measurement-sem/, https://napoveda.sklik.cz/en/tracking-scripts/seznam-event-measurement-sem/sem-implementation/basic-script/
- [t7] SEM, správa souhlasu: https://napoveda.sklik.cz/en/tracking-scripts/seznam-event-measurement-sem/configuration-sem/consent-management/
- [t8] Heureka, měření konverzí: https://sluzby.heureka.cz/napoveda/mereni-konverzi/
- [t9] Heureka, GTM šablona: https://github.com/heureka/ocm-gtm/blob/main/template.tpl
- [t10] Heureka Ověřeno zákazníky, API: https://github.com/heureka/overeno-zakazniky/blob/master/src/ShopCertification/ApiEndpoint.php
- [t11] webappanalyzer, Hotjar: https://github.com/enthec/webappanalyzer/blob/main/src/technologies/h.json
- [t12] Contentsquare, přechod z Hotjaru: https://support.contentsquare.com/hc/en-us/articles/37271913608721-Hotjar-is-now-part-of-Contentsquare
- [t13] Microsoft Clarity, Consent API v2: https://learn.microsoft.com/en-us/clarity/setup-and-installation/clarity-consent-api-v2
- [t14] TikTok Pixel Consent Mode: https://ads.tiktok.com/help/article/about-tiktok-pixel-consent-mode

Staging domény:

- [d1] Webflow staging subdomain: https://help.webflow.com/hc/en-us/articles/33961419650067
- [d2] Testado, recenze Shoptet (adresa `<číslo>.myshoptet.com`): https://www.testado.cz/recenze-shoptet/
- [d3] WP Engine, environments: https://wpengine.com/support/environments/
- [d4] Kinsta, staging: https://kinsta.com/docs/wordpress-hosting/staging-environment/
- [d5] Vercel, generated URLs: https://vercel.com/docs/deployments/generated-urls
- [d6] Netlify, deploys: https://docs.netlify.com/site-deploys/overview/
- [d7] Cloudflare Pages, preview deployments: https://developers.cloudflare.com/pages/configuration/preview-deployments/
- [d8] DDEV, managing projects: https://ddev.readthedocs.io/en/stable/users/usage/managing-projects/

Platformy:

- [p1] webappanalyzer, písmeno S (Shopify, Shopsys, Squarespace): https://github.com/enthec/webappanalyzer/blob/main/src/technologies/s.json
- [p2] webappanalyzer, Wix: https://github.com/enthec/webappanalyzer/blob/main/src/technologies/w.json
- [p3] webappanalyzer, Upgates: https://github.com/enthec/webappanalyzer/blob/main/src/technologies/u.json
- [p4] webappanalyzer, PrestaShop: https://github.com/enthec/webappanalyzer/blob/main/src/technologies/p.json
- [p5] webappanalyzer, Magento: https://github.com/enthec/webappanalyzer/blob/main/src/technologies/m.json
- [p6] webappanalyzer, Ghost: https://github.com/enthec/webappanalyzer/blob/main/src/technologies/g.json
