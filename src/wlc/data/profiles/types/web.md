---
id: web
name: Prezentační web

overrides:
  seo.schema_present:
    expect: {types_any: [Organization, LocalBusiness, Person], types_optional: [Service, Article, BreadcrumbList]}
    note: 'Prezentační web má mít Organization nebo LocalBusiness. Služby a články mají Service nebo Article.'
  dev.form_recipients:
    question: 'Posílají formuláře na e-mail klienta, ne na testovací adresu? Prošlo testovací odeslání každého formuláře?'
---
## Otázky pro kontrolu s člověkem

1. Měří se odeslání formuláře jako událost v GA4 (`generate_lead` nebo `form_submit`)? Je označená jako klíčová událost?
2. Měří se kliky na telefon, e-mail a stažení souborů?
3. Má firma kamennou provozovnu? Pokud ano, sedí název, adresa a telefon v patičce s Google Business Profile a Firmy.cz?

## Známé problémy při spuštění

- **Formulář bez konverze.** Formulář funguje, ale GA4 a Ads nedostanou událost. Kampaně pak nemají data.
- **Formulář na testovací adresu.** Notifikace chodí dodavateli, ne klientovi.

## Poznámky k vyhodnocení

- Chybějící `LocalBusiness` u firmy s provozovnou hodnoť jako `optimal`.
- Formulář s reCAPTCHA nebo Turnstile ověř i v kontrole `dev.captcha`.
