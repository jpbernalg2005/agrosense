"""
AgroSense — Lambda `agrosense-processor` (capa 3: cómputo)

Disparada por SQS (event source mapping, batch de hasta 10 mensajes).
Cada mensaje es un evento S3 ObjectCreated de un lote CSV en `raw/`.

Por cada archivo:
  1. Descarga el CSV desde S3 raw.
  2. Valida encabezado y filas (tipos y rangos físicos).
  3. Verifica que cada sensor pertenezca a la zona declarada (catálogo).
  4. Evalúa reglas de alerta POR ZONA de riego, con umbrales por cultivo.
  5. Escribe en DynamoDB: última lectura de cada sensor (con TTL) y alertas.
  6. Escribe TODAS las lecturas válidas en S3 curated (JSONL gzip particionado).

Resiliencia:
  - Respuesta parcial de lote (ReportBatchItemFailures): solo se reintentan
    los mensajes que fallaron; tras 3 recepciones SQS los mueve a la DLQ.
  - Idempotente: las claves de DynamoDB y S3 se derivan del archivo de
    origen, así que reprocesar el mismo lote sobrescribe con el mismo dato.

Variables de entorno:
  CURATED_BUCKET, TABLA_LECTURAS, TABLA_ALERTAS, TABLA_CATALOGO, TTL_DIAS
"""
import csv
import gzip
import io
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import unquote_plus

import boto3
from boto3.dynamodb.conditions import Key

log = logging.getLogger()
log.setLevel(logging.INFO)

s3 = boto3.client("s3")
ddb = boto3.resource("dynamodb")

CURATED_BUCKET = os.environ["CURATED_BUCKET"]
T_LECTURAS = ddb.Table(os.environ["TABLA_LECTURAS"])
T_ALERTAS = ddb.Table(os.environ["TABLA_ALERTAS"])
T_CATALOGO = ddb.Table(os.environ["TABLA_CATALOGO"])
TTL_DIAS = int(os.environ.get("TTL_DIAS", "30"))

COLUMNAS = ["sensor_id", "zona_id", "timestamp", "humedad_suelo_pct",
            "humedad_relativa_pct", "temperatura_c", "ph_suelo"]
RANGOS = {  # límites físicos: fuera de esto la lectura es inválida
    "humedad_suelo_pct": (0, 100), "humedad_relativa_pct": (0, 100),
    "temperatura_c": (-20, 60), "ph_suelo": (0, 14),
}
UMBRALES_DEFECTO = {"helada_c": 2.0, "calor_c": 35.0, "humedad_min_pct": 20.0,
                    "ph_min": 5.5, "ph_max": 7.5}
KEY_RE = re.compile(r"^raw/predio=(?P<predio>[A-Z0-9-]+)/fecha=(?P<fecha>\d{4}-\d{2}-\d{2})/"
                    r"(?P<archivo>[\w.-]+)\.csv$")

_cache_catalogo = {}  # se reutiliza entre invocaciones "tibias"


class LoteInvalido(Exception):
    """Error no recuperable del archivo: se deja fallar para que vaya a la DLQ."""


# ------------------------------------------------------------------ handler
def lambda_handler(event, context):
    fallidos = []
    for record in event.get("Records", []):
        msg_id = record["messageId"]
        try:
            body = json.loads(record["body"])
            if body.get("Event") == "s3:TestEvent":  # aviso de prueba de S3
                continue
            for s3rec in body.get("Records", []):
                bucket = s3rec["s3"]["bucket"]["name"]
                key = unquote_plus(s3rec["s3"]["object"]["key"])
                resumen = procesar_lote(bucket, key)
                log.info(json.dumps({"evento": "lote_ok", "key": key, **resumen}))
        except Exception as exc:  # noqa: BLE001 — cualquier fallo reintenta solo este mensaje
            log.error(json.dumps({"evento": "lote_error", "messageId": msg_id,
                                  "error": f"{type(exc).__name__}: {exc}"}))
            fallidos.append({"itemIdentifier": msg_id})
    return {"batchItemFailures": fallidos}


# ------------------------------------------------------------- procesamiento
def procesar_lote(bucket, key):
    m = KEY_RE.match(key)
    if not m:
        raise LoteInvalido(f"ruta no reconocida: {key}")
    predio, fecha, archivo = m["predio"], m["fecha"], m["archivo"]

    cuerpo = s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8")
    lector = csv.DictReader(io.StringIO(cuerpo))
    if lector.fieldnames != COLUMNAS:
        raise LoteInvalido(f"encabezado inválido: {lector.fieldnames}")

    zonas = catalogo(predio)
    validas, descartadas = [], 0
    for fila in lector:
        lectura = validar_fila(fila, zonas)
        if lectura is None:
            descartadas += 1
            continue
        lectura["predio_id"] = predio
        validas.append(lectura)
    if not validas:
        raise LoteInvalido("el lote no tiene lecturas válidas")

    alertas = evaluar_zonas(predio, validas, zonas)
    escribir_estado(predio, validas, alertas)
    escribir_curated(predio, fecha, archivo, validas)
    return {"lecturas": len(validas), "descartadas": descartadas, "alertas": len(alertas)}


