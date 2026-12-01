"""Servidor web: recibe el webhook de WhatsApp y responde usando el agente."""
import json
import logging
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError

from app import agent, config, db, whatsapp

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("main")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.inicializar()
    await run_in_threadpool(whatsapp.suscribir_cuenta)
    yield


app = FastAPI(title="Bot de stock por WhatsApp", lifespan=lifespan)


@app.get("/")
def salud():
    return {"estado": "ok"}


@app.get("/privacidad", response_class=HTMLResponse)
def privacidad():
    """Política de privacidad pública (Meta la exige para publicar la app)."""
    empresa = config.NOMBRE_EMPRESA
    return f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Política de privacidad - {empresa}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:720px;margin:40px auto;padding:0 20px;line-height:1.6;color:#222}}</style>
</head><body>
<h1>Política de privacidad</h1>
<p>Este servicio es un asistente de consultas de inventario por WhatsApp de uso interno para el
equipo de ventas de {empresa}.</p>
<h2>Datos que tratamos</h2>
<p>Número de teléfono de WhatsApp de los vendedores autorizados y el texto de sus consultas.
No recopilamos datos de clientes finales.</p>
<h2>Para qué los usamos</h2>
<p>Solo para responder consultas sobre stock, precios y productos, y mantener el contexto de la
conversación. Las consultas se procesan con un proveedor de inteligencia artificial para generar
la respuesta.</p>
<h2>Conservación y seguridad</h2>
<p>El historial se guarda en una base de datos privada y no se vende ni se comparte con terceros
con fines comerciales.</p>
<h2>Tus derechos</h2>
<p>Puedes solicitar el acceso o la eliminación de tus datos escribiendo al administrador del
servicio en {empresa}.</p>
</body></html>"""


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
