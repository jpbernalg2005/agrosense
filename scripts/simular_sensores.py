#!/usr/bin/env python3
"""
AgroSense — Simulador de gateways IoT (TICS400, Hito 3)

Cada "predio" simula un gateway que junta lecturas de sus sensores y sube
un lote CSV a S3 (raw/predio=<id>/fecha=<YYYY-MM-DD>/lote-<hhmmss>-<id>.csv).
Eso dispara S3 -> SQS -> Lambda -> DynamoDB / S3 curated.

Ejemplos:
  python simular_sensores.py                              # 1 lote normal en MiniStack
  python simular_sensores.py --escenario helada           # provoca alertas HELADA
  python simular_sensores.py --escenario malformado       # fuerza reintentos y DLQ
  python simular_sensores.py --lotes 10 --intervalo 5     # flujo continuo
  python simular_sensores.py --pico 20                    # traffic surge (20x en paralelo)
  python simular_sensores.py --aws                        # AWS real (credenciales del perfil)
  python simular_sensores.py --dry-run                    # solo genera archivos locales
"""
import argparse
import csv
import io
import json
import math
import os
import random
import sys
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

COLUMNAS = [
    "sensor_id", "zona_id", "timestamp",
    "humedad_suelo_pct", "humedad_relativa_pct", "temperatura_c", "ph_suelo",
]
ANOMALIAS = ["helada", "calor", "sequia", "ph"]
ESCENARIOS = ["normal", *ANOMALIAS, "mixto", "malformado"]


# ---------------------------------------------------------------- argumentos
def parse_args():
    p = argparse.ArgumentParser(description="Simulador de gateways IoT de AgroSense")
    p.add_argument("--escenario", choices=ESCENARIOS, default="normal")
    p.add_argument("--predios", type=int, default=2, help="gateways simulados")
    p.add_argument("--zonas", type=int, default=10, help="zonas de riego por predio")
    p.add_argument("--sensores", type=int, default=2, help="sensores por zona")
    p.add_argument("--token", default=os.getenv("AGROSENSE_TOKEN", ""), help="token del gateway (modo --api-url)")
    p.add_argument("--lecturas", type=int, default=3, help="lecturas por sensor en cada lote")
    p.add_argument("--paso-min", type=int, default=5, help="minutos entre lecturas")
    p.add_argument("--lotes", type=int, default=1, help="rondas de envío")
    p.add_argument("--intervalo", type=float, default=10, help="segundos entre rondas")
    p.add_argument("--pico", type=int, default=1, help="multiplicador de lotes en paralelo")
    p.add_argument("--bucket", default=os.getenv("AGROSENSE_BUCKET", "agrosense-raw-000000000000"))
    p.add_argument("--endpoint", default=os.getenv("AWS_ENDPOINT_URL", "http://localhost:4566"))
    p.add_argument("--region", default=os.getenv("AWS_DEFAULT_REGION", "us-east-1"))
    p.add_argument("--aws", action="store_true", help="usar AWS real en vez de MiniStack")
    p.add_argument("--api-url", help="endpoint API Gateway que entrega URL prefirmada (opcional)")
    p.add_argument("--dry-run", action="store_true", help="guardar en ./salida_local sin subir")
    p.add_argument("--seed", type=int, help="semilla para resultados reproducibles")
    return p.parse_args()


# ------------------------------------------------------------------ clientes
def cliente_s3(args):
    import boto3
    from botocore.config import Config

    if args.aws:
        return boto3.client("s3", region_name=args.region)
    return boto3.client(
        "s3",
        endpoint_url=args.endpoint,
        region_name=args.region,
        aws_access_key_id="test",
        aws_secret_access_key="test",
        config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 3}),
    )


# ------------------------------------------------------------- generación
def lectura(sensor_id, zona_id, ts, anomalia):
    """Valores con ciclo diario + ruido; la anomalía fuerza valores fuera de umbral."""
    h = ts.hour + ts.minute / 60
    ciclo = math.sin(2 * math.pi * (h - 9) / 24)  # máx ~15:00, mín ~03:00
    temp = 12 + 8 * ciclo + random.gauss(0, 0.8)
    hr = 70 - 20 * ciclo + random.gauss(0, 3)
    hs = 28 + random.gauss(0, 2.5)
    ph = 6.5 + random.gauss(0, 0.15)

    if anomalia == "helada":
        temp, hr = random.uniform(-3.0, 1.5), random.uniform(88, 98)
    elif anomalia == "calor":
        temp, hr = random.uniform(35.5, 39.5), random.uniform(15, 30)
    elif anomalia == "sequia":
        hs = random.uniform(10, 18)
    elif anomalia == "ph":
        ph = random.uniform(7.8, 8.6)

    return {
        "sensor_id": sensor_id,
        "zona_id": zona_id,
        "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "humedad_suelo_pct": round(min(max(hs, 0), 100), 1),
        "humedad_relativa_pct": round(min(max(hr, 0), 100), 1),
        "temperatura_c": round(temp, 1),
        "ph_suelo": round(ph, 2),
    }


