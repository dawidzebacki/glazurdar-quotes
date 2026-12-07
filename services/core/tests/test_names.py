from core.privacy import NameSources, redact, sender_name, signature_name


def test_sender_name_parsing() -> None:
    assert sender_name('"Anna Testowa" <anna@example.com>') == "Anna Testowa"
    assert sender_name("Jan Próbny <jan@example.com>") == "Jan Próbny"
    assert sender_name("jan@example.com") is None
    assert sender_name("Jan Próbny") == "Jan Próbny"


def test_signature_name() -> None:
    assert signature_name("Proszę o wycenę.\n\nPozdrawiam serdecznie,\nEwa Nowakowska") == (
        "Ewa Nowakowska"
    )
    assert signature_name("Z poważaniem Adam") == "Adam"
    assert signature_name("Proszę o wycenę łazienki 5 m2.") is None


def test_three_sources_combine_and_dedupe() -> None:
    src = NameSources(
        fixly_header=("Marek P.",),
        email_sender=("Marek Przykładowy <m@example.com>",),
    )
    names = src.all("Pozdrawiam, Marek Przykładowy")
    assert "Marek P." in names and "Marek Przykładowy" in names
    assert len(names) == len(set(names))


def test_all_three_sources_redact_inflected_forms() -> None:
    body = (
        "Dzień dobry, proszę o wycenę. Mieszkanie pana Zielińskiego wymaga remontu.\n"
        "Odpowiedź proszę przesłać do Barbary. Pozdrawiam, Piotr Wiśniewski"
    )
    src = NameSources(
        fixly_header=("Barbara Z.",),
        email_sender=('"Jan Zieliński" <jan@example.com>',),
    )
    out = redact(body, src.all(body)).text
    for leak in ("Zieliński", "Barbary", "Piotr", "Wiśniewski", "Zielińskiego"):
        assert leak not in out, leak


def test_short_and_stem_names_do_not_eat_materials() -> None:
    r = redact("Płytki z marmuru, Adam prosi o adapter. Marek też.", ("Adam", "Marek"))
    assert "marmuru" in r.text and "adapter" in r.text
    assert "Adam" not in r.text and "Marek" not in r.text
