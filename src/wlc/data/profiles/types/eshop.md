---
id: eshop
name: E-shop

overrides:
  seo.schema_present:
    expect: {types: [Product, Offer, BreadcrumbList]}
    note: 'Na produktu hledej Product s Offer (price, priceCurrency, availability). Na kategorii BreadcrumbList.'
  eshop.product_schema:
    expect: {types: [Product, Offer], offer_fields: [price, priceCurrency, availability], forbid_price_zero: true}
    note: 'Cena 0 u produktu s cenou je chyba šablony.'
  eshop.datalayer_ecommerce:
    expect: {events: [view_item, add_to_cart, begin_checkout, purchase]}
    note: 'Profil platformy může názvy upravit. Hodnoty value posílej jednotně s DPH, nebo bez DPH.'
  pre.accounts_access:
    note: 'U e-shopu patří do přístupů i Merchant Center, Heureka, Zboží a platební brána.'
  pre.third_party_domains:
    note: 'U e-shopu ověř platební bránu, dopravce a feedy pro srovnávače.'
  analytics.ga4_links:
    question: 'Je GA4 propojené se Search Console, Google Ads a Merchant Center?'
---
## Otázky pro kontrolu s člověkem

1. Prošla testovací objednávka a odešla událost `purchase` s `value`, `currency` a `items`? Je objednávka stornovaná?
2. Posílají se hodnoty v událostech jednotně s DPH, nebo bez DPH?
3. Mají Heureka, Zboží a Merchant Center nové URL feedů? Je feed v Merchant Center schválený?
4. Jsou referraly platebních bran (thepay.cz, gpwebpay.com) v GA4 vyloučené?
5. Respektují konverze Skliku, Heureky a Zboží souhlas s marketingovými cookies?

## Známé problémy při spuštění

- **Dvojí konverze.** Konverzní kód na děkovací stránce i v GTM vedle nativního propojení platformy.
- **Feed se starými URL.** Srovnávače stahují feed s doménou stagingu nebo starého e-shopu.
- **Události bez souhlasu.** Některé platformy pošlou e-commerce události až po souhlasu se statistikou. Měř až po kliknutí na „přijmout vše“.

## Poznámky k vyhodnocení

- `eshop.datalayer_ecommerce` hodnoť podle názvů z profilu platformy. Odchylky od GA4 (například `checkout` místo `begin_checkout`) zapiš jako poznámku, ne chybu.
- Server-server konverze (Ověřeno zákazníky, backend konverze Zboží) zvenku neověříš. Patří do otázek.
