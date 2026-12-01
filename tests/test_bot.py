"""Pruebas sin servicios externos: SQLite en memoria y un modelo de IA simulado."""
import hashlib
import hmac
import json
import os
from types import SimpleNamespace

os.environ["DATABASE_URL"] = "sqlite:///./test.db"
os.environ["VENDEDORES_AUTORIZADOS"] = "56911111111"
os.environ["WHATSAPP_VERIFY_TOKEN"] = "verificar123"
os.environ["WHATSAPP_APP_SECRET"] = "secreto"
os.environ["ADMIN_TOKEN"] = "admin"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import agent, db, main, tools  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def base_de_datos():
    db.metadata.drop_all(db.engine)
    db.inicializar()
    yield
    db.metadata.drop_all(db.engine)


# ---------- Herramientas ----------

def test_buscar_productos():
    r = tools.buscar_productos("runner pro 42")
    assert [p["sku"] for p in r] == ["ZAP-RP-42"]
    assert r[0]["stock"] == 0


def test_consultar_stock():
    assert tools.consultar_stock("zap-sx-42")["stock"] == 8
    assert "error" in tools.consultar_stock("NO-EXISTE")


def test_similares_respeta_talla_y_stock():
    r = tools.buscar_similares("ZAP-RP-42", atributos_clave=["talla: 42"])
    skus = [p["sku"] for p in r]
    assert skus and "ZAP-RP-42" not in skus
    assert all(p["stock"] > 0 and "talla: 42" in p["atributos"] for p in r)
    assert "ZAP-RP-41" not in skus  # otra talla
    assert skus[0] in {"ZAP-SX-42", "ZAP-CL-42"}  # los de precio más cercano primero


def test_similares_precio_max():
    r = tools.buscar_similares("TAL-PE-01", precio_max=50000)
    assert r and all(p["precio"] <= 50000 for p in r)


def test_herramienta_desconocida():
    assert "error" in json.loads(tools.ejecutar("borrar_todo", {}))


# ---------- Agente con modelo simulado ----------

def _bloque_tool(id_, nombre, entrada):
    return SimpleNamespace(type="tool_use", id=id_, name=nombre, input=entrada)


class ModeloFalso:
    """Simula: busca producto -> sin stock -> pide similares -> responde."""

    def __init__(self):
        self.llamadas = []
        self.messages = self

    def create(self, **kwargs):
        self.llamadas.append(dict(kwargs, messages=list(kwargs["messages"])))  # copia del momento
        n = len(self.llamadas)
        if n == 1:
            return SimpleNamespace(stop_reason="tool_use",
                                   content=[_bloque_tool("t1", "buscar_productos", {"texto": "runner pro 42"})])
        if n == 2:
            return SimpleNamespace(stop_reason="tool_use", content=[
                _bloque_tool("t2", "buscar_similares", {"sku": "ZAP-RP-42", "atributos_clave": ["talla: 42"]})])
        return SimpleNamespace(stop_reason="end_turn",
                               content=[SimpleNamespace(type="text", text="No hay stock, ofrece Speed X.")])


def test_agente_bucle_de_herramientas():
    modelo = ModeloFalso()
    respuesta = agent.responder("56911111111", "¿hay runner pro 42?", llm=modelo)
    assert respuesta == "No hay stock, ofrece Speed X."
    assert len(modelo.llamadas) == 3
    resultado_similares = modelo.llamadas[2]["messages"][-1]["content"][0]["content"]
    assert "ZAP-SX-42" in resultado_similares

    # La siguiente pregunta incluye el historial guardado
    modelo2 = ModeloFalso()
    agent.responder("56911111111", "¿y en 43?", llm=modelo2)
    historial = modelo2.llamadas[0]["messages"]
    assert historial[0]["content"] == "¿hay runner pro 42?"
    assert historial[-1]["content"] == "¿y en 43?"


# ---------- Webhook ----------

def _firmar(cuerpo: bytes) -> str:
    return "sha256=" + hmac.new(b"secreto", cuerpo, hashlib.sha256).hexdigest()


def _payload(numero, wamid, texto="hola"):
    return {"entry": [{"changes": [{"value": {"messages": [
        {"id": wamid, "from": numero, "type": "text", "text": {"body": texto}}]}}]}]}


@pytest.fixture
def cliente(monkeypatch):
    enviados = []

    async def enviar_falso(numero, texto):
        enviados.append((numero, texto))

    monkeypatch.setattr(main.whatsapp, "enviar_texto", enviar_falso)
    monkeypatch.setattr(main.agent, "responder", lambda numero, texto: f"eco: {texto}")
    with TestClient(main.app) as c:
        c.enviados = enviados
        yield c


def test_verificacion_webhook(cliente):
    ok = cliente.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "verificar123",
                                         "hub.challenge": "abc"})
    assert ok.status_code == 200 and ok.text == "abc"
    assert cliente.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "malo",
                                           "hub.challenge": "abc"}).status_code == 403


def test_webhook_firma_invalida(cliente):
    cuerpo = json.dumps(_payload("56911111111", "w0")).encode()
    r = cliente.post("/webhook", content=cuerpo, headers={"X-Hub-Signature-256": "sha256=malo"})
    assert r.status_code == 401


def test_webhook_responde_y_deduplica(cliente):
    cuerpo = json.dumps(_payload("56911111111", "w1", "stock taladro")).encode()
    for _ in range(2):  # Meta reintenta el mismo mensaje
        r = cliente.post("/webhook", content=cuerpo, headers={"X-Hub-Signature-256": _firmar(cuerpo)})
        assert r.status_code == 200
    assert cliente.enviados == [("56911111111", "eco: stock taladro")]


def test_webhook_ignora_no_autorizados(cliente):
    cuerpo = json.dumps(_payload("56999999999", "w2")).encode()
    cliente.post("/webhook", content=cuerpo, headers={"X-Hub-Signature-256": _firmar(cuerpo)})
    assert cliente.enviados == []


def test_prueba_requiere_token(cliente):
    assert cliente.post("/prueba", json={"mensaje": "hola"}).status_code == 401
    r = cliente.post("/prueba", json={"mensaje": "hola"}, headers={"X-Admin-Token": "admin"})
    assert r.json() == {"respuesta": "eco: hola"}


def test_privacidad(cliente):
    r = cliente.get("/privacidad")
    assert r.status_code == 200 and "Política de privacidad" in r.text
