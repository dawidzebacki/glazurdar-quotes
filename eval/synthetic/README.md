# Synthetic eval cases S01-S20 (DRAFT)

All labels are drafts written by a model and need review by Dawid (`labels_status: draft_by_model_needs_dawid_review`). All names, phones and emails are fictional. Reference prices come from `price_reference.py` (rerun it after any label edit).

Pricing notes: custom lines use `price_pln` as a unit price (line = qty x price_pln). Logistics is computed on labour before the volume discount. `custom_silikonowanie` (200 zl per wet room or tiled area) replaces `fugowanie_silikon`. Band = [0.9 x total, 1.15 x total], draft.

| id | title | what it tests | profile | labour | discount | logistics | reference price (zl) | band |
|---|---|---|---|---|---|---|---|---|
| S01 | Fixly: minimalna informacja, lazienka w PRL-owskim bloku | ekstrakcja przy niemal braku danych; interpretacja '5 m' jako 5 m2; zalozenia: stary blok -> skuwanie, wywoz, wyrownanie | standard | 10794 | 0 | 240 | 11050 | 9945-12707 |
| S02 | Fixly: lazienka deweloperska 4 m2, walk-in, format 60x120 | modyfikator large_format (dlugi bok 120); walk-in z odplywem liniowym -> spadki, hydroizolacja, kabina; dwie sciany pelna wysokosc | standard | 9164 | 0 | 240 | 9400 | 8460-10810 |
| S03 | Email: mieszkanie 45 m2 w stanie deweloperskim, pelny zakres | wiele pomieszczen i przypisanie pozycji do pomieszczen; gladz + malowanie + winyl klejony + listwy + drzwi; lazienka walk-in | standard | 34132 | 1707 | 720 | 33150 | 29835-38122 |
| S04 | Fixly: kamienica Wrzeszcz, lazienka 6 m2, skuwanie, krzywe sciany | stary budynek -> skuwanie + wywoz + wyrownanie; modyfikator no_lift_demolition (2 pietro bez windy); nieznany stan rur -> bruzdy | standard | 13832 | 0 | 300 | 14150 | 12735-16272 |
| S05 | Email: dom, lazienka 7 m2 na pietrze, schody drewniane, wanna wolnostojaca | zabezpieczenie schodow; skuwanie w domu na pietrze (brak no_lift_demolition: pietro dom, nie blok); wanna wolnostojaca -> pozycja custom | standard | 16353 | 0 | 360 | 16700 | 15030-19205 |
| S06 | Fixly: gladz i malowanie, 3 pokoje 55 m2, bez plytek | zakres bez plytek; gladz tylko na scianach, sufity zaprawki + malowanie; sciany z wymiarow | standard | 14602 | 0 | 300 | 14900 | 13410-17135 |
| S07 | Fixly: kuchnia, plytki nad blatem, 3 gniazda, montaz kuchni IKEA 3,2 mb | maly zakres, kilka pozycji; pas_nad_blatem jako kpl; przeniesienie gniazd | standard | 4360 | 0 | 120 | 4500 | 4050-5175 |
| S08 | Fixly: balkon 5 m2 z hydroizolacja + montaz lampy | pozycja zbiorcza balkon_komplet (m2); drobny dodatek (lampa); pytanie o stare plytki/spadki | standard | 1970 | 0 | 120 | 2100 | 1890-2415 |
| S09 | Email: laminat w jodelke 40 m2, nierowna podloga, listwy | jodelka_laminat (stawka dedykowana); wariant wylewka vs szpachla; listwy MDF | standard | 6608 | 0 | 180 | 6800 | 6120-7820 |
| S10 | Email: aneks do trwajacej umowy, polki z LED, gniazdo, LED pod szafka | aneks (dokument dodatkowy do istniejacej umowy); male prace dodatkowe; logistyka minimum 2 dojazdy | standard | 2160 | 0 | 120 | 2300 | 2070-2645 |
| S11 | Email: projekt projektanta + wizualizacje, 120x120, mozaika, pilny termin, Sopot | profil premium (projekt + wizualizacje + wielki format + pilny termin); modyfikatory large_format i mosaic; rozbicie plytki_sciana na dwie linie | premium | 16186 | 0 | 360 | 16550 | 14895-19032 |
| S12 | Fixly: inwestor pod wynajem, 'jak najtaniej', lazienka + osobne WC | dwa pomieszczenia mokre (przypisanie pozycji do pomieszczen); profil standard mimo 'najtaniej' (nigdy ponizej standardu); pozycja custom (brodzik) | standard | 11345 | 0 | 240 | 11600 | 10440-13340 |
| S13 | Email: dom w Gdyni, dwie lazienki, przypisanie pozycji do pomieszczen | wiele pomieszczen mokrych w jednym dokumencie; pozycje per pomieszczenie (room); przeniesienie pralki | standard | 24045 | 1202 | 540 | 23400 | 21060-26910 |
| S14 | Fixly: duze luki, 'lazienka i kuchnia, mieszkanie ok. 50 m' | zalozenia przy braku wymiarow i stanu budynku; wiele pytan otwartych; niska pewnosc ekstrakcji | standard | 10289 | 0 | 240 | 10550 | 9495-12132 |
| S15 | Notatka telefoniczna Dariusza: Slupsk, wanna -> prysznic, 3 pietro bez windy | tekst skrotowy, notatki wykonawcy; no_lift_demolition (3 pietro); odleglosc ~115 km (flaga poza modelem) | standard | 13006 | 0 | 300 | 13300 | 11970-15295 |
| S16 | Email: dom 85 m2, pelne wykonczenie, rabat wolumenowy | duzy zakres, praca > 20000 zl -> rabat 5%; logistyka z duzej liczby wyjazdow; wiele pomieszczen i typow podlog | standard | 61975 | 3099 | 1260 | 60150 | 54135-69172 |
| S17 | Fixly: bardzo maly zakres, 3 m2 plytek na scianie w kuchni | minimalny zakres; logistyka minimum 2 dojazdy dominuje cene; otwory koronka | standard | 864 | 0 | 120 | 1000 | 900-1150 |
| S18 | Email: klient podaje liste prac z m2, jedna liczba niespojna | parsowanie tabeli klienta; wykrycie niespojnosci (sufity 18 m2 vs podlogi ~50 m2) -> pytanie otwarte; no_lift_demolition na III pietrze | standard | 22694 | 1135 | 480 | 22050 | 19845-25357 |
| S19 | Fixly: apartament pod wynajem we Wladyslawowie, pilny termin przed sezonem, daleko | pilny termin (urgency) przy wynajmie - profil standard, bez wyraznych sygnalow premium; large_format z samego dlugiego boku plytki 20x120; odleglosc ~75 km (flaga) | standard | 12330 | 0 | 300 | 12650 | 11385-14547 |
| S20 | Email: mieszany zakres z pracami poza zakresem glazurnika (elektryka, okna) | out_of_scope: pelna instalacja elektryczna z rozdzielnica; out_of_scope: wymiana okien; warunkowa wycena zaprawek po elektryku | standard | 17226 | 0 | 360 | 17600 | 15840-20240 |

## Points for Dawid to check

- S05: house upstairs treated as floor 1, so no_lift_demolition is NOT applied (stairs protection line instead). Confirm.
- S19: rental plus urgency only is kept as standard; large_format applies to the floor only because of the 20x120 plank.
- S15, S19: distance (115 km, 75 km) has no modifier in the catalog; flagged under out_of_scope.
- S18: inconsistent ceiling area (18 m2 vs ~50 m2 of floors) is priced at the client's number and raised as an open question.
- Custom prices (wyrownanie scian 70 zl/m2, montaz wanny wolnostojacej 600, brodzik 350, demontaz wanny 150) are guesses.
- S10: led_profil at the catalog 350 zl may be too high for short shelf LED runs.
