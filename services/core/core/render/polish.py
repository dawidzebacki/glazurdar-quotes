"""Polish forms of address: vocative of first names, locative of Pomeranian towns.

Tables, not guesses. A name outside the tables gives `None`, and the message then greets with a
plain "Dzień dobry," and the plural form (Państwa, Państwu). A town outside the table is written
as "w miejscowości X".
"""

from __future__ import annotations

# Male: nominative -> vocative.
_MALE_PAIRS = (
    "Adam Adamie|Adrian Adrianie|Albert Albercie|Aleksander Aleksandrze|Alan Alanie|"
    "Andrzej Andrzeju|Antoni Antoni|Arkadiusz Arkadiuszu|Artur Arturze|Bartek Bartku|"
    "Bartłomiej Bartłomieju|Bartosz Bartoszu|Błażej Błażeju|Bogdan Bogdanie|"
    "Bolesław Bolesławie|Bronisław Bronisławie|Cezary Cezary|Czesław Czesławie|"
    "Damian Damianie|Daniel Danielu|Darek Darku|Dariusz Dariuszu|Dawid Dawidzie|"
    "Dominik Dominiku|Edward Edwardzie|Emil Emilu|Eryk Eryku|Eugeniusz Eugeniuszu|"
    "Fabian Fabianie|Feliks Feliksie|Filip Filipie|Franciszek Franciszku|"
    "Gabriel Gabrielu|Grzegorz Grzegorzu|Gustaw Gustawie|Henryk Henryku|Hubert Hubercie|"
    "Ignacy Ignacy|Igor Igorze|Ireneusz Ireneuszu|Jacek Jacku|Jakub Jakubie|Jan Janie|"
    "Janusz Januszu|Jarosław Jarosławie|Jerzy Jerzy|Joachim Joachimie|Józef Józefie|"
    "Julian Julianie|Juliusz Juliuszu|Kacper Kacprze|Kamil Kamilu|Karol Karolu|"
    "Kazimierz Kazimierzu|Konrad Konradzie|Kornel Kornelu|Krystian Krystianie|"
    "Krzysiek Krzyśku|Krzysztof Krzysztofie|Kuba Kubo|Leszek Leszku|Lech Lechu|"
    "Leon Leonie|Lucjan Lucjanie|Ludwik Ludwiku|Łukasz Łukaszu|Maciej Macieju|"
    "Maciek Maćku|Marcel Marcelu|Marcin Marcinie|Marek Marku|Marian Marianie|"
    "Mariusz Mariuszu|Mateusz Mateuszu|Maurycy Maurycy|Maksymilian Maksymilianie|"
    "Michał Michale|Mieczysław Mieczysławie|Mikołaj Mikołaju|Miłosz Miłoszu|"
    "Mirosław Mirosławie|Norbert Norbercie|Oskar Oskarze|Patryk Patryku|Paweł Pawle|"
    "Piotr Piotrze|Przemysław Przemysławie|Radosław Radosławie|Rafał Rafale|"
    "Remigiusz Remigiuszu|Robert Robercie|Roman Romanie|Ryszard Ryszardzie|"
    "Sebastian Sebastianie|Sławomir Sławomirze|Stanisław Stanisławie|Stefan Stefanie|"
    "Sylwester Sylwestrze|Szymon Szymonie|Tadeusz Tadeuszu|Tomasz Tomaszu|Tomek Tomku|"
    "Waldemar Waldemarze|Wiesław Wiesławie|Witold Witoldzie|Władysław Władysławie|"
    "Włodzimierz Włodzimierzu|Wojciech Wojciechu|Wojtek Wojtku|Zbigniew Zbigniewie|"
    "Zdzisław Zdzisławie|Zenon Zenonie|Zygmunt Zygmuncie"
)
MALE: dict[str, str] = {k: v for k, v in (p.split(" ") for p in _MALE_PAIRS.split("|"))}