def construir_csv(args, idx_predio, anomalia, ts):
    """Lote de un predio. La anomalía afecta solo a su primera zona."""
    if anomalia == "malformado":
        return "sensor,valor\nS-XXX,no-es-numero\n", 1

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNAS, lineterminator="\n")
    w.writeheader()
    filas = 0
    for j in range(args.zonas):
        zona_id = f"Z-{j + 1:02d}"
        anom_zona = anomalia if j == 0 else None
        for k in range(args.sensores):
            n_sensor = j * args.sensores + k + 1
            sensor_id = f"S-{n_sensor:03d}"
            for r in range(args.lecturas - 1, -1, -1):
                t = ts - timedelta(minutes=r * args.paso_min)
                w.writerow(lectura(sensor_id, zona_id, t, anom_zona))
                filas += 1
    return buf.getvalue(), filas


def elegir_anomalia(escenario, idx_predio):
    if escenario == "normal":
        return None
    if escenario in ANOMALIAS:
        return escenario
    if escenario == "mixto":
        return random.choice(ANOMALIAS + [None])
    if escenario == "malformado":
        return "malformado" if idx_predio == 0 else None
    return None


# ------------------------------------------------------------------- envío
def subir_via_api(args, cuerpo, predio_id):
    """Flujo del gateway real: pide URL prefirmada a API Gateway y sube con PUT.
    Contrato: POST /v1/lotes con headers x-predio-id y x-device-token
              -> {"upload_url", "key", "expira_en_s"}. La ruta la decide el servidor."""
    req = urllib.request.Request(
        args.api_url, data=b"{}", method="POST",
        headers={"Content-Type": "application/json", "x-predio-id": predio_id,
                 "x-device-token": args.token},
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        resp = json.loads(r.read())
    put = urllib.request.Request(resp["upload_url"], data=cuerpo.encode(), method="PUT",
                                 headers={"Content-Type": "text/csv"})
    urllib.request.urlopen(put, timeout=10).close()
    return resp["key"]


def enviar_lote(s3, args, idx_predio, anomalia, ts):
    predio_id = f"PR-{idx_predio + 1:03d}"
    cuerpo, filas = construir_csv(args, idx_predio, anomalia, ts)
    key = (f"raw/predio={predio_id}/fecha={ts:%Y-%m-%d}/"
           f"lote-{ts:%H%M%S}-{uuid.uuid4().hex[:6]}.csv")

    if args.dry_run:
        ruta = os.path.join("salida_local", args.bucket, key)
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        with open(ruta, "w", encoding="utf-8") as f:
            f.write(cuerpo)
    elif args.api_url:
        key = subir_via_api(args, cuerpo, predio_id)
    else:
        s3.put_object(Bucket=args.bucket, Key=key, Body=cuerpo.encode(),
                      ContentType="text/csv")
    return key, filas, anomalia or "normal"


# -------------------------------------------------------------------- main
def main():
    args = parse_args()
    if args.seed is not None:
        random.seed(args.seed)

    s3 = None
    if not args.dry_run and not args.api_url:
        s3 = cliente_s3(args)
        try:
            s3.head_bucket(Bucket=args.bucket)
        except Exception as e:
            sys.exit(f"[ERROR] No se puede acceder al bucket '{args.bucket}': {e}\n"
                     "¿Está MiniStack corriendo y se ejecutó 'terraform apply'?")

    destino = ("local (dry-run)" if args.dry_run else
               "API Gateway" if args.api_url else
               "AWS" if args.aws else f"MiniStack {args.endpoint}")
    print(f"AgroSense simulador · escenario={args.escenario} · destino={destino}")

    total, inicio = 0, time.time()
    for ronda in range(args.lotes):
        ts = datetime.now(timezone.utc).replace(microsecond=0)
        tareas = [(i, elegir_anomalia(args.escenario, i))
                  for _ in range(args.pico) for i in range(args.predios)]
        with ThreadPoolExecutor(max_workers=min(32, len(tareas))) as ex:
            futuros = [ex.submit(enviar_lote, s3, args, i, anom, ts) for i, anom in tareas]
            for fut in as_completed(futuros):
                try:
                    key, filas, anom = fut.result()
                    total += 1
                    print(f"  ✔ [{anom:>10}] {filas:>3} filas → s3://{args.bucket}/{key}")
                except Exception as e:
                    print(f"  ✘ error al subir lote: {e}")
        if ronda < args.lotes - 1:
            time.sleep(args.intervalo)

    print(f"Listo: {total} lotes en {time.time() - inicio:.1f} s")


if __name__ == "__main__":
    main()
