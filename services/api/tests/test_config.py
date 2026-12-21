"""DATABASE_URL handling: URLs as Neon hands them out must work with asyncpg."""

import pytest
from sqlalchemy import make_url

from app.config import Settings, normalize_database_url

NEON = "postgresql://recipes_app:s3cret@ep-cool-sea-123.us-west-2.aws.neon.tech/recipes"


def test_plain_url_selects_the_asyncpg_driver() -> None:
    assert normalize_database_url("postgresql://u:p@h/db") == "postgresql+asyncpg://u:p@h/db"
    assert normalize_database_url("postgres://u:p@h/db") == "postgresql+asyncpg://u:p@h/db"


def test_url_without_query_is_unchanged() -> None:
    url = "postgresql+asyncpg://u:p@h:5432/db"
    assert normalize_database_url(url) == url


@pytest.mark.parametrize(
    "mode", ["disable", "allow", "prefer", "require", "verify-ca", "verify-full"]
)
def test_sslmode_becomes_ssl(mode: str) -> None:
    assert normalize_database_url(f"{NEON}?sslmode={mode}") == (
        f"postgresql+asyncpg://recipes_app:s3cret@ep-cool-sea-123.us-west-2.aws.neon.tech/recipes?ssl={mode}"
    )


def test_neon_url_with_channel_binding() -> None:
    url = normalize_database_url(f"{NEON}?sslmode=require&channel_binding=require")
    assert url.endswith("/recipes?ssl=require")
    assert "channel_binding" not in url and "sslmode" not in url


def test_channel_binding_alone_leaves_no_query() -> None:
    assert normalize_database_url("postgresql://u:p@h/db?channel_binding=require") == (
        "postgresql+asyncpg://u:p@h/db"
    )


def test_explicit_ssl_wins_over_sslmode() -> None:
    assert normalize_database_url("postgresql://u:p@h/db?ssl=verify-full&sslmode=require") == (
        "postgresql+asyncpg://u:p@h/db?ssl=verify-full"
    )


def test_other_parameters_are_kept() -> None:
    url = normalize_database_url("postgresql://u:p@h/db?sslmode=require&application_name=api")
    assert url == "postgresql+asyncpg://u:p@h/db?ssl=require&application_name=api"


def test_unknown_sslmode_is_rejected() -> None:
    with pytest.raises(ValueError, match="sslmode"):
        normalize_database_url("postgresql://u:p@h/db?sslmode=banana")


def test_password_with_special_characters_survives() -> None:
    url = normalize_database_url("postgresql://u:p%40ss%3Fw%26rd@h/db?sslmode=require")
    parsed = make_url(url)
    assert parsed.password == "p@ss?w&rd"
    assert parsed.query == {"ssl": "require"}


def test_settings_accept_a_neon_url() -> None:
    settings = Settings(database_url=f"{NEON}?sslmode=require&channel_binding=require")
    url = make_url(str(settings.database_url))
    assert url.drivername == "postgresql+asyncpg"
    assert url.query == {"ssl": "require"}
