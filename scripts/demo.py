#!/usr/bin/env python3
"""
AgroSense — Demo en vivo del Hito 3 (transacción completa, paso a paso).

Lee los recursos desde `terraform output` (o desde --config) y recorre el flujo real:
  1. El gateway pide una URL prefirmada a API Gateway (token válido y token falso).
  2. Sube el lote CSV a S3 raw con esa URL.
  3. S3 publica el evento en SQS.
  4. La Lambda processor procesa el lote.
  5. Lecturas y alertas quedan en DynamoDB; el historial en S3 curated.

Uso (desde la raíz del repo, con MiniStack y terraform apply hechos):
  python scripts/demo.py                       # transacción con helada en PR-001
  python scripts/demo.py --escenario normal
  python scripts/demo.py --pausa               # espera Enter entre pasos (para narrar)
  python scripts/demo.py dlq                   # archivo malformado -> reintentos -> DLQ
  python scripts/demo.py pico --lotes 50       # traffic surge: 50 lotes en paralelo
  python scripts/demo.py athena                # consulta SQL sobre el historial
  python scripts/demo.py zerotrust             # roles de usuario: IAM deniega lo indebido
  python scripts/demo.py estado                # resumen de colas y tablas
  python scripts/demo.py --entorno aws ...     # mismo flujo contra AWS real
"""
import argparse
import csv
import io
import json
import os
import random
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Key

RAIZ = Path(__file__).resolve().parent.parent
COLUMNAS = ["sensor_id", "zona_id", "timestamp", "humedad_suelo_pct",
            "humedad_relativa_pct", "temperatura_c", "ph_suelo"]
VERDE, ROJO, AMARILLO, AZUL, GRIS, FIN = "\033[32m", "\033[31m", "\033[33m", "\033[36m", "\033[90m", "\033[0m"


# ------------------------------------------------------------------ utilidades
def titulo(n, texto):
    print(f"\n{AZUL}[{n}] {texto}{FIN}")


def ok(texto):
    print(f"   {VERDE}✔{FIN} {texto}")


def mal(texto):
    print(f"   {ROJO}✘{FIN} {texto}")


def info(texto):
    print(f"   {GRIS}{texto}{FIN}")


def pausa(args):
    if args.pausa:
        input(f"   {GRIS}(Enter para continuar){FIN}")


def esperar(fn, timeout=60, cada=1.0):
    fin = time.time() + timeout
    while time.time() < fin:
        valor = fn()
        if valor:
            return valor
        time.sleep(cada)
    return fn()


def cargar_config(args):
    if args.config:
        return json.loads(Path(args.config).read_text(encoding="utf-8"))
    carpeta = RAIZ / "terraform" / "envs" / args.entorno
    try:
        salida = subprocess.run(["terraform", f"-chdir={carpeta}", "output", "-json", "agrosense"],
                                capture_output=True, text=True, check=True).stdout
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        sys.exit(f"No pude leer `terraform output` en {carpeta}: {exc}\n"
                 "¿Corriste terraform apply? También puedes pasar --config salida.json")
    return json.loads(salida)


class Nube:
    """Clientes boto3 para MiniStack (endpoint local) o AWS real (perfil por defecto)."""

    def __init__(self, args):
        self.local = args.entorno == "ministack"
        self.endpoint = args.endpoint
        base = {"region_name": args.region}
        if self.local:
            base.update(endpoint_url=args.endpoint, aws_access_key_id="test", aws_secret_access_key="test")
            if args.endpoint.startswith("https://localhost"):
                base["verify"] = False  # MiniStack con USE_SSL=1 usa un certificado autofirmado
                import urllib3  # el aviso es esperable aquí y ensucia la pantalla de la demo
                urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        self.ssl = ssl._create_unverified_context() if self.local else None
        self.kw = base

    def cliente(self, servicio):
        return boto3.client(servicio, **self.kw)

    def tabla(self, nombre):
        return boto3.resource("dynamodb", **self.kw).Table(nombre)

    def http(self, metodo, url, headers=None, data=None):
        """HTTP simple. En MiniStack, si *.execute-api.localhost no resuelve, usa la cabecera Host."""
        headers = dict(headers or {})
        partes = urllib.parse.urlsplit(url)
        if self.local and partes.hostname and partes.hostname.endswith(".localhost"):
            try:
                socket.gethostbyname(partes.hostname)
            except socket.gaierror:
                headers["Host"] = partes.netloc
                destino = urllib.parse.urlsplit(self.endpoint)
                url = urllib.parse.urlunsplit((destino.scheme, destino.netloc, partes.path, partes.query, ""))
        req = urllib.request.Request(url, data=data, method=metodo, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=15, context=self.ssl) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()


