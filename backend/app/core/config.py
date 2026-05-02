from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_ENV: str = "dev"
    DATABASE_URL: str = "sqlite:///./app.db"
    JWT_SECRET: str = "dev-secret-change-me"
    JWT_ALG: str = "HS256"
    JWT_EXPIRES_MINUTES: int = 60 * 8

    # Comma-separated in .env (pydantic-settings cannot reliably load list[str] from .env without JSON).
    CORS_ALLOW_ORIGINS: str = (
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:3001,http://127.0.0.1:3001,"
        "http://[::1]:3000,http://[::1]:3001"
    )

    OLLAMA_BASE_URL: str = "http://localhost:11434"
    # Defaults to whatever is already installed on many Ollama setups.
    OLLAMA_CHAT_MODEL: str = "llama3.2:3b"
    OLLAMA_EMBED_MODEL: str = "nomic-embed-text"
    OLLAMA_EMBED_BATCH_SIZE: int = 16

    CHROMA_PATH: str = "./chroma"
    DOCS_PATH: str = "./data/docs"

    # Where Google OAuth callback redirects the browser after success (SPA origin, no trailing slash).
    FRONTEND_PUBLIC_URL: str = "http://127.0.0.1:3000"

    # Google OAuth (Calendar / Gmail / Sheets)
    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: str | None = None

    @field_validator("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", mode="before")
    @classmethod
    def _strip_google_oauth_secrets(cls, v: object) -> object:
        """`.env` lines like `GOOGLE_CLIENT_ID= abc` leave a leading space; strip so OAuth works."""
        if v is None:
            return None
        if isinstance(v, str):
            s = v.strip()
            return s or None
        return v

    # Example: http://127.0.0.1:8001/api/google/oauth/callback
    GOOGLE_REDIRECT_URI: str = "http://127.0.0.1:8001/api/google/oauth/callback"
    # Comma-separated scope URLs in .env
    GOOGLE_SCOPES: str = (
        "openid,"
        "https://www.googleapis.com/auth/userinfo.email,"
        # One Calendar scope covers calendarList + events.insert. Splitting readonly vs events
        # often yields tokens missing one of them → 403 "insufficient authentication scopes".
        "https://www.googleapis.com/auth/calendar,"
        "https://www.googleapis.com/auth/gmail.send,"
        # Full Sheets scope covers read (analyze) and write (update) in one token.
        "https://www.googleapis.com/auth/spreadsheets,"
        # Lets the backend verify the /spreadsheets/d/… id is a real Sheet (not Excel/shortcut) via Drive files.get.
        "https://www.googleapis.com/auth/drive.metadata.readonly"
    )

    def cors_origins_list(self) -> list[str]:
        return [s.strip() for s in self.CORS_ALLOW_ORIGINS.split(",") if s.strip()]

    def google_scopes_list(self) -> list[str]:
        return [s.strip() for s in self.GOOGLE_SCOPES.split(",") if s.strip()]


settings = Settings()