# Female names whose vocative is the rule: -a becomes -o.
_FEMALE_TEXT = (
    "Agata Agnieszka Aleksandra Alicja Aneta Angelika Anna Barbara Beata Bogumiła Bożena "
    "Dagmara Danuta Daria Dorota Edyta Elżbieta Emilia Ewa Ewelina Grażyna Halina Hanna "
    "Helena Iga Ilona Irena Iwona Izabela Jadwiga Janina Joanna Jolanta Judyta Julia Justyna "
    "Kamila Anna Katarzyna Klaudia Krystyna Laura Lidia Liliana Lucyna Magdalena Magda "
    "Małgorzata Marcelina Maria Marianna Marta Martyna Marzena Milena Monika Natalia Nina "
    "Olga Oliwia Patrycja Paulina Renata Roksana Róża Sabina Sandra Sara Sonia Stanisława "
    "Sylwia Teresa Urszula Wanda Weronika Wiesława Wiktoria Zofia Zuzanna Żaneta Alina Amelia "
    "Anita Bernadeta Blanka Celina Cecylia Eliza Filomena Gabriela Genowefa Henryka Honorata "
    "Inga Iza Jagoda Józefa Kinga Klara Konstancja Lena Lilianna Ludwika Łucja Maja Malwina "
    "Mirosława Nadia Natasza Otylia Regina Rita Rozalia Stefania Tamara Violetta Zenona Ada "
    "Dominika Jowita "
)
_FEMALE_RULE = _FEMALE_TEXT.split()
# Diminutives and others with another ending.
_FEMALE_EXCEPT: dict[str, str] = {
    "Kasia": "Kasiu",
    "Basia": "Basiu",
    "Ania": "Aniu",
    "Gosia": "Gosiu",
    "Asia": "Asiu",
    "Zosia": "Zosiu",
    "Tosia": "Tosiu",
    "Marysia": "Marysiu",
    "Krysia": "Krysiu",
    "Madzia": "Madziu",
    "Jadzia": "Jadziu",
    "Hania": "Haniu",
    "Ola": "Olu",
    "Ula": "Ulu",
    "Ela": "Elu",
}
FEMALE: dict[str, str] = {
    **{n: n[:-1] + "o" for n in _FEMALE_RULE},
    **_FEMALE_EXCEPT,
}

LOCATIVE: dict[str, str] = {
    "Gdańsk": "Gdańsku",
    "Gdynia": "Gdyni",
    "Sopot": "Sopocie",
    "Słupsk": "Słupsku",
    "Rumia": "Rumi",
    "Reda": "Redzie",
    "Wejherowo": "Wejherowie",
    "Kartuzy": "Kartuzach",
    "Starogard Gdański": "Starogardzie Gdańskim",
    "Tczew": "Tczewie",
    "Malbork": "Malborku",
    "Chojnice": "Chojnicach",
    "Lębork": "Lęborku",
    "Kościerzyna": "Kościerzynie",
    "Pruszcz Gdański": "Pruszczu Gdańskim",
    "Puck": "Pucku",
    "Hel": "Helu",
    "Władysławowo": "Władysławowie",
    "Żukowo": "Żukowie",
    "Gniew": "Gniewie",
    "Kwidzyn": "Kwidzynie",
    "Człuchów": "Człuchowie",
    "Bytów": "Bytowie",
    "Ustka": "Ustce",
    "Łeba": "Łebie",
    "Jastarnia": "Jastarni",
    "Sztum": "Sztumie",
    "Skarszewy": "Skarszewach",
    "Pelplin": "Pelplinie",
    "Czersk": "Czersku",
    "Prabuty": "Prabutach",
    "Nowy Dwór Gdański": "Nowym Dworze Gdańskim",
    "Krynica Morska": "Krynicy Morskiej",
    "Sierakowice": "Sierakowicach",
    "Kolbudy": "Kolbudach",
    "Pszczółki": "Pszczółkach",
    "Szemud": "Szemudzie",
    "Luzino": "Luzinie",
    "Chwaszczyno": "Chwaszczynie",
    "Banino": "Baninie",
    "Przodkowo": "Przodkowie",
    "Somonino": "Somoninie",
    "Cewice": "Cewicach",
    "Dzierzgoń": "Dzierzgoniu",
    "Brusy": "Brusach",
}


def _key(name: str) -> str:
    n = name.strip()
    return n[:1].upper() + n[1:].lower() if n else n


def addressee(first_name: str | None) -> tuple[str, str] | None:
    """('f' or 'm', vocative) for a name in the tables, otherwise None."""
    if not first_name:
        return None
    k = _key(first_name)
    if k in FEMALE:
        return "f", FEMALE[k]
    if k in MALE:
        return "m", MALE[k]
    return None


def locative(city: str | None) -> str | None:
    """'w Gdańsku' for a known town, 'w miejscowości X' for any other, None without a city."""
    if not city:
        return None
    known = LOCATIVE.get(city.strip())
    return f"w {known}" if known else f"w miejscowości {city.strip()}"
