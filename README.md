# Bot de stock por WhatsApp

Asistente para vendedores: por WhatsApp consulta stock y precios, y cuando un producto no está disponible ofrece alternativas parecidas que sí lo están.

```
Vendedor (WhatsApp) → Meta Cloud API → este backend (FastAPI) ⇄ Claude (IA)
                                                    ↓
                                     herramientas → base de datos (PostgreSQL)
```

## Estructura

| Archivo | Qué hace |
|---|---|
| `app/main.py` | Servidor: webhook de WhatsApp, endpoint `/prueba`, filtro de números autorizados |
| `app/agent.py` | Conversa con la IA, ejecuta las herramientas que pide y guarda el historial |
| `app/tools.py` | **Las consultas a la base de datos.** Es lo que se adapta para cada cliente |
| `app/whatsapp.py` | Envía mensajes y valida la firma de Meta |
| `app/db.py` | Tablas y conexión (PostgreSQL en Railway, SQLite en pruebas) |
| `db/seed.sql` | Productos de ejemplo (zapatillas, taladros, mochilas) |
| `tests/` | Pruebas sin servicios externos: `pytest` |

## Despliegue en Railway

1. En [railway.com](https://railway.com): **New Project → Deploy from GitHub repo** y elige este repositorio.
2. En el mismo proyecto: **New → Database → PostgreSQL**.
3. En el servicio del bot, en **Variables**, agrega las variables de `.env.example`. Para la base de datos usa la referencia `DATABASE_URL=${{Postgres.DATABASE_URL}}`.
4. En **Settings → Networking → Generate Domain** obtienes la URL pública, por ejemplo `https://bot-stock-whatsapp-production.up.railway.app`.
5. Para probar sin WhatsApp, abre `https://TU-URL/docs`, usa **POST /prueba**, pon tu `ADMIN_TOKEN` en `x-admin-token` y escribe por ejemplo: *¿hay runner pro talla 42?*

Cada `git push` a `main` vuelve a desplegar el bot automáticamente.

## Conectar WhatsApp (Meta)

1. En [developers.facebook.com](https://developers.facebook.com), crea una app de tipo empresa y agrégale el producto **WhatsApp**.
2. En **WhatsApp → Configuración de la API**:
   - Copia el **token de acceso** en `WHATSAPP_TOKEN`. El temporal dura 24 h; para dejarlo fijo, crea un token de *usuario del sistema* en el Business Manager.
   - Copia el **identificador del número de teléfono** en `WHATSAPP_PHONE_NUMBER_ID`.
   - Agrega tu celular como destinatario de prueba (el número de prueba de Meta solo puede escribir a números registrados).
3. En **Configuración de la app → Básica**, copia la **clave secreta** en `WHATSAPP_APP_SECRET`.
4. En **WhatsApp → Configuración → Webhook**:
   - URL de devolución de llamada: `https://TU-URL/webhook`
   - Token de verificación: el mismo valor que pusiste en `WHATSAPP_VERIFY_TOKEN`
   - Suscríbete al campo **messages**.
5. Agrega tu número en `VENDEDORES_AUTORIZADOS` (ej. `56912345678`) y escríbele al número de prueba.

Si un número no autorizado escribe, se ignora y queda en los logs de Railway con el aviso `Número no autorizado`.

## Adaptarlo a un cliente real

- Pon `SEED_DEMO=false`.
- Haz que `productos` tenga los datos del cliente con las mismas columnas: una vista sobre su base, una réplica de solo lectura o una sincronización periódica desde su ERP.
- Ajusta las herramientas de `app/tools.py` (por ejemplo, stock por bodega o precios por lista).
- Cambia `NOMBRE_EMPRESA` y, si hace falta, el texto `PROMPT_SISTEMA` de `app/agent.py`.

## Seguridad

- La IA nunca escribe SQL: solo elige herramientas que ejecutan consultas fijas y parametrizadas.
- Con un cliente real, conecta la base usando un usuario de **solo lectura**.
- Se valida la firma `X-Hub-Signature-256` de Meta y se descartan los mensajes duplicados.
- Solo responden los números de `VENDEDORES_AUTORIZADOS`.
- Las claves van en las variables de Railway, nunca en el repositorio.

## Desarrollo local (opcional)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest
```
