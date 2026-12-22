from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "Utility Management Dashboard API"
    app_version: str = "0.1.0"
    environment: Literal["development", "testing", "production"] = "development"
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )
    database_url: SecretStr | None = None

    # Conservative synchronous HTTP API evaluation bounds (<= orchestrator service caps)
    telemetry_api_max_span_days: int = Field(default=31, ge=1, le=366)
    telemetry_api_max_raw_records: int = Field(default=2000, ge=1, le=10000)
    telemetry_api_max_meter_ids: int = Field(default=100, ge=1, le=500)
    telemetry_api_max_parameter_ids: int = Field(default=200, ge=1, le=1000)
    telemetry_api_max_aggregation_windows: int = Field(default=200, ge=1, le=1000)
    telemetry_api_max_instant_timestamps: int = Field(default=200, ge=1, le=1000)

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            origins = [origin.strip() for origin in value.split(",") if origin.strip()]
            return origins or ["http://localhost:5173"]
        return value


settings = Settings()
