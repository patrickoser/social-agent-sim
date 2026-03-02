"""
Application settings loaded from .env file.

IMPORTANT: Never commit .env to version control.
Copy .env.example to .env and fill in your actual keys.
The .env file is listed in .gitignore.
"""
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        # Raise a clear error if .env is missing a required field
        extra="ignore",
    )

    # --- Required secrets (no defaults — will raise if missing from .env) ---
    anthropic_api_key: str = Field(alias="ANTHROPIC_API_KEY")
    discord_bot_token: str = Field(alias="DISCORD_BOT_TOKEN")
    discord_guild_id: int = Field(alias="DISCORD_GUILD_ID")

    # --- Simulation settings (safe defaults) ---
    simulation_tick_seconds: int = Field(300, alias="SIMULATION_TICK_SECONDS")
    simulation_db_path: str = Field("data/simulation.db", alias="SIMULATION_DB_PATH")
    simulation_log_level: str = Field("INFO", alias="SIMULATION_LOG_LEVEL")
    # Token budget per session (0 = unlimited). Agents pause when hit.
    # For testing: set to 5000 to allow ~10-20 agent decisions then go quiet.
    max_tokens_per_session: int = Field(0, alias="MAX_TOKENS_PER_SESSION")
    # Auto-shutdown after this many minutes (0 = run until manually stopped).
    # Set e.g. 60 to have the simulation end itself after 1 hour.
    simulation_duration_minutes: int = Field(0, alias="SIMULATION_DURATION_MINUTES")

    # --- Claude model ---
    claude_model: str = Field("claude-sonnet-4-6", alias="CLAUDE_MODEL")

    # --- Social media (all off by default) ---
    instagram_enabled: bool = Field(False, alias="INSTAGRAM_ENABLED")
    instagram_access_token: str = Field("", alias="INSTAGRAM_ACCESS_TOKEN")

    twitter_enabled: bool = Field(False, alias="TWITTER_ENABLED")
    twitter_api_key: str = Field("", alias="TWITTER_API_KEY")
    twitter_api_secret: str = Field("", alias="TWITTER_API_SECRET")
    twitter_access_token: str = Field("", alias="TWITTER_ACCESS_TOKEN")
    twitter_access_secret: str = Field("", alias="TWITTER_ACCESS_SECRET")

    youtube_enabled: bool = Field(False, alias="YOUTUBE_ENABLED")
    youtube_api_key: str = Field("", alias="YOUTUBE_API_KEY")

    # --- GitHub publishing (off by default) ---
    github_enabled: bool = Field(False, alias="GITHUB_ENABLED")
    github_token: str = Field("", alias="GITHUB_TOKEN")
    github_org: str = Field("", alias="GITHUB_ORG")
    github_pages_enabled: bool = Field(False, alias="GITHUB_PAGES_ENABLED")

    # --- Artifact generation model (Haiku = 7x cheaper than Sonnet) ---
    artifact_model: str = Field("claude-haiku-4-5-20251001", alias="ARTIFACT_MODEL")

    @field_validator("anthropic_api_key", "discord_bot_token")
    @classmethod
    def must_not_be_placeholder(cls, v: str, info) -> str:
        placeholders = {"your_anthropic_api_key_here", "your_discord_bot_token_here", ""}
        if v in placeholders:
            raise ValueError(
                f"{info.field_name} is not set. "
                "Copy .env.example to .env and fill in your real API keys."
            )
        return v


_settings: Settings | None = None


def get_settings() -> Settings:
    """Return a cached Settings instance. Call this everywhere instead of instantiating Settings directly."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
