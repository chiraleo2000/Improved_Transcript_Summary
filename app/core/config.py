"""Centralized settings loaded from .env (base) + .env.improved (overlay).

Key Vault values are still fetched lazily via ``app.core.keyvault`` when
``USE_KEY_VAULT=true``; this module only needs the raw env bindings.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_BASE_ENV  = Path(__file__).resolve().parents[2] / ".env"
_OVERLAY   = Path(__file__).resolve().parents[2] / ".env.improved"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Load BOTH files; later file wins. Legacy .env from the other project
        # is symlinked to the first path.
        env_file=(str(_BASE_ENV), str(_OVERLAY)),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Core infra ---------------------------------------------------------
    postgres_url: str = Field(alias="POSTGRES_URL")
    redis_url:    str = Field(alias="REDIS_URL")

    # --- Auth ---------------------------------------------------------------
    jwt_secret:       str = Field(alias="JWT_SECRET")
    jwt_admin_secret: str = Field(alias="JWT_ADMIN_SECRET")
    jwt_algo:         str = Field("HS256", alias="JWT_ALGO")
    access_ttl_min:   int = Field(60, alias="ACCESS_TTL_MIN")
    fernet_key:       str = Field(alias="FERNET_KEY")
    password_salt:    str = Field("change-me", alias="PASSWORD_SALT")
    cookie_secure:    bool = Field(False, alias="COOKIE_SECURE")

    # --- Admin bootstrap ---------------------------------------------------
    admin_bootstrap_email:    str = Field("admin@example.com", alias="ADMIN_BOOTSTRAP_EMAIL")
    admin_bootstrap_password: str = Field("change-me",         alias="ADMIN_BOOTSTRAP_PASSWORD")

    # --- Azure --------------------------------------------------------------
    use_key_vault:         bool = Field(False, alias="USE_KEY_VAULT")
    azure_key_vault_url:   str | None = Field(None, alias="AZURE_KEY_VAULT_URL")

    azure_speech_key:             str | None = Field(None, alias="AZURE_SPEECH_KEY")
    azure_speech_key_backup:      str | None = Field(None, alias="AZURE_SPEECH_KEY_BACKUP")
    azure_region:                 str = Field("westus", alias="AZURE_REGION")
    azure_region_backup:          str = Field("eastus", alias="AZURE_REGION_BACKUP")
    azure_speech_endpoint:        str | None = Field(None, alias="AZURE_SPEECH_KEY_ENDPOINT")
    azure_speech_endpoint_backup: str | None = Field(None, alias="AZURE_SPEECH_KEY_ENDPOINT_BACKUP")

    azure_openai_endpoint:    str | None = Field(None, alias="AZURE_OPENAI_ENDPOINT")
    azure_openai_key:         str | None = Field(None, alias="AZURE_OPENAI_KEY")
    azure_openai_deployment:  str = Field("gpt-5-nano", alias="AZURE_OPENAI_DEPLOYMENT")
    azure_openai_api_version: str = Field("2025-04-01-preview", alias="AZURE_OPENAI_API_VERSION")

    # --- Whisper / Pyannote -------------------------------------------------
    whisper_typhoon_path:    str = Field("/models/typhoon-whisper-v3",    alias="WHISPER_TYPHOON_PATH")
    whisper_thonburian_path: str = Field("/models/thonburian-whisper-medium", alias="WHISPER_THONBURIAN_PATH")
    # OpenVINO IR directories (optimum-cli exported) used when device=xpu|npu.
    whisper_typhoon_ov_path:    str | None = Field(None, alias="WHISPER_TYPHOON_OV_PATH")
    whisper_thonburian_ov_path: str | None = Field(None, alias="WHISPER_THONBURIAN_OV_PATH")
    pyannote_hf_token:       str | None = Field(None, alias="PYANNOTE_HF_TOKEN")

    # --- GPU guard ----------------------------------------------------------
    require_gpu: bool = Field(True, alias="REQUIRE_GPU")

    # --- ASR device routing -------------------------------------------------
    # cuda | xpu (Intel Arc / iGPU via OpenVINO) | npu (Intel NPU) | cpu
    asr_typhoon_device:    str = Field("cuda", alias="ASR_TYPHOON_DEVICE")
    asr_thonburian_device: str = Field("cuda", alias="ASR_THONBURIAN_DEVICE")

    # --- Audio processing ---------------------------------------------------
    default_audio_processing: str = Field("advanced", alias="DEFAULT_AUDIO_PROCESSING")
    target_loudness_dbfs:     float = Field(-20.0, alias="TARGET_LOUDNESS_DBFS")
    noise_reduction_strength: float = Field(0.8,  alias="NOISE_REDUCTION_STRENGTH")

    # --- Upload limits ------------------------------------------------------
    upload_max_size_mb: int = Field(500, alias="UPLOAD_MAX_SIZE_MB")
    log_json:           bool = Field(False, alias="LOG_JSON")

    # --- Portal URLs --------------------------------------------------------
    user_portal_url:  str = Field("/app",   alias="USER_PORTAL_URL")
    admin_portal_url: str = Field("/admin", alias="ADMIN_PORTAL_URL")

    cors_allow_origins: List[str] = Field(default_factory=lambda: ["*"])

    # Languages map (JSON in env)
    allowed_langs_raw: str | None = Field(None, alias="ALLOWED_LANGS")

    # ------------------------------------------------------------------
    @field_validator("cors_allow_origins", mode="before")
    @classmethod
    def _split_origins(cls, v):
        if isinstance(v, str):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @property
    def allowed_langs(self) -> dict[str, str]:
        if not self.allowed_langs_raw:
            return {"th-TH": "Thai", "en-US": "English (US)"}
        try:
            return json.loads(self.allowed_langs_raw)
        except Exception:
            return {"th-TH": "Thai", "en-US": "English (US)"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
