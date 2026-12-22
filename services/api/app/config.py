"""Application settings, read from environment variables (and an optional local .env file)."""

from functools import lru_cache
from typing import Annotated, Any
from urllib.parse import parse_qsl, urlencode

from pydantic import Field, PostgresDsn, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.aws_params import load_ssm_settings

# libpq `sslmode` values that asyncpg also understands as its `ssl` argument.
_SSL_MODES = frozenset({"disable", "allow", "prefer", "require", "verify-ca", "verify-full"})


def normalize_database_url(url: str) -> str:
    """Turn a libpq-style Postgres URL (as Neon and RDS hand it out) into one asyncpg accepts.

    - `postgresql://` and `postgres://` become `postgresql+asyncpg://`.
    - `sslmode=X` becomes `ssl=X`: SQLAlchemy would pass `sslmode` to asyncpg as a keyword
      argument and the connection would fail. An explicit `ssl` wins over `sslmode`.
    - `channel_binding` is dropped: asyncpg has no such argument (Neon adds it to its URLs).

    The rest of the URL, including the password, is left untouched.
    """
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            url = "postgresql+asyncpg://" + url.removeprefix(prefix)
            break
    if not url.startswith("postgresql+asyncpg://") or "?" not in url:
        return url

    base, _, query = url.partition("?")
    params = parse_qsl(query, keep_blank_values=True)
    names = {name for name, _ in params}
    result: list[tuple[str, str]] = []
    for name, value in params:
        if name == "channel_binding":
            continue
        if name == "sslmode":
            if value not in _SSL_MODES:
                raise ValueError(f"unsupported sslmode {value!r} in DATABASE_URL")
            if "ssl" in names:
                continue
            name = "ssl"
        result.append((name, value))
    return f"{base}?{urlencode(result)}" if result else base


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: PostgresDsn

    # Small pool with generous timeouts: the target is a serverless Postgres that may need
    # several seconds to wake up, reached from Lambda functions that each hold their own pool.
    db_pool_size: int = Field(default=2, ge=1)
    db_max_overflow: int = Field(default=3, ge=0)
    db_pool_timeout: float = Field(default=30, gt=0)
    db_connect_timeout: float = Field(default=15, gt=0)
    db_pool_recycle: int = Field(default=300, ge=-1)
    db_use_null_pool: bool = False

    log_level: str = "INFO"

    # Serve only published recipes to anonymous requests: a request with a valid access token
    # sees drafts too (D79). The deployed API sets it.
    published_only: bool = False

    # Cognito sign-in. Off locally, so the API works without Cognito; the deployed API must turn
    # it on (create_app refuses to start in production without it). When on, protected routes
    # need a valid access token of COGNITO_CLIENT_ID, issued by COGNITO_USER_POOL_ID.
    auth_enabled: bool = False
    cognito_user_pool_id: str | None = Field(default=None, pattern=r"^[\w-]+_[0-9a-zA-Z]+$")
    cognito_client_id: str | None = None
    # How long the user pool's signing keys (JWKS) are kept in memory.
    jwks_cache_ttl_s: float = Field(default=3600, gt=0)

    # Deployment environment. "production" makes development-only tools, such as the seed,
    # refuse to run.
    app_env: str = "development"

    # USDA FoodData Central. The key stays on the server: the browser calls our API, not USDA.
    usda_api_key: SecretStr | None = None
    usda_timeout_s: float = Field(default=10, gt=0)
    # Recent searches are kept in memory to spare the request quota (3600 an hour per key).
    usda_cache_ttl_s: float = Field(default=3600, ge=0)
    usda_cache_max: int = Field(default=200, ge=1)

    # Publishing the site (D96): POST /admin/publish launches the site deploy of ci.yml through
    # GitHub's workflow_dispatch. Off locally, where nothing is deployed. The token is a
    # fine-grained PAT limited to this repository with Actions: read and write (D98).
    publish_enabled: bool = False
    github_dispatch_token: SecretStr | None = None
    # Where the token lives in SSM: on a 401 from GitHub it is read again from here once, so a
    # rotated token works without restarting the Lambda.
    github_dispatch_token_ssm_parameter: str | None = None
    # Not GITHUB_*: GitHub Actions sets GITHUB_REPOSITORY, GITHUB_WORKFLOW, GITHUB_REF and
    # GITHUB_API_URL in every job, and they would silently replace these.
    publish_repository: str = Field(
        default="smol-ivan/smol-ivan-recipes", pattern=r"^[\w.-]+/[\w.-]+$"
    )
    publish_workflow: str = "ci.yml"
    publish_ref: str = "main"
    publish_github_api_url: str = "https://api.github.com"
    publish_timeout_s: float = Field(default=10, gt=0)

    # AI ingestion (Amazon Bedrock). Credentials are never settings: boto3 finds them through
    # the standard AWS chain (AWS_PROFILE, SSO, environment, instance role).
    bedrock_region: str = "us-west-2"
    # An inference profile id ("us." prefix): Claude Haiku cannot be invoked directly there.
    bedrock_model_id: str = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    ingest_max_tokens: int = Field(default=4096, ge=256, le=32_000)
    # Below the 30 s that API Gateway allows a whole request (the Lambda gives up at 28 s).
    ingest_timeout_s: float = Field(default=25, gt=0)
    ingest_max_text_chars: int = Field(default=20_000, ge=1)
    ingest_max_images: int = Field(default=5, ge=1, le=20)
    # Largest image accepted, and the longest side an image is reduced to before it is sent.
    ingest_max_image_bytes: int = Field(default=8 * 1024 * 1024, ge=1)
    ingest_image_max_side: int = Field(default=1568, ge=64)

    # Browser origins allowed to call the API (CORS), comma separated, such as
    # "http://localhost:4321" for the Astro dev server. Empty: no CORS headers at all.
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def cognito_when_auth_enabled(self) -> "Settings":
        if self.auth_enabled and not (self.cognito_user_pool_id and self.cognito_client_id):
            raise ValueError("AUTH_ENABLED needs COGNITO_USER_POOL_ID and COGNITO_CLIENT_ID")
        return self

    @property
    def cognito_issuer(self) -> str | None:
        """The ``iss`` of the user pool's tokens; the region is the pool id's prefix."""
        if not self.cognito_user_pool_id:
            return None
        region = self.cognito_user_pool_id.split("_", 1)[0]
        return f"https://cognito-idp.{region}.amazonaws.com/{self.cognito_user_pool_id}"

    @field_validator("database_url", mode="before")
    @classmethod
    def use_asyncpg_driver(cls, value: object) -> object:
        """Accept URLs as Neon and RDS hand them out (see normalize_database_url)."""
        if isinstance(value, str):
            return normalize_database_url(value)
        return value


@lru_cache
def get_settings() -> Settings:
    # On Lambda the secrets come from SSM (names in *_SSM_PARAMETER variables); the cache keeps
    # them in memory for the life of the execution environment. Locally this adds nothing.
    secrets: dict[str, Any] = dict(load_ssm_settings())
    return Settings(**secrets)
