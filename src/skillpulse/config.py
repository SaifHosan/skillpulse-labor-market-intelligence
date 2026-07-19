"""Typed configuration for SkillPulse."""

from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings loaded from ``SKILLPULSE_*`` environment variables."""

    model_config = SettingsConfigDict(env_prefix="SKILLPULSE_", extra="ignore")

    data_dir: Path = Field(default=Path("data"))
    log_level: str = Field(default="INFO")
    usajobs_api_key: str | None = Field(default=None, repr=False)
    usajobs_user_agent: str | None = Field(default=None)
    nyc_jobs_dataset_id: str = Field(default="kpav-sd4t")
    esco_package_path: Path | None = Field(default=None)
    esco_version: str | None = Field(default=None)
    esco_language: str = Field(default="en")

    @field_validator("data_dir")
    @classmethod
    def resolve_data_dir(cls, value: Path) -> Path:
        """Resolve relative data paths from the repository root."""
        if value.is_absolute():
            return value
        return (REPOSITORY_ROOT / value).resolve()

    @field_validator("esco_package_path")
    @classmethod
    def resolve_esco_package_path(cls, value: Path | None) -> Path | None:
        """Resolve an optional ESCO package path from the repository root."""
        if value is None or value.is_absolute():
            return value
        return (REPOSITORY_ROOT / value).resolve()

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        """Normalize and validate the configured logging level."""
        normalized = value.upper()
        supported = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}
        if normalized not in supported:
            msg = f"log_level must be one of {sorted(supported)}"
            raise ValueError(msg)
        return normalized

    @property
    def data_directories(self) -> tuple[Path, ...]:
        """Return the managed data directories checked by the CLI doctor."""
        return tuple(
            self.data_dir / name for name in ("raw", "interim", "processed", "samples")
        )


def get_settings() -> Settings:
    """Load and return SkillPulse settings from the environment."""
    return Settings()
