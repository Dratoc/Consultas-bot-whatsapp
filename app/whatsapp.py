"""Comunicación con la WhatsApp Cloud API de Meta."""
import hashlib
import hmac
import logging

import httpx

from app import config

log = logging.getLogger("whatsapp")

LIMITE_TEXTO = 4096  # máximo de caracteres por mensaje de WhatsApp


def firma_valida(cuerpo: bytes, firma: str | None) -> bool:
    """Verifica que el webhook realmente venga de Meta (cabecera X-Hub-Signature-256)."""
    if not config.WHATSAPP_APP_SECRET:
        log.warning("WHATSAPP_APP_SECRET no configurado: no se valida la firma")
        return True
    if not firma or not firma.startswith("sha256="):
        return False
    esperado = hmac.new(config.WHATSAPP_APP_SECRET.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, firma.removeprefix("sha256="))


def extraer_mensajes(payload: dict) -> list[dict]:
    """Devuelve los mensajes de texto entrantes: [{id, numero, texto}]."""
    salida = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for msg in change.get("value", {}).get("messages", []) or []:
                if msg.get("type") == "text":
                    salida.append({
                        "id": msg["id"],
                        "numero": msg["from"],
                        "texto": msg["text"]["body"],
                    })
                else:
                    salida.append({"id": msg["id"], "numero": msg["from"], "texto": None})
    return salida


def suscribir_cuenta() -> None:
    """Suscribe la cuenta de WhatsApp Business a esta app (sin esto Meta no reenvía mensajes).

    Es idempotente: si ya está suscrita, Meta responde éxito igual. Nunca detiene el arranque.
    """
    if not (config.WHATSAPP_WABA_ID and config.WHATSAPP_TOKEN):
        return
    url = f"https://graph.facebook.com/{config.GRAPH_API_VERSION}/{config.WHATSAPP_WABA_ID}/subscribed_apps"
    try:
        r = httpx.post(url, headers={"Authorization": f"Bearer {config.WHATSAPP_TOKEN}"}, timeout=15)
        if r.status_code < 400:
            log.info("Cuenta de WhatsApp suscrita a la app: %s", r.text)
        else:
            log.error("No se pudo suscribir la cuenta de WhatsApp (%s): %s", r.status_code, r.text)
    except httpx.HTTPError as e:
        log.error("Error al suscribir la cuenta de WhatsApp: %s", e)


async def enviar_texto(numero: str, texto: str) -> None:
    url = f"https://graph.facebook.com/{config.GRAPH_API_VERSION}/{config.WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {"Authorization": f"Bearer {config.WHATSAPP_TOKEN}"}
    async with httpx.AsyncClient(timeout=20) as http:
        for i in range(0, len(texto), LIMITE_TEXTO):
            r = await http.post(url, headers=headers, json={
                "messaging_product": "whatsapp",
                "to": numero,
                "type": "text",
                "text": {"body": texto[i:i + LIMITE_TEXTO]},
            })
            if r.status_code >= 400:
                log.error("Error enviando a WhatsApp %s: %s", r.status_code, r.text)
