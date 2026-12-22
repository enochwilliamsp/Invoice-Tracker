"""Settings, read from environment variables each time so tests can change them."""
import os


def database_path() -> str:
    return os.getenv("DATABASE_PATH", "invoices.db")


def sender_name() -> str:
    return os.getenv("SENDER_NAME", "Ama Mensah")


def sender_company() -> str:
    return os.getenv("SENDER_COMPANY", "Brightline Studio")


def ai_provider() -> str:
    return os.getenv("AI_PROVIDER", "json").strip().lower()


def ai_api_url() -> str:
    return os.getenv("AI_API_URL", "").strip()


def ai_api_key() -> str:
    return os.getenv("AI_API_KEY", "").strip()


def ai_model() -> str:
    return os.getenv("AI_MODEL", "").strip()


def ai_timeout() -> float:
    return float(os.getenv("AI_TIMEOUT_SECONDS", "8"))
