"""Servidor web: recibe el webhook de WhatsApp y responde usando el agente."""
import json
import logging
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError

from app import agent, config, db, whatsapp

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("main")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.inicializar()
    yield


app = FastAPI(title="Bot de stock por WhatsApp", lifespan=lifespan)


@app.get("/")
def salud():
    return {"estado": "ok"}


# ---------- Webhook de WhatsApp ----------

@app.get("/webhook")
def verificar_webhook(
    modo: str = Query(None, alias="hub.mode"),
    token: str = Query(None, alias="hub.verify_token"),
    challenge: str = Query(None, alias="hub.challenge"),
):
    """Meta llama aquí una sola vez para confirmar que el webhook es tuyo."""
    if modo == "subscribe" and token and token == config.WHATSAPP_VERIFY_TOKEN:
        return PlainTextResponse(challenge)
    raise HTTPException(status_code=403, detail="Token de verificación inválido")


def _ya_procesado(wamid: str) -> bool:
    try:
        with db.engine.begin() as conn:
            conn.execute(insert(db.mensajes_procesados).values(wamid=wamid))
        return False
    except IntegrityError:
        return True


async def _procesar(numero: str, texto: str | None) -> None:
    try:
        if texto is None:
            respuesta = "Por ahora solo entiendo mensajes de texto."
        else:
            respuesta = await run_in_threadpool(agent.responder, numero, texto)
        await whatsapp.enviar_texto(numero, respuesta)
    except Exception:
        log.exception("Error procesando mensaje de %s", numero)
        await whatsapp.enviar_texto(numero, "Tuve un problema al consultar. Intenta de nuevo en un momento.")


@app.post("/webhook")
async def recibir_webhook(request: Request, tareas: BackgroundTasks,
                          x_hub_signature_256: str | None = Header(None)):
    cuerpo = await request.body()
    if not whatsapp.firma_valida(cuerpo, x_hub_signature_256):
        raise HTTPException(status_code=401, detail="Firma inválida")

    for msg in whatsapp.extraer_mensajes(json.loads(cuerpo or b"{}")):
        if msg["numero"] not in config.VENDEDORES_AUTORIZADOS:
            log.warning("Número no autorizado ignorado: %s (agrégalo en VENDEDORES_AUTORIZADOS)", msg["numero"])
            continue
        if _ya_procesado(msg["id"]):
            continue
        tareas.add_task(_procesar, msg["numero"], msg["texto"])

    # Responder 200 rápido; si Meta no recibe 200 a tiempo, reintenta el envío
    return {"ok": True}


# ---------- Prueba sin WhatsApp ----------

class Prueba(BaseModel):
    mensaje: str
    numero: str = "prueba"


@app.post("/prueba")
def probar(datos: Prueba, x_admin_token: str | None = Header(None)):
    """Permite probar el bot desde el navegador o curl sin pasar por WhatsApp."""
    if not config.ADMIN_TOKEN or x_admin_token != config.ADMIN_TOKEN:
        raise HTTPException(status_code=401, detail="Falta o es incorrecto X-Admin-Token")
    return {"respuesta": agent.responder(datos.numero, datos.mensaje)}
