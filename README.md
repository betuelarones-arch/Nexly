# CobrApp - Automatizacion de pagos con FastAPI, OCR y n8n

Proyecto base para automatizar el registro de pagos Yape/Plin enviados por Telegram. La solucion usa `n8n` como orquestador y una API en `FastAPI` para procesar capturas con OCR, detectar datos del pago y generar reportes diarios.

## Stack

- `FastAPI` para la API REST.
- `pytesseract` + `OpenCV` para OCR y preprocesamiento.
- `n8n` para recibir mensajes, llamar a la API y notificar.
- `openpyxl` para guardar pagos en `pagos/pagos.xlsx`.
- `Docker Compose` para levantar la solucion completa.

## Estructura

```text
.
|-- .env.example
|-- docker-compose.yml
|-- n8n/
|   `-- cobrapp-telegram-workflow.json
|-- pagos/
|   `-- .gitkeep
`-- python-api/
    |-- Dockerfile
    |-- requirements.txt
    `-- app/
        `-- main.py
```

## Flujo funcional

1. Un socio envia una captura de Yape/Plin a Telegram.
2. `n8n` detecta el mensaje y descarga la imagen.
3. `n8n` envia la imagen a `POST /procesar-imagen`.
4. `FastAPI` aplica OCR, extrae monto, nombre, fecha, hora y operacion.
5. Si el pago es valido, la API lo registra en `JSON` y `XLSX`.
6. `n8n` confirma el registro en el grupo y puede agregar la fila a Google Sheets.
7. A las `23:59`, `n8n` consulta `GET /reporte` y envia el resumen diario.

## Configuracion rapida

### 1. Variables de entorno

Duplica `.env.example` como `.env` y completa los valores:

```env
N8N_BASIC_AUTH_USER=admin
N8N_BASIC_AUTH_PASSWORD=admin123
TELEGRAM_BOT_TOKEN=TU_TOKEN
TELEGRAM_CHAT_ID=TU_CHAT_ID
OCR_LANG=spa+eng
TESSERACT_CMD=
```

### 2. Levantar con Docker

```bash
docker compose up --build
```

Servicios disponibles:

- `Frontend`: [http://localhost:8000/](http://localhost:8000/)
- `n8n`: [http://localhost:5678](http://localhost:5678)
- `FastAPI`: [http://localhost:8000/docs](http://localhost:8000/docs)

### 3. Probar la API manualmente

```bash
curl -X POST "http://localhost:8000/procesar-imagen?registrar=true" \
  -H "accept: application/json" \
  -H "Content-Type: multipart/form-data" \
  -F "file=@captura-yape.jpg"
```

## Endpoints

La API ahora tambien sirve un frontend web en la ruta raiz:

- `GET /` panel visual para subir capturas, ver pagos y consultar reportes.

### `POST /procesar-imagen`

Recibe una captura por `multipart/form-data` en `file` o como `image_base64`.

Respuesta esperada:

```json
{
  "valido": true,
  "mensaje": "Pago reconocido correctamente.",
  "fecha": "15/04/2026",
  "hora": "20:31:00",
  "nombre": "Juan Perez",
  "monto": 50.0,
  "tipo": "Yape",
  "operacion": "12345678",
  "estado": "Registrado",
  "registrado_por": "Bot automatico",
  "guardado": true,
  "texto_raw": "..."
}
```

### `GET /pagos`

Lista pagos registrados del dia actual o de una fecha especifica:

```bash
curl "http://localhost:8000/pagos?fecha=15/04/2026"
```

### `GET /reporte`

Devuelve total recaudado, cantidad registrada y duplicados:

```bash
curl "http://localhost:8000/reporte"
```

## Configurar Telegram

1. Crea el bot en `@BotFather`.
2. Copia el `TOKEN`.
3. Agrega el bot al grupo del negocio.
4. En Telegram, envia un mensaje al grupo para que el bot pueda reconocer el chat.
5. Configura la credencial `Telegram Bot` dentro de `n8n`.
6. Importa el flujo `n8n/cobrapp-telegram-workflow.json`.
7. Reemplaza los placeholders:
   - `REEMPLAZAR_CREDENCIAL`
   - `REEMPLAZAR_GOOGLE_SHEET_ID`
   - `REEMPLAZAR_CHAT_ID_GRUPO`

## Configurar n8n

El flujo exportado ya incluye estos nodos:

- `Telegram Trigger`
- `IF` para validar que llegue una imagen
- `Telegram` para descargar el archivo
- `HTTP Request` hacia la API OCR
- `IF` para validar si el OCR reconocio un pago
- `Google Sheets` para registro opcional
- `Telegram` para confirmacion
- `Schedule Trigger` para reporte diario

Si no usaras Google Sheets, puedes eliminar ese nodo y dejar el almacenamiento local en `pagos/pagos.xlsx`.

## Registro local de pagos

La API crea automaticamente estos archivos:

- `pagos/pagos.json`
- `pagos/pagos.xlsx`

Columnas registradas:

- `Fecha`
- `Hora`
- `Nombre`
- `Monto`
- `Tipo`
- `N° Operacion`
- `Estado`
- `Registrado por`

## Consideraciones OCR

- La extraccion mejora si la imagen esta bien iluminada y sin recortes.
- El proyecto usa `tesseract-ocr` con idioma `spa+eng`.
- Si una captura no se reconoce bien, puedes mejorar el parseo o cambiar a `easyocr`.
- La deteccion de duplicados revisa `operacion` y, como respaldo, `monto + nombre + fecha`.

## Siguientes mejoras

- Integrar WhatsApp con `Twilio` o `WPPConnect`.
- Agregar validacion con Vision API para diferenciar capturas reales y falsas.
- Guardar evidencias de imagen en almacenamiento externo.
- Añadir autenticacion y dashboard administrativo.

## Entregables sugeridos

- Repositorio con este codigo y capturas de ejecucion.
- Flujo exportado de `n8n`.
- Hoja con pagos de prueba.
- Informe tecnico con arquitectura, decisiones y dificultades.
- Video corto mostrando el flujo completo.
# Nexly
