from __future__ import annotations

import base64
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytesseract
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from openpyxl import Workbook, load_workbook
from pydantic import BaseModel, Field
from starlette.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "pagos"
JSON_PATH = DATA_DIR / "pagos.json"
XLSX_PATH = DATA_DIR / "pagos.xlsx"
STATIC_DIR = Path(__file__).resolve().parent / "static"
INDEX_PATH = STATIC_DIR / "index.html"
SHEET_HEADERS = [
    "Fecha",
    "Hora",
    "Nombre",
    "Monto",
    "Tipo",
    "N° Operacion",
    "Estado",
    "Registrado por",
]

if os.getenv("TESSERACT_CMD"):
    pytesseract.pytesseract.tesseract_cmd = os.getenv("TESSERACT_CMD", "")

app = FastAPI(
    title="CobrApp OCR API",
    version="1.0.0",
    description="API para extraer y registrar pagos Yape/Plin usando OCR.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class OCRResponse(BaseModel):
    valido: bool
    mensaje: str
    fecha: str
    hora: str
    nombre: str | None = None
    monto: float | None = None
    tipo: str = "Desconocido"
    operacion: str | None = None
    estado: str | None = None
    registrado_por: str = "Bot automatico"
    guardado: bool = False
    texto_raw: str = Field(default="", description="Texto OCR completo")


def ensure_storage() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not JSON_PATH.exists():
        JSON_PATH.write_text("[]", encoding="utf-8")
    if not XLSX_PATH.exists():
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Pagos"
        sheet.append(SHEET_HEADERS)
        workbook.save(XLSX_PATH)


def load_payments() -> list[dict[str, Any]]:
    ensure_storage()
    return json.loads(JSON_PATH.read_text(encoding="utf-8"))


def save_payments(payments: list[dict[str, Any]]) -> None:
    JSON_PATH.write_text(
        json.dumps(payments, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def append_payment_excel(payment: dict[str, Any]) -> None:
    ensure_storage()
    workbook = load_workbook(XLSX_PATH)
    sheet = workbook.active
    sheet.append(
        [
            payment["fecha"],
            payment["hora"],
            payment["nombre"],
            payment["monto"],
            payment["tipo"],
            payment["operacion"],
            payment["estado"],
            payment["registrado_por"],
        ]
    )
    workbook.save(XLSX_PATH)


def normalize_text(text: str) -> str:
    text = text.replace("\x0c", " ")
    text = text.replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def decode_image_input(
    file: UploadFile | None,
    image_base64: str | None,
) -> bytes:
    if file is not None:
        return file.file.read()

    if image_base64:
        payload = image_base64.split(",", 1)[-1]
        try:
            return base64.b64decode(payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Base64 invalido.") from exc

    raise HTTPException(
        status_code=400,
        detail="Debe enviar una imagen como archivo multipart o como base64.",
    )


def preprocess_image(image_bytes: bytes) -> np.ndarray:
    np_buffer = np.frombuffer(image_bytes, np.uint8)
    image = cv2.imdecode(np_buffer, cv2.IMREAD_COLOR)

    if image is None:
        raise HTTPException(status_code=400, detail="No se pudo leer la imagen enviada.")

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, None, fx=1.8, fy=1.8, interpolation=cv2.INTER_CUBIC)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    _, thresh = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return thresh


def run_ocr(processed_image: np.ndarray) -> str:
    try:
        return pytesseract.image_to_string(
            processed_image,
            lang=os.getenv("OCR_LANG", "spa+eng"),
        )
    except pytesseract.pytesseract.TesseractNotFoundError as exc:
        raise HTTPException(
            status_code=500,
            detail=(
                "Tesseract no esta instalado o no fue encontrado. "
                "Configure la variable TESSERACT_CMD o instale tesseract-ocr."
            ),
        ) from exc


def parse_money(value: str) -> float | None:
    translation_map = str.maketrans(
        {
            "O": "0",
            "o": "0",
            "I": "1",
            "l": "1",
            "|": "1",
            "B": "8",
        }
    )
    value = value.translate(translation_map)
    cleaned = value.replace(",", ".")
    cleaned = re.sub(r"[^\d.]", "", cleaned)
    if cleaned.count(".") > 1:
        parts = cleaned.split(".")
        cleaned = "".join(parts[:-1]) + "." + parts[-1]
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return None


def extract_amount(text: str) -> float | None:
    prioritized_patterns = [
        r"S\s*\/\.?\s*([$]?\s*[0-9OIl|B]{2,6}(?:[.,][0-9OIl|B]{2})?)",
        r"monto[:\s]+S\s*\/\.?\s*([$]?\s*[0-9OIl|B]{2,6}(?:[.,][0-9OIl|B]{2})?)",
        r"total[:\s]+S\s*\/\.?\s*([$]?\s*[0-9OIl|B]{2,6}(?:[.,][0-9OIl|B]{2})?)",
        r"importe[:\s]+S\s*\/\.?\s*([$]?\s*[0-9OIl|B]{2,6}(?:[.,][0-9OIl|B]{2})?)",
        r"(?:s\s*\/|s\s*\/\.|soles?)\s*([$]?\s*[0-9OIl|B]{2,6}(?:[.,][0-9OIl|B]{2})?)",
        r"yapeaste[^\dOIl|B]{0,20}([0-9OIl|B]{2,6}(?:[.,][0-9OIl|B]{2})?)",
        r"recibiste[^\dOIl|B]{0,20}([0-9OIl|B]{2,6}(?:[.,][0-9OIl|B]{2})?)",
        r"enviaste[^\dOIl|B]{0,20}([0-9OIl|B]{2,6}(?:[.,][0-9OIl|B]{2})?)",
    ]
    fallback_patterns = [
        r"\b(\d{2,4}(?:[.,]\d{2})?)\b",
    ]

    for pattern in prioritized_patterns + fallback_patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            amount = parse_money(match.group(1))
            if amount is None or not (0 < amount <= 10000):
                continue

            if pattern in fallback_patterns:
                start, end = match.span(1)
                context_before = text[max(0, start - 12):start]
                context_after = text[end:end + 12]
                context = f"{context_before} {context_after}".lower()
                if not re.search(r"s\s*\/|soles?|yapeaste|recibiste|enviaste|monto|total|importe", context):
                    continue

            return amount
    return None


def extract_operation(text: str) -> str | None:
    patterns = [
        r"(?:operaci[oó]n|n[°o]\s*operaci[oó]n|codigo|c[oó]digo)[:\s#-]+((?:\d[\s-]*){6,20})",
        r"(?:nro|numero|n[°o])[:\s#-]+((?:\d[\s-]*){6,20})",
        r"(?:constancia|secuencia|trx|transacci[oó]n)[:\s#-]+((?:\d[\s-]*){6,20})",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            digits = re.sub(r"\D", "", match.group(1))
            if len(digits) >= 6:
                return digits
    return None


def extract_date(text: str) -> str:
    patterns = [r"(\d{2}/\d{2}/\d{4})", r"(\d{2}-\d{2}-\d{4})"]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1).replace("-", "/")
    return datetime.now().strftime("%d/%m/%Y")


def contains_date(text: str) -> bool:
    return bool(re.search(r"(\d{2}/\d{2}/\d{4})|(\d{2}-\d{2}-\d{4})", text))


def extract_time(text: str) -> str:
    match = re.search(r"(\d{1,2}:\d{2}(?::\d{2})?\s?(?:AM|PM|am|pm)?)", text)
    if not match:
        return datetime.now().strftime("%H:%M:%S")

    raw_value = match.group(1).strip().upper()
    formats = ["%H:%M:%S", "%H:%M", "%I:%M %p", "%I:%M:%S %p"]
    for time_format in formats:
        try:
            return datetime.strptime(raw_value, time_format).strftime("%H:%M:%S")
        except ValueError:
            continue
    return datetime.now().strftime("%H:%M:%S")


def contains_time(text: str) -> bool:
    return bool(re.search(r"(\d{1,2}:\d{2}(?::\d{2})?\s?(?:AM|PM|am|pm)?)", text))


def detect_type(text: str) -> str:
    lowered = text.lower()
    if re.search(r"\byape\b|\bya\s*pe\b|yap[e3]|vap[e3]", lowered):
        return "Yape"
    if re.search(r"\bplin\b|pl[nm]n|piin|pl1n", lowered):
        return "Plin"
    return "Desconocido"


def has_payment_indicators(text: str) -> bool:
    indicator_patterns = [
        r"yape",
        r"plin",
        r"pago",
        r"pagaste",
        r"pagado",
        r"transferencia",
        r"operaci[oó]n",
        r"constancia",
        r"codigo",
        r"fecha",
        r"hora",
    ]
    matches = 0
    lowered = text.lower()
    for pattern in indicator_patterns:
        if re.search(pattern, lowered, re.IGNORECASE):
            matches += 1
    return matches >= 2


def extract_name(text: str) -> str | None:
    patterns = [
        r"(?:nombre|titular|pagado por|de)[:\s]+([A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ]+(?:\s+[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ]+){1,3})",
        r"(?:cliente|socio|usuario)[:\s]+([A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ]+(?:\s+[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ]+){1,3})",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(1).strip()

    for line in text.splitlines():
        candidate = line.strip()
        if re.fullmatch(
            r"[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ]+(?:\s+[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ]+){1,3}",
            candidate,
        ) and not re.search(r"yape|plin|operaci[oó]n|monto|fecha", candidate, re.IGNORECASE):
            return candidate
    return None


def extract_payment_data(text: str) -> dict[str, Any]:
    normalized = normalize_text(text)
    amount = extract_amount(normalized)
    operation = extract_operation(normalized)
    payment_type = detect_type(normalized)
    payment_date = extract_date(normalized)
    payment_time = extract_time(normalized)
    name = extract_name(normalized) or "No identificado"
    looks_like_payment = has_payment_indicators(normalized)
    has_datetime = contains_date(normalized) or contains_time(normalized)
    is_valid = amount is not None and (
        operation is not None
        or payment_type != "Desconocido"
        or looks_like_payment
        or has_datetime
    )

    if is_valid:
        message = "Pago reconocido correctamente."
    else:
        message = "No se pudo validar la captura como un pago Yape/Plin."

    return {
        "valido": is_valid,
        "mensaje": message,
        "fecha": payment_date,
        "hora": payment_time,
        "nombre": name,
        "monto": amount,
        "tipo": payment_type,
        "operacion": operation,
        "estado": None,
        "registrado_por": "Bot automatico",
        "guardado": False,
        "texto_raw": normalized,
    }


def find_duplicate(
    payments: list[dict[str, Any]],
    operation: str | None,
    amount: float | None,
    name: str | None,
    payment_date: str,
) -> bool:
    for payment in payments:
        if operation and payment["operacion"] == operation:
            return True
        if (
            amount is not None
            and payment["monto"] == amount
            and payment["nombre"] == name
            and payment["fecha"] == payment_date
        ):
            return True
    return False


def register_payment(data: dict[str, Any]) -> dict[str, Any]:
    payments = load_payments()
    duplicate = find_duplicate(
        payments,
        data.get("operacion"),
        data.get("monto"),
        data.get("nombre"),
        data.get("fecha", datetime.now().strftime("%d/%m/%Y")),
    )

    record = {
        "fecha": data["fecha"],
        "hora": data["hora"],
        "nombre": data["nombre"],
        "monto": data["monto"],
        "tipo": data["tipo"],
        "operacion": data["operacion"] or "Sin codigo",
        "estado": "Duplicado" if duplicate else "Registrado",
        "registrado_por": "Bot automatico",
    }

    payments.append(record)
    save_payments(payments)
    append_payment_excel(record)
    return record


@app.on_event("startup")
def startup_event() -> None:
    ensure_storage()


@app.get("/health")
def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def frontend() -> FileResponse:
    return FileResponse(INDEX_PATH)


@app.post("/procesar-imagen", response_model=OCRResponse)
async def procesar_imagen(
    file: UploadFile | None = File(default=None),
    image_base64: str | None = Form(default=None),
    registrar: bool = Query(default=True, description="Guardar el pago si es valido"),
) -> OCRResponse:
    image_bytes = decode_image_input(file, image_base64)
    processed = preprocess_image(image_bytes)
    extracted_text = run_ocr(processed)
    data = extract_payment_data(extracted_text)

    if registrar and data["valido"]:
        record = register_payment(data)
        data["estado"] = record["estado"]
        data["guardado"] = True

    return OCRResponse(**data)


@app.get("/pagos")
def listar_pagos(fecha: str | None = Query(default=None)) -> dict[str, Any]:
    target_date = fecha or datetime.now().strftime("%d/%m/%Y")
    payments = load_payments()
    filtered = [payment for payment in payments if payment["fecha"] == target_date]
    return {
        "fecha": target_date,
        "cantidad": len(filtered),
        "pagos": filtered,
    }


@app.get("/reporte")
def reporte_diario(fecha: str | None = Query(default=None)) -> dict[str, Any]:
    target_date = fecha or datetime.now().strftime("%d/%m/%Y")
    payments = load_payments()
    filtered = [payment for payment in payments if payment["fecha"] == target_date]
    registered = [payment for payment in filtered if payment["estado"] == "Registrado"]
    duplicates = [payment for payment in filtered if payment["estado"] == "Duplicado"]
    total = round(sum(payment["monto"] for payment in registered), 2)

    return {
        "fecha": target_date,
        "total_recaudado": total,
        "cantidad_registrados": len(registered),
        "cantidad_duplicados": len(duplicates),
        "pagos": filtered,
    }
