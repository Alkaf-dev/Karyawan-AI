from __future__ import annotations

import base64
import hashlib
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Karyawan AI"
    app_env: str = "development"
    app_debug: bool = True
    app_secret_key: str = "dev-insecure-secret-key-change-me-please"
    app_encryption_key: str = ""
    app_cors_origins: str = "http://localhost:3000"
    app_base_url: str = "http://localhost:8000"
    app_frontend_url: str = "http://localhost:3000"
    app_rate_limit_per_minute: int = 120
    app_log_level: str = "INFO"

    database_url: str = ""
    sql_echo: bool = False

    redis_url: str = "redis://localhost:6379/0"
    celery_task_always_eager: bool = False
    autonomy_enabled: bool = False

    first_owner_email: str = "owner@example.com"
    first_owner_password: str = "ChangeMe123!"
    first_owner_name: str = "Business Owner"

    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_api_key: str = ""
    google_gemini_api_key: str = ""
    default_llm_provider: str = "openai"
    default_llm_model: str = "gpt-4o-mini"
    strategy_llm_model: str = "gpt-4o"
    cheap_llm_model: str = "gpt-4o-mini"
    image_provider: str = "openai"
    image_model: str = "gpt-image-1"
    # low | medium | high (gpt-image models). Story videos use one image per scene, so this drives cost.
    image_quality: str = "medium"
    tts_provider: str = "openai"
    tts_model: str = "gpt-4o-mini-tts"
    tts_voice: str = "onyx"
    # Style guidance for models that accept it (gpt-4o-mini-tts); ignored by tts-1.
    tts_instructions: str = (
        "Bacakan dalam bahasa Indonesia yang baku dan alami, dengan gaya narator film dokumenter sejarah: "
        "tenang, jelas, berwibawa, tempo sedang, dengan jeda wajar di akhir kalimat."
    )
    video_provider: str = ""
    # Optional provider/model for writing story-video image prompts (e.g. anthropic + claude-haiku-5-5).
    # Used only when that provider has an API key; otherwise the graphic designer agent's own model.
    visual_planning_provider: str = ""
    visual_planning_model: str = ""
    # Comma-separated backups on the same provider, tried in order when the planner model is busy.
    visual_planning_fallback_models: str = ""
    # Shared secret of the render agent on the owner's computer (local ComfyUI). Empty: feature off.
    render_agent_token: str = ""
    # Scenes per story video animated by the local agent (about 11 minutes each on a laptop GPU).
    local_render_clips: int = 8

    # Sirah film: Google Flow clips the owner may make per day, and the Telegram bot that reminds them.
    film_daily_clips: int = 5
    # Draw start pictures and character sheets on the laptop (needs a 3D checkpoint there). Off: Flow
    # makes each clip from the prompt alone (Text to Video), or with the Umar/Kakek sheets the owner made
    # in Flow itself (Ingredients to Video).
    film_laptop_pictures: bool = False
    # Automatic script review: rounds of check-and-rewrite before giving up, and approved episodes kept
    # ready ahead of the owner's filming before the next script is written.
    film_auto_review: bool = True  # server-wide switch; each series also has its own auto_approve
    film_review_rounds: int = 3
    film_stock_ahead: int = 2
    # Narrator of the assembled episode video (OpenAI TTS voice and style).
    film_narrator_voice: str = "onyx"
    film_narrator_instructions: str = (
        "Bacakan dalam bahasa Indonesia yang baku dan hangat, seperti kakek yang bercerita kepada cucunya: "
        "tenang, jelas, tempo sedang, ramah untuk anak-anak."
    )
    # Indonesian subtitles burned into the assembled episode (narration and dialogue).
    film_subtitles: bool = True
    telegram_bot_token: str = ""
    telegram_bot_username: str = ""

    ffmpeg_binary: str = "ffmpeg"
    storage_backend: str = "local"
    storage_local_dir: str = "./data/media"
    s3_endpoint: str = ""
    s3_bucket: str = ""
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_region: str = ""

    youtube_client_id: str = ""
    youtube_client_secret: str = ""
    youtube_redirect_uri: str = "http://localhost:8000/api/v1/integrations/youtube/callback"

    meta_app_id: str = ""
    meta_app_secret: str = ""
    meta_redirect_uri: str = "http://localhost:8000/api/v1/integrations/meta/callback"
    meta_graph_version: str = "v21.0"

    tiktok_client_key: str = ""
    tiktok_client_secret: str = ""
    tiktok_redirect_uri: str = "http://localhost:8000/api/v1/integrations/tiktok/callback"

    x_client_id: str = ""
    x_client_secret: str = ""
    x_redirect_uri: str = "http://localhost:8000/api/v1/integrations/x/callback"

    pinterest_client_id: str = ""
    pinterest_client_secret: str = ""
    pinterest_redirect_uri: str = "http://localhost:8000/api/v1/integrations/pinterest/callback"

    web_search_provider: str = ""
    web_search_api_key: str = ""

    # ----- SaaS / self-service -----
    public_signup_enabled: bool = True
    trial_plan_key: str = "starter"
    trial_days: int = 14

    # ----- Payments -----
    # "manual": free, buyer pays by bank transfer / static QRIS and a human confirms.
    # "midtrans": Snap checkout + verified HTTP notification (pay-per-transaction fees).
    payment_provider: str = "manual"
    payment_order_ttl_hours: int = 24
    manual_payment_instructions: str = ""
    midtrans_server_key: str = ""
    midtrans_client_key: str = ""
    midtrans_is_production: bool = False

    access_token_expire_minutes: int = 60 * 12
    refresh_token_expire_days: int = 7

    @field_validator("app_cors_origins")
    @classmethod
    def strip_origins(cls, value: str) -> str:
        return value.strip()

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.app_cors_origins.split(",") if origin.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.effective_database_url.startswith("sqlite")

    @property
    def effective_database_url(self) -> str:
        if self.database_url.strip():
            url = self.database_url.strip()
            if url.startswith("postgres://"):
                return "postgresql+psycopg://" + url[len("postgres://") :]
            if url.startswith("postgresql://"):
                return "postgresql+psycopg://" + url[len("postgresql://") :]
            return url
        data_dir = BACKEND_DIR / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(data_dir / 'karyawan.db').as_posix()}"

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def midtrans_configured(self) -> bool:
        return bool(self.midtrans_server_key.strip())

    @property
    def effective_payment_provider(self) -> str:
        provider = self.payment_provider.strip().lower()
        if provider == "midtrans" and self.midtrans_configured:
            return "midtrans"
        return "manual"

    def production_config_errors(self) -> list[str]:
        """Settings that make a production deployment unsafe to start."""
        if not self.is_production:
            return []
        errors: list[str] = []
        if self.app_secret_key.startswith("dev-insecure") or len(self.app_secret_key) < 32:
            errors.append("APP_SECRET_KEY must be a random value of at least 32 characters")
        if self.first_owner_password == "ChangeMe123!":
            errors.append("FIRST_OWNER_PASSWORD is still the documented default")
        if self.payment_provider.strip().lower() == "midtrans" and not self.midtrans_configured:
            errors.append("PAYMENT_PROVIDER=midtrans requires MIDTRANS_SERVER_KEY")
        return errors

    @property
    def media_dir(self) -> Path:
        path = Path(self.storage_local_dir)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        path.mkdir(parents=True, exist_ok=True)
        return path

    def encryption_key_bytes(self) -> bytes:
        """Return a valid Fernet key. Derives a stable dev key when unset."""
        if self.app_encryption_key.strip():
            return self.app_encryption_key.strip().encode()
        digest = hashlib.sha256(("encryption:" + self.app_secret_key).encode()).digest()
        return base64.urlsafe_b64encode(digest)

    def provider_credentials(self, provider: str) -> str:
        mapping = {
            "openai": self.openai_api_key,
            "anthropic": self.anthropic_api_key,
            "gemini": self.google_gemini_api_key,
            "google": self.google_gemini_api_key,
        }
        return mapping.get(provider.lower(), "").strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
