"""Herramientas que el modelo de IA puede pedir ejecutar.

El modelo NUNCA escribe SQL: solo elige una de estas funciones y sus parámetros.
Cada función ejecuta una consulta fija y parametrizada, de solo lectura.
Para adaptar el bot a otro cliente, normalmente solo se cambia este archivo.
"""
import json
from typing import Any

from sqlalchemy import and_, func, or_, select

from app.db import engine, productos

MAX_RESULTADOS = 5

COLUMNAS = [
    productos.c.sku, productos.c.nombre, productos.c.categoria, productos.c.marca,
    productos.c.precio, productos.c.stock, productos.c.atributos,
]


def _filas(stmt) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(stmt)]


def _contiene(columna, valor: str):
    return func.lower(columna).like(f"%{valor.lower()}%")


def buscar_productos(texto: str, solo_con_stock: bool = False) -> list[dict]:
    """Busca por nombre, SKU, marca, categoría o atributos. Cada palabra debe aparecer."""
    condiciones = [productos.c.activo.is_(True)]
    for palabra in texto.split():
        condiciones.append(or_(
            _contiene(productos.c.nombre, palabra),
            _contiene(productos.c.sku, palabra),
            _contiene(productos.c.marca, palabra),
            _contiene(productos.c.categoria, palabra),
            _contiene(productos.c.atributos, palabra),
        ))
    if solo_con_stock:
        condiciones.append(productos.c.stock > 0)
    stmt = select(*COLUMNAS).where(and_(*condiciones)).order_by(productos.c.nombre).limit(10)
    return _filas(stmt)


def consultar_stock(sku: str) -> dict:
    """Stock y precio de un producto exacto por SKU."""
    stmt = select(*COLUMNAS, productos.c.descripcion).where(
        func.upper(productos.c.sku) == sku.upper().strip(), productos.c.activo.is_(True)
    )
    filas = _filas(stmt)
    return filas[0] if filas else {"error": f"No existe el SKU {sku}"}


def buscar_similares(sku: str, atributos_clave: list[str] | None = None,
                     precio_max: int | None = None, margen_precio: float = 0.35) -> list[dict]:
    """Productos de la misma categoría, con stock, en un rango de precio parecido.

    atributos_clave: textos que deben coincidir (ej. ["talla: 42"]) para que la alternativa sirva.
    Ordena por cercanía de precio al producto original.
    """
    base = consultar_stock(sku)
    if "error" in base:
        return [base]
    precio = base["precio"]
    minimo = int(precio * (1 - margen_precio))
    maximo = precio_max if precio_max is not None else int(precio * (1 + margen_precio))

    condiciones = [
        productos.c.activo.is_(True),
        productos.c.categoria == base["categoria"],
        productos.c.sku != base["sku"],
        productos.c.stock > 0,
        productos.c.precio.between(minimo, maximo),
    ]
    for atributo in atributos_clave or []:
        condiciones.append(_contiene(productos.c.atributos, atributo))

    stmt = (
        select(*COLUMNAS)
        .where(and_(*condiciones))
        .order_by(func.abs(productos.c.precio - precio))
        .limit(MAX_RESULTADOS)
    )
    return _filas(stmt)


# ---- Definición de herramientas para el modelo (formato de la API de Anthropic) ----
DEFINICIONES = [
    {
        "name": "buscar_productos",
        "description": (
            "Busca productos del catálogo por texto libre (nombre, marca, categoría, SKU o atributos "
            "como talla o color). Úsala primero cuando el vendedor menciona un producto sin SKU."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "texto": {"type": "string", "description": "Palabras clave, ej. 'runner pro 42'"},
                "solo_con_stock": {"type": "boolean", "description": "true para mostrar solo disponibles"},
            },
            "required": ["texto"],
        },
    },
    {
        "name": "consultar_stock",
        "description": "Devuelve stock, precio y detalle de un producto exacto por su SKU.",
        "input_schema": {
            "type": "object",
            "properties": {"sku": {"type": "string"}},
            "required": ["sku"],
        },
    },
    {
        "name": "buscar_similares",
        "description": (
            "Busca alternativas con stock a un producto (misma categoría, precio parecido). "
            "Úsala cuando un producto no tiene stock o el vendedor pide opciones parecidas. "
            "Pasa en atributos_clave lo que el cliente no puede cambiar, como la talla."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "sku": {"type": "string", "description": "SKU del producto original"},
                "atributos_clave": {
                    "type": "array", "items": {"type": "string"},
                    "description": "Ej. ['talla: 42'] o ['alimentación: batería']",
                },
                "precio_max": {"type": "integer", "description": "Precio máximo en pesos, si el cliente lo indicó"},
            },
            "required": ["sku"],
        },
    },
]

_FUNCIONES = {
    "buscar_productos": buscar_productos,
    "consultar_stock": consultar_stock,
    "buscar_similares": buscar_similares,
}


def ejecutar(nombre: str, argumentos: dict) -> str:
    """Ejecuta una herramienta y devuelve el resultado como JSON para el modelo."""
    funcion = _FUNCIONES.get(nombre)
    if funcion is None:
        return json.dumps({"error": f"Herramienta desconocida: {nombre}"})
    try:
        return json.dumps(funcion(**argumentos), ensure_ascii=False, default=str)
    except Exception as e:  # el modelo recibe el error y puede corregir
        return json.dumps({"error": str(e)})
