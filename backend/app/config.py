"""Settings, read from environment variables each time so tests can change them."""
import os


def database_path() -> str:
    return os.getenv("DATABASE_PATH", "invoices.db")


def sender_name() -> str:
    return os.getenv("SENDER_NAME", "Ama Mensah")


def sender_company() -> str:
    return os.getenv("SENDER_COMPANY", "Brightline Studio")


# The hosted model from ai/backend-handoff.md. Setting ADAPTION_API_KEY is enough to use it.
ADAPTION_URL = "https://api.prod.adaptionlabs.ai/api/v1/chat/completions"
ADAPTION_MODEL = "qwen4-35b-a3b"


def adaption_api_key() -> str:
    return os.getenv("ADAPTION_API_KEY", "").strip()


def custom_api_url() -> str:
    return os.getenv("AI_API_URL", "").strip()


def ai_api_url() -> str:
    """Where to send replies, or "" when no model is set up."""
    return custom_api_url() or (ADAPTION_URL if adaption_api_key() else "")


def ai_provider() -> str:
    return os.getenv("AI_PROVIDER", "json").strip().lower() if custom_api_url() else "openai"


def ai_api_key() -> str:
    # The Adaption key is only ever sent to Adaption, never to a custom address.
    return os.getenv("AI_API_KEY", "").strip() if custom_api_url() else adaption_api_key()


def ai_model() -> str:
    return os.getenv("AI_MODEL", "").strip() or ADAPTION_MODEL


def ai_timeout() -> float:
    return float(os.getenv("AI_TIMEOUT_SECONDS", "8"))
