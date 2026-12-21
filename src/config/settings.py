import os
from typing import Optional
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    """
    Строго типизированная конфигурация приложения через .env
    """
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # LLM Settings
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_base_url: str = Field(
        default="https://generativelanguage.googleapis.com/v1beta/openai/",
        alias="LLM_BASE_URL"
    )
    llm_model: str = Field(default="gemini-3.5-flash-lite", alias="LLM_MODEL")
    ssl_verify: bool = Field(default=False, alias="SSL_VERIFY")

    # Hotkey Triggers
    hotkey_trigger: str = Field(default="<f9>", alias="HOTKEY_TRIGGER")
    hotkey_killswitch: str = Field(default="<f12>", alias="HOTKEY_KILLSWITCH")

    # Safety Guards (0 = бесконечно без ограничений)
    max_steps_per_run: int = Field(default=0, alias="MAX_STEPS_PER_RUN", ge=0)
    action_delay_seconds: float = Field(default=0.15, alias="ACTION_DELAY_SECONDS", ge=0.0)
    type_interval_seconds: float = Field(default=0.03, alias="TYPE_INTERVAL_SECONDS", ge=0.005)
    failsafe_enabled: bool = Field(default=True, alias="FAILSAFE_ENABLED")

    # Display / Screen
    monitor_index: int = Field(default=1, alias="MONITOR_INDEX", ge=1)
    screen_downscale_factor: float = Field(default=1.0, alias="SCREEN_DOWNSCALE_FACTOR", gt=0.0, le=1.0)


settings = AppSettings()
