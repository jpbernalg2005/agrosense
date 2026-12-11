"""
AgroSense — Lambda `agrosense-presign` (entrada vía API Gateway HTTP)

El gateway del predio llama:  POST /v1/lotes   (HTTPS, TLS 1.2+)
  Headers:  x-predio-id: PR-001
            x-device-token: <token del gateway>
Respuesta:  {"upload_url": "...", "key": "raw/predio=PR-001/fecha=.../lote-...csv",
             "expira_en_s": 300}

Seguridad:
  - El gateway nunca tiene credenciales AWS: solo un token propio, cuyo hash
    SHA-256 vive en el catálogo (ítem zona_id = "_gateway"). Rotarlo es cambiar ese ítem.
  - La ruta la decide el servidor: el gateway solo puede escribir en SU carpeta.
  - La URL prefirmada sirve para 1 PUT, del Content-Type text/csv, durante 5 minutos.
"""
import hashlib
import hmac
import json
import os
import re
import uuid
from datetime import datetime, timezone

import boto3

s3 = boto3.client("s3")
T_CATALOGO = boto3.resource("dynamodb").Table(os.environ["TABLA_CATALOGO"])
RAW_BUCKET = os.environ["RAW_BUCKET"]
EXPIRA_S = int(os.environ.get("URL_EXPIRA_S", "300"))
PREDIO_RE = re.compile(r"^PR-\d{3,6}$")


def respuesta(status, cuerpo):
    return {"statusCode": status, "headers": {"Content-Type": "application/json"},
            "body": json.dumps(cuerpo)}


def lambda_handler(event, context):
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    predio, token = headers.get("x-predio-id", ""), headers.get("x-device-token", "")
    if not PREDIO_RE.match(predio) or not token:
        return respuesta(400, {"error": "faltan x-predio-id o x-device-token"})

    item = T_CATALOGO.get_item(Key={"predio_id": predio, "zona_id": "_gateway"}).get("Item")
    hash_recibido = hashlib.sha256(token.encode()).hexdigest()
    if not item or not hmac.compare_digest(hash_recibido, item.get("token_sha256", "")):
        return respuesta(403, {"error": "gateway no autorizado"})

    ahora = datetime.now(timezone.utc)
    key = (f"raw/predio={predio}/fecha={ahora:%Y-%m-%d}/"
           f"lote-{ahora:%H%M%S}-{uuid.uuid4().hex[:6]}.csv")
    url = s3.generate_presigned_url(
        "put_object",
        Params={"Bucket": RAW_BUCKET, "Key": key, "ContentType": "text/csv"},
        ExpiresIn=EXPIRA_S,
    )
    return respuesta(200, {"upload_url": url, "key": key, "expira_en_s": EXPIRA_S})
