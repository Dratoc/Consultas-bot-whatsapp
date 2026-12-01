"""Conexión a la base de datos y definición de tablas.

Funciona igual con PostgreSQL (Railway) y SQLite (pruebas locales).
Con un cliente real, la tabla `productos` se reemplaza por una vista o una
sincronización desde su ERP con estas mismas columnas.
"""
from pathlib import Path

from sqlalchemy import (
    Boolean, Column, DateTime, Integer, MetaData, String, Table, Text,
    create_engine, func, select, text,
)

from app import config

engine = create_engine(config.DATABASE_URL, pool_pre_ping=True, future=True)
metadata = MetaData()

productos = Table(
    "productos", metadata,
    Column("sku", String(40), primary_key=True),
    Column("nombre", String(200), nullable=False),
    Column("categoria", String(80), nullable=False, index=True),
    Column("marca", String(80)),
    Column("precio", Integer, nullable=False),
    Column("stock", Integer, nullable=False, server_default="0"),
    Column("atributos", String(500)),   # texto libre: "color: negro; talla: 42; material: cuero"
    Column("descripcion", String(1000)),
    Column("activo", Boolean, nullable=False, server_default=text("true")),
)

# Historial de conversación por número (memoria del bot y auditoría)
mensajes = Table(
    "mensajes", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("numero", String(30), nullable=False, index=True),
    Column("rol", String(10), nullable=False),
    Column("contenido", Text, nullable=False),
    Column("creado", DateTime, nullable=False, server_default=func.now()),
)

# Ids de mensajes de WhatsApp ya procesados (Meta reintenta los envíos)
mensajes_procesados = Table(
    "mensajes_procesados", metadata,
    Column("wamid", String(200), primary_key=True),
    Column("creado", DateTime, nullable=False, server_default=func.now()),
)

SEED = Path(__file__).resolve().parent.parent / "db" / "seed.sql"


def inicializar() -> None:
    """Crea las tablas si no existen y, si corresponde, carga productos de ejemplo."""
    metadata.create_all(engine)
    if not config.SEED_DEMO:
        return
    with engine.begin() as conn:
        if conn.execute(select(func.count()).select_from(productos)).scalar():
            return
        for sentencia in SEED.read_text(encoding="utf-8").split(";\n"):
            if sentencia.strip():
                conn.execute(text(sentencia))