# ------------------------------------------------------------------ datos
def generar_csv(predio, escenario, zonas=10, sensores=2, lecturas=3, ahora=None):
    """Lote de un gateway: 10 zonas × 2 sensores × 3 lecturas (cada 5 min)."""
    rnd = random.Random(f"{predio}-{escenario}-{time.time_ns()}")
    ahora = ahora or datetime.now(timezone.utc).replace(microsecond=0)
    buf = io.StringIO()
    w = csv.writer(buf)
    if escenario == "malformado":
        w.writerow(["id", "valor"])
        w.writerow(["x", "no-es-un-lote"])
        return buf.getvalue()
    w.writerow(COLUMNAS)
    for z in range(zonas):
        for s in range(sensores):
            sensor = f"S-{z * sensores + s + 1:03d}"
            for k in range(lecturas):
                ts = (ahora - timedelta(minutes=5 * (lecturas - 1 - k))).strftime("%Y-%m-%dT%H:%M:%SZ")
                temp = round(rnd.uniform(12, 24), 1)
                if escenario == "helada" and z == 0:
                    temp = round(rnd.uniform(-1.5, 1.5), 1)  # zona Z-01 bajo el umbral de 2 °C
                w.writerow([sensor, f"Z-{z + 1:02d}", ts, round(rnd.uniform(28, 45), 1),
                            round(rnd.uniform(55, 80), 1), temp, round(rnd.uniform(6.0, 7.0), 2)])
    return buf.getvalue()


def pedir_url(nube, cfg, predio, token):
    estado, cuerpo = nube.http("POST", cfg["lotes_url"],
                               headers={"x-predio-id": predio, "x-device-token": token})
    try:
        return estado, json.loads(cuerpo)
    except json.JSONDecodeError:
        return estado, {"raw": cuerpo}


def subir(nube, url, csv_texto):
    return nube.http("PUT", url, headers={"Content-Type": "text/csv"}, data=csv_texto.encode())[0]


def mensajes(sqs, url):
    a = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=[
        "ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"])["Attributes"]
    return int(a["ApproximateNumberOfMessages"]), int(a["ApproximateNumberOfMessagesNotVisible"])


