# Eval: extraction, suite synthetic, provider replay:qwen3:8b

Date: 2026-12-07. Cases: n=20. Prompt: extract.v2. Validator: v2. Number guard: v2. Label status: reviewed_by_dawid.

> **Run.** Labels are drafts (synthetic labels: `draft_by_model_needs_dawid_review`). Per-case rows are the result. Means are for orientation only.

## Cost and time

- Model: qwen3:8b. Calls: 20. Retries: 0.
- Tokens: 0 in, 0 out. Cost: n/a.
- Wall time: 0.0 s (0.0 s per call).

## Provider notes

- replayed from synthetic.json, no model call

## Hard gates (deterministic code, block CI)

- PASS: sum = sum of lines (every priced extraction)
- PASS: PII: no known identifier survives redaction
- PASS: catalog codes valid in every extraction

## Model-quality gates (informational, do not block)

- FAIL: schema validity 100%
- FAIL: number guard 0 violations

Number guard violations by cause: counted 2.

Numbers recomputed by core (guard v2, derived): 11.
- S05: skuwanie_plytek.qty: model 7.0 -> 7.00 by core (2.5 x 2.8)
- S05: plytki_podloga.qty: model 7.0 -> 7.00 by core (2.5 x 2.8)
- S05: plytki_sciana.qty: model 7.0 -> 7.00 by core (2.5 x 2.8)
- S05: hydroizolacja.qty: model 7.0 -> 7.00 by core (2.5 x 2.8)
- S05: gruntowanie.qty: model 7.0 -> 7.00 by core (2.5 x 2.8)
- S11: plytki_sciana.qty: model 6.5 -> 6.50 by core (2 x (0.3 + 1.2) x 2.7 - door 1.6)
- S11: plytki_podloga.qty: model 5.5 -> 5.50 by core (2.2 x 2.5)
- S11: hydroizolacja.qty: model 6.5 -> 6.50 by core (2 x (0.3 + 1.2) x 2.7 - door 1.6)
- S11: gruntowanie.qty: model 6.5 -> 6.50 by core (2 x (0.3 + 1.2) x 2.7 - door 1.6)
- S11: gladz.qty: model 6.5 -> 6.50 by core (2 x (0.3 + 1.2) x 2.7 - door 1.6)
- S11: malowanie_2x.qty: model 6.5 -> 6.50 by core (2 x (0.3 + 1.2) x 2.7 - door 1.6)

## Open questions: model vs labels (synthetic cases only)

| case | model | labels |
|---|---|---|
| S01 | 0 | 4 |
| S02 | 0 | 0 |
| S03 | 0 | 0 |
| S04 | 1 | 1 |
| S05 | 0 | 3 |
| S06 | 0 | 2 |
| S07 | 0 | 3 |
| S08 | 0 | 3 |
| S09 | 0 | 1 |
| S10 | 0 | 2 |
| S11 | 0 | 2 |
| S12 | 0 | 2 |
| S13 | 0 | 2 |
| S14 | 0 | 6 |
| S15 | 0 | 2 |
| S16 | 1 | 2 |
| S17 | 0 | 2 |
| S18 | 1 | 3 |
| S19 | 1 | 3 |
| S20 | 0 | 2 |

Questions the model asked (redacted synthetic text, for review):

- S04: Nie wiem w jakim stanie są rury, pewnie jeszcze stare
- S16: Termin do końca marca
- S18: Mieszkanie 52 m2, blok z 1985 r., III piętro, windy nie ma, termin bez presji.
- S19: Czy da radę?

## Layer (a): extraction, per case

| case | schema | guard | invalid | PII | prec. | recall | rate-q | s | tok in/out |
|---|---|---|---|---|---|---|---|---|---|
| S01 | ok | 0 | 0 | 0 | 0.00 | 0.00 | n/a | 0.0 | 0/0 |
| S02 | ok | 0 | 0 | 0 | 0.56 | 0.83 | n/a | 0.0 | 0/0 |
| S03 | FAIL | 0 | 0 | 0 | n/a | n/a | n/a | 0.0 | 0/0 |
| S04 | ok | 0 | 11 | 0 | 0.00 | 0.00 | n/a | 0.0 | 0/0 |
| S05 | ok | 0 | 2 | 0 | 0.38 | 0.62 | n/a | 0.0 | 0/0 |
| S06 | ok | 0 | 12 | 0 | 0.75 | 0.75 | n/a | 0.0 | 0/0 |
| S07 | ok | 0 | 0 | 0 | 1.00 | 0.75 | n/a | 0.0 | 0/0 |
| S08 | ok | 0 | 3 | 0 | 0.33 | 0.50 | n/a | 0.0 | 0/0 |
| S09 | ok | 0 | 0 | 0 | 0.67 | 1.00 | n/a | 0.0 | 0/0 |
| S10 | ok | 0 | 0 | 0 | 1.00 | 0.75 | n/a | 0.0 | 0/0 |
| S11 | ok | 0 | 0 | 0 | 0.53 | 0.67 | n/a | 0.0 | 0/0 |
| S12 | ok | 0 | 16 | 0 | 0.09 | 0.50 | n/a | 0.0 | 0/0 |
| S13 | ok | 2 | 0 | 0 | n/a | n/a | n/a | 0.0 | 0/0 |
| S14 | ok | 0 | 2 | 0 | 0.00 | 1.00 | n/a | 0.0 | 0/0 |
| S15 | ok | 0 | 1 | 0 | 0.25 | 0.67 | n/a | 0.0 | 0/0 |
| S16 | ok | 0 | 20 | 0 | 0.91 | 0.43 | n/a | 0.0 | 0/0 |
| S17 | ok | 0 | 0 | 0 | 1.00 | 1.00 | n/a | 0.0 | 0/0 |
| S18 | ok | 0 | 0 | 0 | 0.89 | 0.89 | n/a | 0.0 | 0/0 |
| S19 | ok | 0 | 1 | 0 | 0.80 | 1.00 | n/a | 0.0 | 0/0 |
| S20 | FAIL | 0 | 0 | 0 | n/a | n/a | n/a | 0.0 | 0/0 |
| **mean** | | | | | 0.54 | 0.67 | | 0.00 | |

