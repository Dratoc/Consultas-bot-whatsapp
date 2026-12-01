"""Configuración leída desde variables de entorno (en Railway: pestaña Variables)."""
import os

from dotenv import load_dotenv

load_dotenv()


def _lista(valor: str) -> set[str]:
    return {v.strip().lstrip("+") for v in valor.split(",") if v.strip()}


# --- WhatsApp (Meta Cloud API) ---
WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "")
WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
# Identificador de la cuenta de WhatsApp Business (WABA). Si está, el bot suscribe la cuenta
# a la app al arrancar, para que Meta le reenvíe los mensajes entrantes al webhook.
WHATSAPP_WABA_ID = os.getenv("WHATSAPP_WABA_ID", "")
WHATSAPP_VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
WHATSAPP_APP_SECRET = os.getenv("WHATSAPP_APP_SECRET", "")  # para validar la firma de Meta
GRAPH_API_VERSION = os.getenv("GRAPH_API_VERSION", "v25.0")

# --- IA ---
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")

# --- Base de datos ---
# Railway entrega postgresql://...; SQLAlchemy con psycopg3 necesita postgresql+psycopg://
_db = os.getenv("DATABASE_URL", "sqlite:///./demo.db")
if _db.startswith("postgres://"):
    _db = _db.replace("postgres://", "postgresql+psycopg://", 1)
elif _db.startswith("postgresql://"):
    _db = _db.replace("postgresql://", "postgresql+psycopg://", 1)
DATABASE_URL = _db
if "://" not in DATABASE_URL:
    raise RuntimeError(
        f"DATABASE_URL no es una dirección válida (empieza con {DATABASE_URL[:14]!r}). "
        "En Railway: servicio del bot > Variables > New Variable > Add Reference y elige "
        "DATABASE_URL de la base PostgreSQL. Si escribes ${{Postgres.DATABASE_URL}} a mano, "
        "'Postgres' debe ser el nombre exacto del cuadro de la base."
    )

# Carga productos de ejemplo si la tabla está vacía
SEED_DEMO = os.getenv("SEED_DEMO", "true").lower() == "true"

# --- Seguridad ---
# Números autorizados, con código de país y sin "+", separados por coma. Ej: 56912345678,56987654321
VENDEDORES_AUTORIZADOS = _lista(os.getenv("VENDEDORES_AUTORIZADOS", ""))
# Token para usar /prueba sin WhatsApp
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")

NOMBRE_EMPRESA = os.getenv("NOMBRE_EMPRESA", "la empresa")
HISTORIAL_MENSAJES = int(os.getenv("HISTORIAL_MENSAJES", "10"))