# ------------------------------------------------------------------ comandos
def transaccion(nube, cfg, args):
    predio, archivo_id = args.predio, None
    print(f"{AZUL}AgroSense · transacción en vivo · entorno {args.entorno} · predio {predio} · "
          f"escenario {args.escenario}{FIN}")
    sqs, s3 = nube.cliente("sqs"), nube.cliente("s3")
    t_lecturas, t_alertas = nube.tabla(cfg["tablas"]["lecturas"]), nube.tabla(cfg["tablas"]["alertas"])

    titulo(1, "El gateway pide permiso a API Gateway (POST /v1/lotes)")
    info(cfg["lotes_url"])
    estado_malo, _ = pedir_url(nube, cfg, predio, "token-robado")
    (ok if estado_malo == 403 else mal)(f"token falso → HTTP {estado_malo} (rechazado)")
    t0 = time.time()
    estado, resp = pedir_url(nube, cfg, predio, args.token)
    if estado != 200:
        mal(f"token válido → HTTP {estado}: {resp}")
        sys.exit(1)
    archivo_id = resp["key"].rsplit("/", 1)[-1].removesuffix(".csv")
    ok(f"token válido → HTTP 200 · URL prefirmada por {resp['expira_en_s']} s")
    info(f"ruta decidida por el servidor: {resp['key']}")
    pausa(args)

    titulo(2, "El gateway sube el lote CSV directo a S3 raw (PUT con la URL)")
    lote = generar_csv(predio, args.escenario)
    filas = lote.count("\n") - 1
    estado = subir(nube, resp["upload_url"], lote)
    (ok if estado == 200 else mal)(f"PUT → HTTP {estado} · {filas} lecturas · {len(lote.encode()) / 1024:.1f} KB")
    info("aquí el gateway terminó: lo que sigue es asíncrono")
    pausa(args)

    titulo(3, "S3 publica el evento ObjectCreated en la cola SQS")
    visto = esperar(lambda: sum(mensajes(sqs, cfg["ingest_queue_url"])) > 0, 5, 0.3)
    v, nv = mensajes(sqs, cfg["ingest_queue_url"])
    if visto:
        ok(f"mensaje en la cola · {v} esperando · {nv} en proceso (ocultos 60 s)")
    else:
        ok("la Lambda ya tomó el mensaje (la cola se vació en menos de 1 s)")
    pausa(args)

    titulo(4, "La Lambda processor valida el CSV y evalúa umbrales por zona")
    def lecturas_nuevas():
        items = t_lecturas.query(KeyConditionExpression=Key("predio_id").eq(predio))["Items"]
        ts_lote = max(r[2] for r in csv.reader(io.StringIO(lote)) if r and r[0] != "sensor_id")
        return [i for i in items if i["timestamp"] == ts_lote]
    nuevas = esperar(lecturas_nuevas, 60)
    dt = time.time() - t0
    (ok if nuevas else mal)(f"{len(nuevas)} sensores actualizados en DynamoDB · {dt:.1f} s desde el POST")
    pausa(args)

    titulo(5, "Resultado: estado, alertas e historial")
    if args.escenario == "helada":
        alertas = esperar(lambda: [a for a in t_alertas.query(
            KeyConditionExpression=Key("predio_id").eq(predio))["Items"]
            if a["tipo"] == "HELADA" and a["timestamp"] == max(i["timestamp"] for i in nuevas)], 20)
        for a in alertas:
            ok(f"{ROJO}ALERTA {a['tipo']}{FIN} en {a['zona_id']}: {a['valor']} °C ≤ {a['umbral']} °C")
        if not alertas:
            mal("no apareció la alerta de helada")
    else:
        info("escenario normal: sin alertas esperadas")
    clave = f"curated/lecturas/fecha={resp['key'].split('fecha=')[1].split('/')[0]}/predio={predio}/{archivo_id}.jsonl.gz"
    try:
        tam = s3.head_object(Bucket=cfg["curated_bucket"], Key=clave)["ContentLength"]
        ok(f"historial en S3 curated ({tam} bytes, gzip): {clave}")
    except Exception:  # noqa: BLE001
        mal(f"no encontré {clave}")
    print(f"\n{VERDE}Transacción completa en {time.time() - t0:.1f} s: "
          f"API Gateway → S3 → SQS → Lambda → DynamoDB + S3 curated{FIN}")


def dlq(nube, cfg, args):
    sqs = nube.cliente("sqs")
    print(f"{AZUL}AgroSense · resiliencia: lote malformado → 3 intentos → DLQ{FIN}")
    antes = mensajes(sqs, cfg["dlq_url"])[0]
    estado, resp = pedir_url(nube, cfg, args.predio, args.token)
    estado = subir(nube, resp["upload_url"], generar_csv(args.predio, "malformado"))
    ok(f"lote malformado subido (PUT {estado}): {resp['key']}")
    info("la Lambda falla, el mensaje reaparece tras la visibilidad (60 s) y se reintenta")
    t0 = time.time()
    llego = esperar(lambda: mensajes(sqs, cfg["dlq_url"])[0] > antes, args.espera, 5)
    (ok if llego else mal)(f"mensaje en la DLQ tras {time.time() - t0:.0f} s · la cola principal sigue libre")
    info("se corrige el problema y se reprocesa con: aws sqs start-message-move-task --source-arn <dlq>")


def pico(nube, cfg, args):
    s3 = nube.cliente("s3")
    print(f"{AZUL}AgroSense · traffic surge: {args.lotes} lotes en paralelo (reconexión){FIN}")
    predios = ["PR-001", "PR-002"]
    prefijo = f"curated/lecturas/fecha={datetime.now(timezone.utc):%Y-%m-%d}/"

    def procesados():
        pag = s3.get_paginator("list_objects_v2").paginate(Bucket=cfg["curated_bucket"], Prefix=prefijo)
        return sum(p.get("KeyCount", 0) for p in pag)

    def uno(i):
        predio = predios[i % len(predios)]
        _, resp = pedir_url(nube, cfg, predio, args.token)
        return subir(nube, resp["upload_url"], generar_csv(predio, "normal"))

    antes = procesados()
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=10) as ex:
        estados = list(ex.map(uno, range(args.lotes)))
    ok(f"{estados.count(200)}/{args.lotes} lotes subidos en {time.time() - t0:.1f} s")
    listo = esperar(lambda: procesados() - antes >= args.lotes, 300, 1)
    (ok if listo else mal)(f"{procesados() - antes}/{args.lotes} lotes procesados en {time.time() - t0:.1f} s "
                           f"(máximo 10 Lambdas en paralelo; el resto espera en la cola)")


