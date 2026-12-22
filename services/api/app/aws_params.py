"""Secrets from SSM Parameter Store, read once at startup.

On Lambda the function gets the *names* of its secret parameters in environment variables
(never the values). `get_settings()` reads them on the first call, which happens at cold
start, and caches the settings in memory, so warm invocations do not call SSM again.
Locally none of these variables is set and everything comes from the environment or `.env`.
"""

import os
from collections.abc import Mapping
from typing import TYPE_CHECKING

import boto3

if TYPE_CHECKING:
    from mypy_boto3_ssm import SSMClient

# Environment variable that holds a parameter name -> the setting its value fills.
SSM_PARAMETER_SETTINGS: dict[str, str] = {
    "DATABASE_URL_SSM_PARAMETER": "database_url",
    "USDA_API_KEY_SSM_PARAMETER": "usda_api_key",
    "GITHUB_DISPATCH_TOKEN_SSM_PARAMETER": "github_dispatch_token",
}


def load_ssm_settings(
    environ: Mapping[str, str] | None = None,
    client: "SSMClient | None" = None,
) -> dict[str, str]:
    """Setting name -> decrypted value, for every `*_SSM_PARAMETER` variable that is set.

    A name that is set but cannot be read raises: starting without the database URL would
    only fail later and more confusingly.
    """
    environ = os.environ if environ is None else environ
    names = {
        setting: environ[variable]
        for variable, setting in SSM_PARAMETER_SETTINGS.items()
        if environ.get(variable)
    }
    if not names:
        return {}

    client = client or boto3.client("ssm")
    response = client.get_parameters(Names=sorted(set(names.values())), WithDecryption=True)
    if response["InvalidParameters"]:
        raise RuntimeError(f"SSM parameters not found: {', '.join(response['InvalidParameters'])}")
    values = {parameter["Name"]: parameter["Value"] for parameter in response["Parameters"]}
    return {setting: values[name] for setting, name in names.items()}


def read_parameter(name: str, client: "SSMClient | None" = None) -> str:
    """The decrypted value of one parameter, read now (no cache). Used to pick up a secret that
    was rotated after startup, such as the GitHub token (app/publish/github.py)."""
    client = client or boto3.client("ssm")
    response = client.get_parameter(Name=name, WithDecryption=True)
    return response["Parameter"]["Value"]
