"""Aucun secret par défaut ; URL de base construite sans fuite ni casse sur mot de passe fort."""

from pathlib import Path

from app.core.config import Settings

ROOT = Path(__file__).resolve().parents[2]


def _settings(**kw) -> Settings:  # noqa: ANN003
    return Settings(_env_file=None, **kw)


def test_no_default_database_password() -> None:
    s = _settings()
    assert s.postgres_password.get_secret_value() == ""
    assert s.sqlalchemy_url.password is None


def test_strong_password_with_special_characters_is_escaped() -> None:
    pwd = "p@ss:w/rd%#?'x"
    url = _settings(postgres_password=pwd).sqlalchemy_url
    assert url.password == pwd
    assert url.host == "localhost" and url.port == 5433 and url.database == "rag"
    assert pwd not in url.render_as_string(hide_password=True)


def test_explicit_database_url_takes_precedence() -> None:
    url = _settings(database_url="postgresql://u:secret@db.example:5432/prod").sqlalchemy_url
    assert url.drivername == "postgresql+psycopg"
    assert (url.username, url.host, url.database) == ("u", "db.example", "prod")


def test_secrets_never_appear_in_settings_repr() -> None:
    s = _settings(postgres_password="tres-secret-123", database_url="postgresql://u:autre@h/d")
    text = repr(s) + str(s)
    assert "tres-secret-123" not in text and "autre" not in text


def test_versioned_files_contain_no_database_password() -> None:
    for rel in [".env.example", "infra/docker-compose.yml", "backend/app/core/config.py"]:
        content = (ROOT / rel).read_text(encoding="utf-8")
        assert "rag:rag@" not in content, rel
        assert "POSTGRES_PASSWORD: rag" not in content, rel
