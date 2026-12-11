#!/usr/bin/env python3
"""AgroSense — modelo de costos mensuales (us-east-1, precios de lista nov-2026).
Escenarios: Carga Normal vs Pico de Demanda (temporada de heladas) para una
cartera de 25 predios medianos (20 ha, 10 zonas de riego, 20 sensores c/u)."""
import csv, json, sys

P = {  # USD
    "apigw_http_req": 1.00 / 1e6,           # HTTP API, primeros 300 M
    "lambda_req": 0.20 / 1e6,
    "lambda_gbs_arm": 0.0000133334,
    "s3_put": 0.005 / 1000, "s3_get": 0.0004 / 1000, "s3_gb_mes": 0.023,
    "sqs_req": 0.40 / 1e6,
    "ddb_wru": 0.625 / 1e6, "ddb_rru": 0.125 / 1e6, "ddb_gb_mes": 0.25,
    "athena_tb": 5.0, "athena_min_bytes": 10e6,
    "logs_ingesta_gb": 0.50, "alarma_mes": 0.10,
}
SENSORES = 20

ESC = {
    "Carga normal": dict(predios=25, lote_min=15, filas_lote=60, kb_lote=3.2, alertas_predio=20,
                         consultas_athena=200, consultas_app=125_000, raw_meses=3),
    "Pico de demanda": dict(predios=25, lote_min=5, filas_lote=100, kb_lote=5.2, alertas_predio=1_000,
                            consultas_athena=1_000, consultas_app=500_000, raw_meses=3),
}

def calcular(e):
    lotes = e["predios"] * (60 / e["lote_min"]) * 24 * 30
    c, v = {}, {"lotes_mes": lotes}
    c["API Gateway HTTP"] = lotes * P["apigw_http_req"]
    gbs = lotes * (0.125 * 0.1 + 0.25 * 0.5)          # presign 128MB/100ms + processor 256MB/500ms
    v["lambda_invocaciones"], v["lambda_gbs"] = 2 * lotes, gbs
    c["Lambda (presign + processor)"] = 2 * lotes * P["lambda_req"] + gbs * P["lambda_gbs_arm"]
    kb_mes = lotes * e["kb_lote"]
    raw_gb = kb_mes * e["raw_meses"] / 1e6            # CSV crudos retenidos en Standard
    cur_gb = kb_mes / 5 * 12 / 1e6                    # JSONL gzip (~5x), 12 meses de historial
    c["S3 (requests + almacenamiento)"] = (2 * lotes * P["s3_put"] + lotes * P["s3_get"]
                                           + (raw_gb + cur_gb) * P["s3_gb_mes"])
    polling = 650_000                                 # long polling vacío del event source mapping
    v["sqs_req"] = 3 * lotes + polling
    c["SQS (cola + DLQ)"] = v["sqs_req"] * P["sqs_req"]
    wru = lotes * SENSORES + e["predios"] * e["alertas_predio"]
    items = e["predios"] * (60 / e["lote_min"]) * 24 * 30 * SENSORES   # 30 días con TTL
    v["ddb_wru"], v["ddb_gb"] = wru, items * 250 / 1e9
    c["DynamoDB (on-demand)"] = (wru * P["ddb_wru"] + (e["consultas_app"] + lotes) * P["ddb_rru"]
                                 + v["ddb_gb"] * P["ddb_gb_mes"])
    c["Athena + Glue Catalog"] = e["consultas_athena"] * P["athena_min_bytes"] / 1e12 * P["athena_tb"]
    v["logs_gb"] = 2 * lotes * 1_000 / 1e9
    c["CloudWatch (logs + 2 alarmas)"] = v["logs_gb"] * P["logs_ingesta_gb"] + 2 * P["alarma_mes"]
    total = sum(c.values())
    # Nivel siempre gratuito: Lambda 1M req + 400k GB-s, SQS 1M req, Logs 5 GB, DynamoDB 25 GB
    gratis = 0.0
    lam_req_free = min(2 * lotes, 1e6) * P["lambda_req"]
    lam_gbs_free = min(gbs, 400_000) * P["lambda_gbs_arm"]
    gratis += lam_req_free + lam_gbs_free
    gratis += min(v["sqs_req"], 1e6) * P["sqs_req"]
    gratis += min(v["logs_gb"], 5) * P["logs_ingesta_gb"]
    gratis += min(v["ddb_gb"], 25) * P["ddb_gb_mes"]
    return c, v, total, total - gratis

if __name__ == "__main__":
    filas, res = [], {}
    for nombre, e in ESC.items():
        c, v, total, neto = calcular(e)
        res[nombre] = {"componentes": c, "volumen": v, "total": total, "con_free_tier": neto,
                       "por_predio": total / e["predios"]}
        print(f"\n== {nombre} ==  lotes/mes={v['lotes_mes']:,.0f}  WRU={v['ddb_wru']:,.0f}  "
              f"DDB GB={v['ddb_gb']:.2f}  SQS req={v['sqs_req']:,.0f}  GB-s={v['lambda_gbs']:,.0f}")
        for k, x in c.items():
            print(f"  {k:34s} ${x:8.3f}")
        print(f"  {'TOTAL lista':34s} ${total:8.2f}   por predio ${total / e['predios']:.3f}")
        print(f"  {'TOTAL con nivel siempre gratuito':34s} ${neto:8.2f}")
    with open(sys.argv[1] if len(sys.argv) > 1 else "costos.json", "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2, ensure_ascii=False)
    # anual por predio: 8 meses normales + 4 de heladas
    anual = (8 * res["Carga normal"]["por_predio"] + 4 * res["Pico de demanda"]["por_predio"])
    print(f"\nCosto anual por predio (8 normal + 4 pico, precio lista): ${anual:.2f}")
    # sensibilidad a escala
    for n in (1, 100, 500):
        for nombre, e in ESC.items():
            c, v, total, neto = calcular({**e, "predios": n,
                                          "consultas_athena": e["consultas_athena"] * n // 25,
                                          "consultas_app": e["consultas_app"] * n // 25})
            print(f"  escala {n:>3} predios · {nombre:16s} ${total:8.2f}/mes  (${total / n:.3f}/predio)")
