import pytest
from hypothesis import given
from hypothesis import strategies as st

from core.privacy import PIILeakError, assert_redacted, redact, restore


def test_email_and_phone() -> None:
    r = redact("Pisz na jan.testowy@example.com albo dzwoń 512 345 678 lub +48 601-222-333.")
    assert "@" not in r.text and "512" not in r.text and "601" not in r.text
    assert "[EMAIL_1]" in r.text and "[PHONE_1]" in r.text and "[PHONE_2]" in r.text


def test_same_value_same_token_and_restore() -> None:
    src = "Tel 512345678. Jeszcze raz 512 345 678? Mail a@b.pl i a@b.pl"
    r = redact(src)
    assert r.text.count("[EMAIL_1]") == 2
    assert restore(r.text, r.mapping).count("a@b.pl") == 2


def test_address_postal() -> None:
    r = redact("Mieszkanie: ul. Przykładowa 12/5, 80-001 Gdańsk. Osiedle Testowe 3 m. 7.")
    assert "Przykładowa" not in r.text and "80-001" not in r.text
    assert "Gdańsk" in r.text  # a city alone is not PII and is needed for distance


def test_known_names_with_inflection() -> None:
    r = redact(
        "Dzień dobry, pan Kowalski prosi. Dla Kowalskiego łazienka. Anna też.", ("Anna Kowalski",)
    )
    assert "Kowalsk" not in r.text and "Anna" not in r.text
    assert r.text.count("[NAME_") >= 3


def test_name_cues() -> None:
    r = redact("Nazywam się Piotr Przykładowy. Łazienka 5 m2. Pozdrawiam, Ewa")
    assert "Piotr" not in r.text and "Przykładowy" not in r.text and "Ewa" not in r.text


def test_cue_requires_capital() -> None:
    r = redact("Jestem zainteresowany remontem. Pozdrawiam serdecznie.")
    assert r.text == "Jestem zainteresowany remontem. Pozdrawiam serdecznie."


def test_dimensions_untouched() -> None:
    src = "Łazienka 241 x 213 cm, ściany 213 184 57 176 37, wysokość 2,70 m, płytki 60x60, 4,79 m2."
    assert redact(src).text == src


def test_assert_redacted_blocks_leaks() -> None:
    with pytest.raises(PIILeakError):
        assert_redacted("kontakt: x@y.pl")
    with pytest.raises(PIILeakError):
        assert_redacted("tel 601 222 333")
    assert_redacted(redact("tel 601 222 333, x@y.pl, 80-001").text)


@given(st.text(max_size=300))
def test_redact_output_never_leaks_hard_patterns(s: str) -> None:
    assert_redacted(redact(s).text.replace("[", "").replace("]", ""))


def test_guess_client_name_from_signature_header_and_last_line() -> None:
    from core.privacy.names import guess_client_name

    assert guess_client_name("Proszę o wycenę.\nPozdrawiam, Paulina Kowalska") == (
        "Paulina",
        "Kowalska",
    )
    assert guess_client_name("Klient: Marek P.\nŁazienka 4 m2") == ("Marek", "P.")
    assert guess_client_name("Usługa: Remont łazienki\n\nProszę o wycenę.\nAnna") == (
        "Anna",
        None,
    )
    assert guess_client_name("Proszę o wycenę łazienki.") is None


def test_guess_client_name_with_contact_lines_below_the_signature() -> None:
    from core.privacy.names import guess_client_name

    text = (
        "Proszę o wycenę.\n\nPozdrawiam\nMagdalena Zielińska\ntel. +48 500 000 101\nm@example.com"
    )
    assert guess_client_name(text) == ("Magdalena", "Zielińska")