def athena(nube, cfg, args):
    cli = nube.cliente("athena")
    sql = (f"SELECT zona_id, COUNT(*) AS lecturas, ROUND(MIN(temperatura_c), 1) AS temp_min, "
           f"ROUND(AVG(humedad_suelo_pct), 1) AS humedad_prom "
           f"FROM {cfg['glue_database']}.lecturas_curated "
           f"WHERE predio = '{args.predio}' AND fecha = '{datetime.now(timezone.utc):%Y-%m-%d}' "
           f"GROUP BY zona_id ORDER BY temp_min LIMIT 5")
    print(f"{AZUL}AgroSense · consulta SQL sobre el historial (Athena){FIN}")
    info(sql)
    qid = cli.start_query_execution(QueryString=sql, WorkGroup=cfg["athena_workgroups"]["agronomos"])["QueryExecutionId"]
    estado = esperar(lambda: cli.get_query_execution(QueryExecutionId=qid)["QueryExecution"]["Status"]["State"]
                     in ("SUCCEEDED", "FAILED", "CANCELLED"), 60)
    st = cli.get_query_execution(QueryExecutionId=qid)["QueryExecution"]["Status"]
    if st["State"] != "SUCCEEDED":
        mal(st.get("StateChangeReason", st["State"]))
        return
    for fila in cli.get_query_results(QueryExecutionId=qid)["ResultSet"]["Rows"]:
        print("   " + " | ".join(f"{c.get('VarCharValue', ''):>12}" for c in fila["Data"]))


def zerotrust(nube, cfg, args):
    """Prueba los roles de usuario: se espera que IAM DENIEGUE lo que no corresponde.
    En MiniStack requiere AUTH=true (y USE_SSL=1 por la política "solo TLS")."""
    print(f"{AZUL}AgroSense · Zero Trust: cada rol solo ve lo suyo{FIN}")
    sts = nube.cliente("sts")
    roles = cfg["roles_usuario"]

    def sesion(rol, predio=None):
        params = {"RoleArn": roles[rol], "RoleSessionName": f"demo-{rol}"}
        if predio:
            params["Tags"] = [{"Key": "predio_id", "Value": predio}]
        c = sts.assume_role(**params)["Credentials"]
        kw = {**nube.kw, "aws_access_key_id": c["AccessKeyId"], "aws_secret_access_key": c["SecretAccessKey"],
              "aws_session_token": c["SessionToken"]}
        return kw

    def intento(descripcion, fn, esperado):
        try:
            fn()
            resultado = "permitido"
        except Exception as exc:  # noqa: BLE001
            resultado = "denegado" if "AccessDenied" in str(exc) or "not authorized" in str(exc) else f"error: {exc}"
        (ok if resultado == esperado else mal)(f"{descripcion} → {resultado.upper()} (esperado: {esperado})")
        return resultado == esperado

    alertas = cfg["tablas"]["alertas"]
    resultados = [
        intento("Asumir rol agrónomo SIN etiqueta predio_id",
                lambda: sts.assume_role(RoleArn=roles["agronomo"], RoleSessionName="sin-etiqueta"), "denegado"),
        intento("Analista lee alertas en DynamoDB (Deny explícito)",
                lambda: boto3.resource("dynamodb", **sesion("analista")).Table(alertas).query(
                    KeyConditionExpression=Key("predio_id").eq("PR-001")), "denegado"),
        intento("Encargado de PR-001 escribe una alerta falsa",
                lambda: boto3.resource("dynamodb", **sesion("encargado", "PR-001")).Table(alertas).put_item(
                    Item={"predio_id": "PR-001", "zona_ts_tipo": "Z-01#falsa#HELADA"}), "denegado"),
        intento("Encargado de PR-001 hace Scan de toda la tabla",
                lambda: boto3.client("dynamodb", **sesion("encargado", "PR-001")).scan(TableName=alertas), "denegado"),
    ]
    hoy = f"{datetime.now(timezone.utc):%Y-%m-%d}"
    consulta = (f"SELECT COUNT(*) FROM {cfg['glue_database']}.lecturas_curated "
                f"WHERE fecha = '{hoy}' AND predio = 'PR-001'")
    athena_analista = boto3.client("athena", **sesion("analista"))
    resultados.append(intento("Analista consulta el historial en SU workgroup de Athena",
                              lambda: athena_analista.start_query_execution(
                                  QueryString=consulta, WorkGroup=cfg["athena_workgroups"]["analistas"]), "permitido"))
    resultados.append(intento("Analista usa el workgroup de los agrónomos",
                              lambda: athena_analista.start_query_execution(
                                  QueryString=consulta, WorkGroup=cfg["athena_workgroups"]["agronomos"]), "denegado"))
    crudos = nube.cliente("s3").list_objects_v2(Bucket=cfg["raw_bucket"], Prefix="raw/", MaxKeys=1).get("Contents", [])
    if crudos:
        resultados.append(intento("Analista descarga un lote crudo de S3 raw (Deny explícito)",
                                  lambda: boto3.client("s3", **sesion("analista")).get_object(
                                      Bucket=cfg["raw_bucket"], Key=crudos[0]["Key"]), "denegado"))
    if args.entorno == "aws" or args.con_leadingkeys:
        t = lambda predio: boto3.resource("dynamodb", **sesion("agronomo", "PR-001")).Table(alertas).query(  # noqa: E731
            KeyConditionExpression=Key("predio_id").eq(predio))
        resultados.append(intento("Agrónomo de PR-001 consulta SU predio", lambda: t("PR-001"), "permitido"))
        resultados.append(intento("Agrónomo de PR-001 consulta PR-002 (LeadingKeys)", lambda: t("PR-002"), "denegado"))
    else:
        info("LeadingKeys con ${aws:PrincipalTag/predio_id}: MiniStack no sustituye variables de política;")
        info("se demuestra en AWS (python scripts/demo.py zerotrust --entorno aws)")
    if not all(resultados):
        info("Si todo sale PERMITIDO en MiniStack, falta iniciarlo con AUTH=true USE_SSL=1 (IAM no se está evaluando)")


