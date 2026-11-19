from app.core.config import settings

PDF_MAGIC = b"%PDF-"
ALLOWED_CONTENT_TYPES = {"application/pdf", "application/x-pdf"}


class ValidationError(Exception):
    """Erreur de validation métier -> HTTP 400."""

    code = "VALIDATION_ERROR"


class InvalidFileType(ValidationError):
    code = "INVALID_FILE_TYPE"


class FileTooLarge(ValidationError):
    code = "FILE_TOO_LARGE"


class EmptyFile(ValidationError):
    code = "EMPTY_FILE"


def max_size_bytes() -> int:
    return settings.max_file_size_mb * 1024 * 1024


def too_large_error() -> FileTooLarge:
    return FileTooLarge(
        f"Fichier trop volumineux : maximum autorisé {settings.max_file_size_mb} Mo."
    )


def validate_pdf(data: bytes, content_type: str | None) -> None:
    """Valide taille, type déclaré, signature réelle et intégrité minimale du PDF."""
    if not data:
        raise EmptyFile("Le fichier est vide.")
    if len(data) > max_size_bytes():
        raise too_large_error()
    ctype = (content_type or "").split(";")[0].strip().lower()
    if ctype not in ALLOWED_CONTENT_TYPES:
        raise InvalidFileType(f"Type de contenu non supporté : '{ctype or 'inconnu'}'.")
    if not data.startswith(PDF_MAGIC):
        raise InvalidFileType("Le contenu n'est pas un PDF (signature %PDF- absente).")
    if b"%%EOF" not in data[-2048:]:
        raise InvalidFileType("PDF tronqué ou corrompu (marqueur %%EOF absent).")
