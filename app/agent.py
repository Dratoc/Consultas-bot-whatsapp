"""El agente: conversa con el modelo de IA y ejecuta las herramientas que pida."""
import logging

from anthropic import Anthropic
from sqlalchemy import insert, select

from app import config, tools
from app.db import engine, mensajes

log = logging.getLogger("agente")

MAX_VUELTAS = 6  # límite de llamadas a herramientas por pregunta

PROMPT_SISTEMA = f"""Eres el asistente de inventario de los vendedores de {config.NOMBRE_EMPRESA}.
Respondes por WhatsApp, así que sé breve y claro.

Reglas:
- Usa SIEMPRE las herramientas para stock, precios y productos. Nunca inventes datos.
- Si un producto no tiene stock, busca alternativas con buscar_similares y ofrece las mejores
  (máximo 3), indicando nombre, precio y unidades disponibles.
- Respeta lo que el cliente no puede cambiar (talla, voltaje, medida) usando atributos_clave.
- Si la búsqueda da varios productos posibles, pregunta cuál es o muestra las opciones.
- Precios en pesos chilenos con punto de miles (ej. $59.990).
- Si no encuentras algo, dilo directamente.
- Solo hablas de productos e inventario; para otros temas, indica amablemente que no puedes ayudar.
- Formato WhatsApp: *negrita* con un asterisco, listas con guion. Sin tablas ni markdown con #.
"""

_cliente: Anthropic | None = None


def cliente() -> Anthropic:
    global _cliente
    if _cliente is None:
        _cliente = Anthropic(api_key=config.ANTHROPIC_API_KEY)
    return _cliente


def _historial(numero: str) -> list[dict]:
    stmt = (
        select(mensajes.c.rol, mensajes.c.contenido)
        .where(mensajes.c.numero == numero)
        .order_by(mensajes.c.id.desc())
        .limit(config.HISTORIAL_MENSAJES)
    )
    with engine.connect() as conn:
        filas = list(conn.execute(stmt))[::-1]
    historial = [{"role": f.rol, "content": f.contenido} for f in filas]
    # La conversación debe empezar con el usuario
    while historial and historial[0]["role"] != "user":
        historial.pop(0)
    return historial


def _guardar(numero: str, rol: str, contenido: str) -> None:
    with engine.begin() as conn:
        conn.execute(insert(mensajes).values(numero=numero, rol=rol, contenido=contenido))


def responder(numero: str, texto: str, llm: Anthropic | None = None) -> str:
    """Procesa la pregunta de un vendedor y devuelve el texto de respuesta."""
    llm = llm or cliente()
    conversacion = _historial(numero) + [{"role": "user", "content": texto}]
    _guardar(numero, "user", texto)

    respuesta_final = "No pude completar la consulta. Intenta de nuevo con otras palabras."
    for _ in range(MAX_VUELTAS):
        resp = llm.messages.create(
            model=config.ANTHROPIC_MODEL,
            max_tokens=1024,
            system=PROMPT_SISTEMA,
            tools=tools.DEFINICIONES,
            messages=conversacion,
        )
        conversacion.append({"role": "assistant", "content": resp.content})

        if resp.stop_reason != "tool_use":
            textos = [b.text for b in resp.content if b.type == "text"]
            respuesta_final = "\n".join(textos).strip() or respuesta_final
            break

        resultados = []
        for bloque in resp.content:
            if bloque.type == "tool_use":
                log.info("herramienta %s %s", bloque.name, bloque.input)
                resultados.append({
                    "type": "tool_result",
                    "tool_use_id": bloque.id,
                    "content": tools.ejecutar(bloque.name, bloque.input),
                })
        conversacion.append({"role": "user", "content": resultados})

    _guardar(numero, "assistant", respuesta_final)
    return respuesta_final