def estado(nube, cfg, args):
    sqs = nube.cliente("sqs")
    print(f"{AZUL}AgroSense · estado ({args.entorno}){FIN}")
    for k in ("lotes_url", "raw_bucket", "curated_bucket"):
        info(f"{k}: {cfg[k]}")
    v, nv = mensajes(sqs, cfg["ingest_queue_url"])
    ok(f"cola ingest: {v} esperando, {nv} en proceso · DLQ: {mensajes(sqs, cfg['dlq_url'])[0]}")
    for nombre in cfg["tablas"].values():
        n = nube.cliente("dynamodb").scan(TableName=nombre, Select="COUNT")["Count"]
        ok(f"{nombre}: {n} ítems")


def main():
    ap = argparse.ArgumentParser(description="Demo en vivo AgroSense (Hito 3)")
    ap.add_argument("comando", nargs="?", default="transaccion",
                    choices=["transaccion", "dlq", "pico", "athena", "zerotrust", "estado"])
    ap.add_argument("--entorno", choices=["ministack", "aws"], default="ministack")
    ap.add_argument("--config", help="JSON con la salida de `terraform output -json agrosense`")
    ap.add_argument("--endpoint", default=os.getenv("AWS_ENDPOINT_URL", "http://localhost:4566"))
    ap.add_argument("--region", default="us-east-1")
    ap.add_argument("--predio", default="PR-001")
    ap.add_argument("--token", default=os.getenv("AGROSENSE_TOKEN", "token-demo"))
    ap.add_argument("--escenario", choices=["normal", "helada"], default="helada")
    ap.add_argument("--lotes", type=int, default=20)
    ap.add_argument("--espera", type=int, default=300, help="segundos máximos esperando la DLQ")
    ap.add_argument("--pausa", action="store_true", help="esperar Enter entre pasos")
    ap.add_argument("--con-leadingkeys", action="store_true", help="probar LeadingKeys también en MiniStack")
    args = ap.parse_args()
    cfg = cargar_config(args)
    nube = Nube(args)
    {"transaccion": transaccion, "dlq": dlq, "pico": pico, "athena": athena,
     "zerotrust": zerotrust, "estado": estado}[args.comando](nube, cfg, args)


if __name__ == "__main__":
    main()