## Misses and issues

- S01: missing ['plytki_podloga'], extra ['bialy_montaz_lazienka'], PII [], issues []
- S02: missing ['spadki_prysznic'], extra ['drzwiczki_rewizyjne', 'hydroizolacja', 'malowanie_2x', 'przygotowanie_scian'], PII [], issues []
- S03: missing [], extra [], PII [], issues ['llm: recorded failure: recorded failure: qwen3:8b: ValidationError done_reason=length after 2 attempts']
- S04: missing ['plytki_podloga', 'plytki_sciana', 'wyrownanie_scian'], extra ['gruntowanie', 'hydroizolacja', 'malowanie_2x', 'skuwanie_plytek', 'wywoz_gruzu', 'zabezpieczenie_schodow'], PII [], issues []
- S05: missing ['lampa', 'odplyw_liniowy', 'spadki_prysznic'], extra ['gruntowanie', 'grzejnik_elektryczny', 'hydroizolacja', 'przeniesienie_pralki', 'silikonowanie', 'skuwanie_plytek'], PII [], issues []
- S06: missing ['przygotowanie_scian'], extra ['wyrownanie_scian'], PII [], issues []
- S07: missing ['punkt_el_nowy'], extra [], PII [], issues []
- S08: missing ['balkon_komplet'], extra ['hydroizolacja', 'plytki_sciana'], PII [], issues []
- S09: missing [], extra ['posadzka_szpachla'], PII [], issues []
- S10: missing ['punkt_el_nowy'], extra [], PII [], issues []
- S11: missing ['lampa', 'led_profil', 'stelaz_wc', 'zabudowa_plyty'], extra ['gladz', 'gruntowanie', 'hydroizolacja', 'malowanie_2x', 'pas_nad_blatem', 'silikonowanie', 'zabezpieczenie_schodow'], PII [], issues []
- S12: missing ['montaz_brodzika'], extra ['balkon_komplet', 'bialy_montaz_lazienka', 'drzwiczki_rewizyjne', 'hydroizolacja', 'montaz_kabiny', 'plytki_sciana', 'skuwanie_plytek', 'stelaz_wc', 'wywoz_gruzu'], PII [], issues []
- S13: missing [], extra [], PII [], issues ['number guard: balkon_komplet.qty=1.0 not found in the inquiry [counted]', 'number guard: balkon_komplet.qty=1.0 not found in the inquiry [counted]']
- S14: missing [], extra ['bialy_montaz_lazienka', 'kuchnia_meble'], PII [], issues []
- S15: missing ['demontaz_wanny'], extra ['balkon_komplet', 'drzwiczki_rewizyjne', 'grzejnik_elektryczny', 'montaz_kabiny', 'przeniesienie_pralki'], PII [], issues []
- S16: missing ['bialy_montaz_lazienka', 'gruntowanie', 'gzymsy_montaz', 'montaz_kabiny', 'odplyw_liniowy', 'pas_nad_blatem', 'plytki_podloga', 'posadzka_szpachla', 'punkt_el_nowy', 'punkt_wodkan', 'spadki_prysznic', 'stelaz_wc', 'zabudowa_plyty'], extra [], PII [], issues []
- S18: missing ['listwy_mdf'], extra ['listwy_pcv'], PII [], issues []
- S20: missing [], extra [], PII [], issues ['llm: recorded failure: recorded failure: qwen3:8b: ValidationError done_reason=length after 2 attempts']

## Limitations

- n = 20. Too small for rates. Read the per-case rows.
- Synthetic labels are drafts by a model and need Dawid's review. Layer (a) = lines marked `assumed: false`. Not final.
- Synthetic inquiries share their author's style. Case A is the only real one.
- Price delta is covered for case A only. Other cases: extraction only.
- Case A has two label layers: (a) what the client said, (b) after the rule engine.
- PII check counts known names, phones and e-mails from the case file. A name nobody listed would not be seen.
