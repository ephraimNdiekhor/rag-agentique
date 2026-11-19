from app.services.normalization import normalize


def test_rejoins_hyphenated_words() -> None:
    assert normalize("infor-\nmation utile") == "information utile"
    assert normalize("trai-\n   tement") == "traitement"


def test_collapses_multiple_spaces_and_tabs() -> None:
    assert normalize("a   b\t\tc  d") == "a b c d"


def test_normalizes_line_breaks_keeping_paragraphs() -> None:
    assert normalize("para 1\r\n\r\n\n\n\npara 2  \n  suite") == "para 1\n\npara 2\nsuite"


def test_removes_control_characters() -> None:
    assert normalize("ab\x00c\x07d\x1fe\x7f") == "abcde"


def test_trims() -> None:
    assert normalize("  \n texte \n\n ") == "texte"


def test_keeps_real_compound_words() -> None:
    assert normalize("porte-monnaie") == "porte-monnaie"
