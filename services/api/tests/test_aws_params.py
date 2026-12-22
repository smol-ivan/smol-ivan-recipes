"""Secrets from SSM Parameter Store: only when the parameter names are configured."""

from typing import Any
from unittest.mock import MagicMock

import pytest

from app.aws_params import load_ssm_settings, read_parameter
from app.config import get_settings

DB = "/smol-ivan-recipes/prod/database-url"
USDA = "/smol-ivan-recipes/prod/usda-api-key"
GITHUB = "/smol-ivan-recipes/prod/github-dispatch-token"


def _client(values: dict[str, str], invalid: list[str] | None = None) -> MagicMock:
    client = MagicMock()

    def get_parameters(**kwargs: Any) -> dict[str, Any]:
        found = [{"Name": n, "Value": values[n]} for n in kwargs["Names"] if n in values]
        return {"Parameters": found, "InvalidParameters": invalid or []}

    client.get_parameters.side_effect = get_parameters
    return client


def test_without_parameter_names_ssm_is_never_called() -> None:
    client = _client({})
    assert load_ssm_settings({}, client) == {}
    client.get_parameters.assert_not_called()


def test_reads_every_configured_parameter_in_one_call_with_decryption() -> None:
    client = _client({DB: "postgresql://u:p@h/db", USDA: "key"})
    environ = {"DATABASE_URL_SSM_PARAMETER": DB, "USDA_API_KEY_SSM_PARAMETER": USDA}
    assert load_ssm_settings(environ, client) == {
        "database_url": "postgresql://u:p@h/db",
        "usda_api_key": "key",
    }
    client.get_parameters.assert_called_once_with(Names=[DB, USDA], WithDecryption=True)


def test_a_missing_parameter_fails_startup() -> None:
    client = _client({}, invalid=[DB])
    with pytest.raises(RuntimeError, match="not found"):
        load_ssm_settings({"DATABASE_URL_SSM_PARAMETER": DB}, client)


def test_settings_are_built_once_and_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def fake_load() -> dict[str, str]:
        calls.append(1)
        return {"database_url": "postgresql://u:p@h/db?sslmode=require", "usda_api_key": "key"}

    monkeypatch.setattr("app.config.load_ssm_settings", fake_load)
    get_settings.cache_clear()
    try:
        first = get_settings()
        assert get_settings() is first
        assert len(calls) == 1
        assert str(first.database_url).startswith("postgresql+asyncpg://u:p@h/db")
        assert first.usda_api_key is not None
        assert first.usda_api_key.get_secret_value() == "key"
    finally:
        get_settings.cache_clear()


def test_the_github_token_is_one_of_the_secrets() -> None:
    client = _client({GITHUB: "github_pat_x"})
    environ = {"GITHUB_DISPATCH_TOKEN_SSM_PARAMETER": GITHUB}
    assert load_ssm_settings(environ, client) == {"github_dispatch_token": "github_pat_x"}


def test_read_parameter_reads_one_value_now_with_decryption() -> None:
    client = MagicMock()
    client.get_parameter.return_value = {"Parameter": {"Name": GITHUB, "Value": "rotated"}}
    assert read_parameter(GITHUB, client) == "rotated"
    client.get_parameter.assert_called_once_with(Name=GITHUB, WithDecryption=True)
