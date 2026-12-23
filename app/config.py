import os
import secrets
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

Purpose = Literal["customer_support", "kyc_intake", "billing_help"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)
    database_url: str = "sqlite:///.state/shield.db"
    shield_secret: SecretStr | None = None
    upstream_url: AnyHttpUrl | None = None
    upstream_api_key: SecretStr | None = None
    allowed_model: str = Field(default="demo", pattern=r"^[A-Za-z0-9._:/-]{1,120}$")
    detector_timeout_ms: int = Field(default=350, ge=1, le=10000)
    vault_ttl_s: int = Field(default=30, ge=1, le=600)
    upstream_timeout_s: float = Field(default=10, gt=0, le=120)

    def key(self) -> bytes:
        if (
            self.upstream_url
            and self.upstream_url.scheme != "https"
            and self.upstream_url.host not in {"localhost", "127.0.0.1", "[::1]"}
        ):
            raise ValueError("Use HTTPS for remote upstreams")
        if self.shield_secret:
            value = self.shield_secret.get_secret_value().encode()
        else:
            path = Path(".state/key")
            path.parent.mkdir(mode=0o700, exist_ok=True)
            try:
                with os.fdopen(
                    os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
                ) as f:
                    f.write(secrets.token_bytes(32))
            except FileExistsError:
                pass
            value = path.read_bytes()
        if len(value) < 32:
            raise ValueError("SHIELD_SECRET must be at least 32 bytes")
        return value