def catalogo(predio):
    """Zonas del predio: {zona_id: {"cultivo", "sensores", "umbrales"}}."""
    if predio not in _cache_catalogo:
        items = T_CATALOGO.query(
            KeyConditionExpression=Key("predio_id").eq(predio)
        )["Items"]
        if not items:
            raise LoteInvalido(f"predio {predio} no está registrado en el catálogo")
        _cache_catalogo[predio] = {
            it["zona_id"]: {
                "cultivo": it.get("cultivo", "general"),
                "sensores": set(it.get("sensores", [])),
                "umbrales": {**UMBRALES_DEFECTO,
                             **{k: float(v) for k, v in it.get("umbrales", {}).items()}},
            } for it in items if not it["zona_id"].startswith("_")  # "_gateway" no es zona
        }
    return _cache_catalogo[predio]


def validar_fila(fila, zonas):
    try:
        zona = zonas.get(fila["zona_id"])
        if zona is None or fila["sensor_id"] not in zona["sensores"]:
            return None  # sensor desconocido o asignado a otra zona
        datetime.strptime(fila["timestamp"], "%Y-%m-%dT%H:%M:%SZ")
        lectura = {"sensor_id": fila["sensor_id"], "zona_id": fila["zona_id"],
                   "timestamp": fila["timestamp"]}
        for campo, (lo, hi) in RANGOS.items():
            valor = float(fila[campo])
            if not lo <= valor <= hi:
                return None
            lectura[campo] = valor
        return lectura
    except (KeyError, ValueError, TypeError):
        return None


def evaluar_zonas(predio, lecturas, zonas):
    """Reglas por ZONA de riego (la unidad donde se decide regar o proteger).
    Helada/calor usan el peor sensor; humedad y pH usan el promedio de la zona
    para que un sensor descalibrado no dispare una alerta por sí solo."""
    por_zona = {}
    for lec in lecturas:
        por_zona.setdefault(lec["zona_id"], []).append(lec)

    alertas = []
    for zona_id, lista in por_zona.items():
        u = zonas[zona_id]["umbrales"]
        ts = max(l["timestamp"] for l in lista)
        t_min = min(l["temperatura_c"] for l in lista)
        t_max = max(l["temperatura_c"] for l in lista)
        hum = sum(l["humedad_suelo_pct"] for l in lista) / len(lista)
        ph = sum(l["ph_suelo"] for l in lista) / len(lista)
        reglas = [
            ("HELADA", t_min <= u["helada_c"], t_min, u["helada_c"]),
            ("GOLPE_CALOR", t_max >= u["calor_c"], t_max, u["calor_c"]),
            ("ESTRES_HIDRICO", hum < u["humedad_min_pct"], hum, u["humedad_min_pct"]),
            ("PH_FUERA_RANGO", not u["ph_min"] <= ph <= u["ph_max"], ph,
             u["ph_max"] if ph > u["ph_max"] else u["ph_min"]),
        ]
        for tipo, activa, valor, umbral in reglas:
            if activa:
                alertas.append({
                    "predio_id": predio,
                    "zona_ts_tipo": f"{zona_id}#{ts}#{tipo}",
                    "zona_id": zona_id, "tipo": tipo, "timestamp": ts,
                    "valor": round(valor, 2), "umbral": umbral,
                    "cultivo": zonas[zona_id]["cultivo"], "estado": "ABIERTA",
                })
    return alertas


# ------------------------------------------------------------------ escritura
def a_decimal(d):
    return {k: Decimal(str(v)) if isinstance(v, float) else v for k, v in d.items()}


def escribir_estado(predio, lecturas, alertas):
    """DynamoDB guarda solo la ÚLTIMA lectura de cada sensor del lote (estado
    reciente, con TTL). El historial completo queda en S3 curated."""
    ultima = {}
    for lec in lecturas:
        if lec["sensor_id"] not in ultima or lec["timestamp"] > ultima[lec["sensor_id"]]["timestamp"]:
            ultima[lec["sensor_id"]] = lec
    expira = int(time.time()) + TTL_DIAS * 86400
    with T_LECTURAS.batch_writer() as bw:
        for lec in ultima.values():
            bw.put_item(Item=a_decimal({
                **lec, "zona_ts_sensor": f"{lec['zona_id']}#{lec['timestamp']}#{lec['sensor_id']}",
                "ttl": expira,
            }))
    with T_ALERTAS.batch_writer() as bw:
        for al in alertas:
            bw.put_item(Item=a_decimal(al))


def escribir_curated(predio, fecha, archivo, lecturas):
    # predio y fecha van en la ruta (particiones de Athena), no dentro de cada fila
    filas = ({k: v for k, v in l.items() if k != "predio_id"} for l in lecturas)
    lineas = "\n".join(json.dumps(f) for f in filas) + "\n"
    s3.put_object(
        Bucket=CURATED_BUCKET,
        Key=f"curated/lecturas/fecha={fecha}/predio={predio}/{archivo}.jsonl.gz",
        Body=gzip.compress(lineas.encode("utf-8")),
        ContentType="application/x-ndjson", ContentEncoding="gzip",
    )
