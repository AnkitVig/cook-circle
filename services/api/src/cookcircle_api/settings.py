"""Runtime configuration.

Values come from environment variables, `services/api/.env`, or one file per secret in
`COOKCIRCLE_SECRETS_DIR` (e.g. `/run/secrets/anthropic_api_key`), in that order of precedence
(D-091). Every external integration is optional: when its settings are missing the feature
reports `configured: false` and falls back deterministically.
"""

import os
from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_SECRETS_DIR = os.environ.get("COOKCIRCLE_SECRETS_DIR")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Tests point this at an empty file so a developer's local .env never leaks into them.
        env_file=os.environ.get("COOKCIRCLE_ENV_FILE", ".env"),
        extra="ignore",
        secrets_dir=_SECRETS_DIR if _SECRETS_DIR and os.path.isdir(_SECRETS_DIR) else None,
    )

    environment: Literal["local", "test", "dev", "staging", "production"] = "local"
    public_base_url: str = "http://127.0.0.1:8000"
    web_base_url: str = "http://127.0.0.1:3000"
    cors_origins: list[str] = ["http://127.0.0.1:3000", "http://localhost:3000"]
    # Forwarding headers are honoured only from these proxies (ALB / Cloudflare egress ranges).
    trusted_proxy_cidrs: list[str] = []

    # Databases (D-094). User traffic uses the non-owner role; the worker its own role.
    database_url: str = "postgresql+asyncpg://cookcircle_api:cookcircle_api@127.0.0.1:54322/postgres"
    worker_database_url: str = (
        "postgresql+asyncpg://cookcircle_worker:cookcircle_worker@127.0.0.1:54322/postgres"
    )
    migration_database_url: str = "postgresql+asyncpg://postgres:postgres@127.0.0.1:54322/postgres"
    db_pool_size: int = 10

    # Identity (D-020, D-021). Tokens are verified against the issuer's JWKS.
    supabase_url: str = "http://127.0.0.1:54321"
    jwt_jwks_url: str | None = None
    jwt_jwks_json: str | None = None  # static JWKS, used by tests and air-gapped setups
    jwt_issuer: str | None = None
    jwt_audience: str = "authenticated"
    jwt_algorithms: list[str] = ["ES256", "RS256"]
    supabase_secret_key: SecretStr | None = None  # server-only: auth admin + storage

    # Storage (Supabase Storage locally; S3-compatible later).
    storage_quarantine_bucket: str = "quarantine"
    storage_public_bucket: str = "media-public"
    storage_private_bucket: str = "media-private"
    storage_restricted_bucket: str = "trust-safety-evidence"  # CSAM evidence; never served (D-131)
    media_max_bytes: int = 15 * 1024 * 1024
    media_upload_ttl_seconds: int = 15 * 60  # an unfinished upload is purged after this

    # Pepper for invite tokens/codes and email digests (HMAC); rotate by re-issuing invites.
    token_pepper: SecretStr = SecretStr("local-dev-token-pepper-change-me")
    invite_ttl_days: int = 7
    deletion_grace_days: int = 7

    # Analytics (D-040). Identity is HMAC(user_id, salt); events dropped without consent.
    analytics_salt: SecretStr = SecretStr("local-dev-analytics-salt-change-me")
    posthog_api_key: SecretStr | None = None
    posthog_host: str = "https://us.i.posthog.com"

    # AI (D-053). Without a key, explanations use templates and receipts stay disabled.
    anthropic_api_key: SecretStr | None = None
    ai_explainer_model: str = "claude-haiku-4-5-20251001"
    ai_receipt_model: str = "claude-sonnet-5-5"
    ai_timeout_seconds: float = 3.0
    ai_receipt_timeout_seconds: float = 30.0

    # Receipt import (C2-B). Images stay in the private bucket and are deleted after retention.
    receipt_max_bytes: int = 10 * 1024 * 1024
    receipt_image_retention_days: int = 30

    # Notifications (D-035).
    expo_access_token: SecretStr | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    email_from: str = "CookCircle <no-reply@cookcircle.app>"

    # Trust and safety (D-064). With no provider, public images are never published.
    csam_provider: Literal["none", "photodna", "safer", "cloudflare"] = "none"
    csam_api_key: SecretStr | None = None
    csam_endpoint: str | None = None

    # Chat (D-070, gap 25): Realtime plan connection limit used by the scale trigger.
    chat_realtime_connection_limit: int = 500

    # Device attestation (D-024).
    apple_team_id: str | None = None
    ios_bundle_id: str = "app.cookcircle.mobile"
    android_package: str = "app.cookcircle.mobile"
    play_integrity_credentials_file: str | None = None
    attestation_enforce: bool = False

    # Billing (D-080).
    revenuecat_webhook_secret: SecretStr | None = None

    # Food data (Part 1d).
    fdc_api_key: SecretStr | None = None
    open_food_facts_user_agent: str = "CookCircle/0.1 (contact: dev@cookcircle.app)"
    open_food_facts_enabled: bool = False  # ODbL legal review first
    open_food_facts_base_url: str = "https://world.openfoodfacts.org"
    open_food_facts_timeout_seconds: float = 5.0
    external_food_cache_days: int = 30

    # Observability (D-034).
    sentry_dsn: SecretStr | None = None
    log_level: str = "INFO"

    # ML (D-055).
    model_dir: str = "var/models"

    @property
    def jwks_url(self) -> str:
        return self.jwt_jwks_url or f"{self.supabase_url}/auth/v1/.well-known/jwks.json"

    @property
    def issuer(self) -> str:
        return self.jwt_issuer or f"{self.supabase_url}/auth/v1"

    def integrations(self) -> dict[str, bool]:
        """Which optional integrations are configured, for the staff health page."""
        return {
            "posthog": self.posthog_api_key is not None,
            "anthropic": self.anthropic_api_key is not None,
            "expo_push": self.expo_access_token is not None,
            "smtp": self.smtp_host is not None,
            "csam_scanning": self.csam_provider != "none" and self.csam_api_key is not None,
            "app_attest": self.apple_team_id is not None,
            "play_integrity": self.play_integrity_credentials_file is not None,
            "revenuecat": self.revenuecat_webhook_secret is not None,
            "fdc_api": self.fdc_api_key is not None,
            "open_food_facts": self.open_food_facts_enabled,
            "supabase_admin": self.supabase_secret_key is not None,
            "sentry": self.sentry_dsn is not None,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
