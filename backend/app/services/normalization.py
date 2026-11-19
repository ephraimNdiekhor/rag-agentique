import re

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HYPHENATED = re.compile(r"(\w)-\n[ \t]*(\w)")
_SPACES = re.compile(r"[ \t ]+")
_SPACES_AROUND_NL = re.compile(r" *\n *")
_MANY_NL = re.compile(r"\n{3,}")


def normalize(text: str) -> str:
    """Nettoie le texte d'UNE page, sans fusionner les pages ni perdre les paragraphes."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_CHARS.sub("", text)
    text = _HYPHENATED.sub(r"\1\2", text)  # "infor-\nmation" -> "information"
    text = _SPACES.sub(" ", text)
    text = _SPACES_AROUND_NL.sub("\n", text)
    text = _MANY_NL.sub("\n\n", text)  # au plus une ligne vide entre paragraphes
    return text.strip()
