# AgroSense · Hito 3 — Implementación con IaC (Terraform) y demostración en vivo

| | |
|---|---|
| **Asignatura** | TICS400 – Arquitectura Cloud |
| **Integrantes** | José Pablo Bernal · Vicente Zapata |
| **Formato** | Demo técnica en vivo (20 min) + repositorio Git |
| **Proveedor** | AWS (simulación local en MiniStack; sin migración) |

---

## 1. Resumen

Toda la arquitectura del Hito 2 queda declarada en **Terraform modular**: 9 módulos, 2 entornos y ~80 recursos. El código es el mismo para **MiniStack** y para **AWS**; solo cambian el provider y unas pocas variables.

La transacción completa (API Gateway → S3 → SQS → Lambda → DynamoDB + S3 curated) se probó en MiniStack y tarda **~3 s**. También se probó con **IAM evaluado de verdad** (modo Zero Trust), lo que confirma que las políticas de menor privilegio funcionan y que bloquean lo indebido.

| Criterio del Hito 3 (40 %) | Dónde se cumple |
|---|---|
| Terraform limpio, modular y funcional | `terraform/modules/*` (9 módulos) + `envs/ministack` y `envs/aws` · sección 3 |
| `terraform apply` en MiniStack | `make init apply` · sección 7 |
| Ejecución en entorno de nube | `make init apply ENV=aws` · sección 7.3 |
| Transacción completa en vivo | `scripts/demo.py` · sección 6 |
| Permisos restrictivos en IaC sin comodines `*` críticos | 10 plantillas JSON + verificación automática + modo Zero Trust · sección 4 |
| Plan de migración | No aplica: AWS es el proveedor final desde el Hito 1 |

---

## 2. Feedback del Hito 2 aplicado

| # | Pregunta del profesor | Respuesta | Cambio en el Hito 3 |
|---|---|---|---|
| 1 | ¿Hay elementos de más o repetidos en el nivel 2? | Casi todo se justifica: 2 Lambdas por menor privilegio, 2 buckets (el original intocable y el historial limpio, con permisos distintos), SQS + DLQ por resiliencia y Athena porque DynamoDB guarda solo lo último. Lo redundante era **dibujar DynamoDB dos veces** y poner **CloudWatch** en la vista de servicios. | Diagrama de nivel 2 simplificado (sección 2.1): **un solo DynamoDB con 3 tablas** (módulo `database`) y CloudWatch movido a observabilidad (módulo `monitoring`). |
| 2 | ¿Sirven 14 días de retención en la DLQ si el riego necesita datos casi instantáneos? | La retención **no retrasa nada**. A la DLQ solo llegan lotes que ya fallaron 3 veces, y guardarlos no cuesta nada (SQS cobra por operación). Lo que sí retrasaba era la **visibilidad de 180 s** entre reintentos. | **Timeout de la Lambda 30 → 10 s** y **visibilidad 180 → 60 s**. El peor caso hasta la DLQ baja de ~9 a **~3 min** (medido: **185 s**). Una regla en Terraform impide romper la relación visibilidad ≥ 6 × timeout. Nueva alarma `lotes-atrasados`: avisa si un lote espera más de 5 min. |
| 3 | ¿Por qué .gz si hay que ver el historial en S3 curated? | El historial no se mira abriendo archivos: se consulta con **Athena, que lee gzip directamente** y cobra por los bytes comprimidos que lee. | Comprobado en MiniStack: Athena consulta el JSONL.gz sin pasos extra. Compresión medida: **10,6 KB → 1,0 KB (10×)**. Se agregó la evolución a **Parquet** como tabla `lecturas_parquet` y consulta guardada `03-compactar-dia-a-parquet`. |

### 2.1 Nivel 2 simplificado

```mermaid
flowchart LR
  GW[Gateway IoT] -- "1 · HTTPS + token" --> API[API Gateway HTTP]
  API -- "2 · invoca" --> PS[Lambda presign]
  PS -- "3 · GetItem token" --> DDB[(DynamoDB<br/>catálogo · lecturas · alertas)]
  PS -. "4 · URL 300 s" .-> GW
  GW -- "5 · PUT CSV" --> RAW[(S3 raw · C1)]
  RAW -. "6 · evento" .-> Q[SQS · C2]
  Q -- "7 · lotes de 10" --> PR[Lambda processor · C3]
  PR -- "8-11 · SDK SigV4" --> DDB
  PR --> CUR[(S3 curated · C5)]
  CUR --> ATH[Glue + Athena · C5]
  Q -. "3 fallos" .-> DLQ[SQS DLQ]
```

### 2.2 Corrección encontrada al probar con IAM real

En el modo Zero Trust, MiniStack rechazó **todas** las subidas a S3 raw. La causa estaba en la política del bucket del Hito 2: usaba la condición `s3:content-type`, que **no es una clave de condición de S3**. Con `StringNotEquals`, una clave inexistente hace que el `Deny` se aplique siempre; en AWS real habría bloqueado toda la ingesta.

- **Antes:** dos statements (`SoloEscriturasEnPrefijoRaw` + `SoloCSV`).
- **Ahora:** uno solo, `SoloArchivosCSVEnPrefijoRaw`: `Deny s3:PutObject` con `NotResource: raw/*.csv`.
- **El tipo de contenido igual queda controlado:** la URL prefirmada firma `Content-Type: text/csv`, así que un PUT con otro tipo invalida la firma. Además, la Lambda valida el encabezado del CSV.

### 2.3 Otros ajustes
- **Se quitó la transición a Glacier.** Los lotes pesan ~3,2 KB, S3 no transiciona objetos menores a 128 KB por defecto, y Glacier IR cobra un mínimo de 128 KB por objeto. El CSV original se conserva 400 días y luego se borra.
- **El presupuesto sube de US$5 a US$10.** El pico estimado (US$7,14) habría disparado la alerta todos los meses de heladas.

---

## 3. Estructura del Terraform

```
terraform/
├── modules/
│   ├── agrosense/    compone todo (data.aws_caller_identity, tags comunes)
│   ├── storage/      C1 y C5 · S3 raw y curated, cifrado, bloqueo público, ciclo de vida, políticas
│   ├── queue/        C2 · SQS ingest + DLQ, política de la cola, evento S3 → SQS
│   ├── database/     C4 · DynamoDB (3 tablas) + catálogo de demostración
│   ├── compute/      C3 · Lambdas presign y processor, roles, logs, event source mapping
│   ├── api/          entrada · API Gateway HTTP, ruta POST /v1/lotes, throttling, permiso
│   ├── analytics/    C5 · Glue (JSON y Parquet), workgroups de Athena, consultas guardadas
│   ├── monitoring/   SNS + 3 alarmas + AWS Budget (solo AWS)
│   └── access/       roles de usuario: agrónomo, encargado, analista
└── envs/
    ├── ministack/    provider con endpoints locales; force_destroy; 2 predios demo
    └── aws/          provider real; deletion_protection; budget; backend S3 opcional
```

```mermaid
flowchart TB
  ENV[envs/ministack · envs/aws] --> AG[agrosense]
  AG --> ST[storage] & DB[database] & AN[analytics]
  ST --> QU[queue]
  ST & QU & DB --> CO[compute]
  CO --> API[api]
  QU & CO --> MO[monitoring]
  ST & DB & AN --> AC[access]
```

**Decisiones de diseño**
- **Un módulo por capa, con entradas y salidas explícitas.** Ningún módulo lee recursos de otro: todo pasa por variables y outputs. `scripts/verificar_terraform.py` comprueba que cada `module.X.Y` exista.
- **Las políticas IAM son plantillas JSON** (`templatefile`), no strings sueltos. Se leen como JSON (lo que pide la rúbrica) y los ARN se resuelven solos.
- **Nombres únicos y deterministas:** `agrosense-raw-<account_id>`. Así se evitan ciclos entre módulos (la cola necesita el bucket y el bucket necesita la cola).
- **Reglas que Terraform hace cumplir:**
  - `precondition`: visibilidad ≥ 6 × timeout;
  - `validation`: el entorno solo puede ser `ministack` o `aws`.
- **Diferencias entre entornos, solo por variables:**

| Variable | MiniStack | AWS |
|---|---|---|
| Endpoint | `localhost:4566` | real |
| `force_destroy` | sí | no (salvo `permitir_destroy`) |
| `deletion_protection` | no | sí |
| Predios de demo | 2 | 1 |
| Budget | — | US$10 |
| Concurrencia reservada | 10 | −1 (las cuentas nuevas tienen cuota 10; el *event source mapping* igual limita a 10) |

### 3.1 Recursos por capa

| Capa | Recursos Terraform | Parámetros clave |
|---|---|---|
| Entrada | `aws_apigatewayv2_api/integration/route/stage`, `aws_lambda_permission` | `POST /v1/lotes`; 20 rps sostenidas, ráfaga de 50; logs de acceso 14 días |
| C1 · Ingesta | `aws_s3_bucket` (raw), public access block, SSE-S3, ciclo de vida, política | Solo TLS; solo `raw/*.csv`; se borra a los 400 días |
| C2 · Desacople | `aws_sqs_queue` ×2, `aws_sqs_queue_policy`, `aws_s3_bucket_notification` | Visibilidad 60 s; long polling 20 s; 3 intentos; DLQ 14 días; SSE |
| C3 · Cómputo | `aws_lambda_function` ×2, `aws_iam_role(_policy)` ×2, log groups, `aws_lambda_event_source_mapping` | arm64; processor 256 MB y 10 s; lotes de 10; ventana 5 s; `ReportBatchItemFailures`; máx. 10 en paralelo |
| C4 · Estado | `aws_dynamodb_table` ×3, `aws_dynamodb_table_item` (catálogo demo) | On-demand; PK `predio_id`; TTL de 30 días en lecturas |
| C5 · Historial | `aws_s3_bucket` (curated), `aws_glue_catalog_database/table` ×2, `aws_athena_workgroup` ×2, `aws_athena_named_query` ×3 | Partition projection; tope de 100 MB por consulta; resultados de Athena 7 días |
| Observabilidad | `aws_sns_topic`, `aws_cloudwatch_metric_alarm` ×3, `aws_budgets_budget` | Alarmas: DLQ > 0, lote con más de 5 min de espera, errores de Lambda |
| Personas | `aws_iam_role(_policy)` ×3 | Sesión STS con etiqueta `predio_id`; `LeadingKeys` |

---

## 4. Seguridad en IaC (Zero Trust)

### 4.1 Las 10 políticas JSON

| Política | Tipo | Qué permite (y nada más) |
|---|---|---|
| `lambda-trust-policy` | Confianza | Solo `lambda.amazonaws.com` de esta cuenta asume los roles de las Lambdas |
| `presign-policy` | Rol | `s3:PutObject` en `raw/*`, `dynamodb:GetItem` en el catálogo y sus propios logs |
| `processor-policy` | Rol | Consumir su cola, leer `raw/*`, escribir `curated/lecturas/*` y lecturas/alertas, `Query` al catálogo y sus logs |
| `user-trust-policy` | Confianza | Asumir el rol solo con una sesión etiquetada `predio_id = PR-*` (agrónomo y encargado) |
| `agronomo-policy` | Rol | Su predio en DynamoDB (`LeadingKeys`), su workgroup de Athena y el historial de su predio |
| `encargado-policy` | Rol | `Query`/`GetItem` de lecturas y alertas de su predio |
| `analista-policy` | Rol | Historial anonimizado y su workgroup. **Deny** explícito a DynamoDB y a `raw/` |
| `raw-bucket-policy` | Recurso | **Deny** sin TLS; **Deny** PutObject fuera de `raw/*.csv` |
| `curated-bucket-policy` | Recurso | **Deny** sin TLS |
| `ingest-queue-policy` | Recurso | Solo el bucket raw de esta cuenta envía mensajes (`aws:SourceArn` + `aws:SourceAccount`) |

**Ningún `Allow` usa `*` en Action ni en Resource.** Los únicos `*` son:
- `s3:*` dentro de **Deny** (para rechazar conexiones sin TLS);
- comodines de ruta acotados a un prefijo (`raw/*`, `log-group:/aws/lambda/agrosense-processor:*`).

`scripts/verificar_terraform.py` lo comprueba en cada ejecución y falla si aparece un comodín.

### 4.2 Defensa contra el "DDoS de costo"
En un modelo de pago por uso, un ataque no tiene que botar el sistema: basta con que dispare la factura. Cada capa tiene un tope:

| Control | Valor | Recurso |
|---|---|---|
| Throttling en la única entrada pública | 20 rps, ráfaga de 50 | `aws_apigatewayv2_stage` |
| Token por gateway (hash SHA-256 en el catálogo) | 403 antes de tocar S3 | Lambda presign |
| URL de un solo uso, por 5 minutos | Expira sola | Lambda presign |
| Máximo de Lambdas simultáneas | 10 | `scaling_config` + concurrencia reservada |
| Tope por consulta de Athena | 100 MB | `aws_athena_workgroup` |
| Presupuesto mensual | US$10, aviso al 80 % (pronóstico) y al 100 % | `aws_budgets_budget` |

### 4.3 Prueba con IAM real (MiniStack `AUTH=true USE_SSL=1`)
Todo el flujo funcionó **con los roles de menor privilegio** (las Lambdas usan credenciales de su rol). Además, `demo.py zerotrust` dio estos resultados:

| Intento | Esperado | Resultado |
|---|---|---|
| Asumir el rol de agrónomo sin la etiqueta `predio_id` | Denegado | ✅ Denegado |
| Analista lee alertas en DynamoDB | Denegado (Deny explícito) | ✅ Denegado |
| Encargado de PR-001 escribe una alerta falsa | Denegado | ✅ Denegado |
| Encargado hace `Scan` de toda la tabla | Denegado | ✅ Denegado |
| Analista consulta Athena en su workgroup | Permitido | ✅ Permitido |
| Analista usa el workgroup de los agrónomos | Denegado | ✅ Denegado |
| Analista descarga un lote crudo de S3 raw | Denegado (Deny explícito) | ✅ Denegado |
| Agrónomo de PR-001 consulta PR-002 (`LeadingKeys`) | Denegado | Solo en AWS* |

\* MiniStack evalúa `dynamodb:LeadingKeys` y `aws:PrincipalTag`, pero **no reemplaza variables de política** como `${aws:PrincipalTag/predio_id}`, así que la consulta queda denegada incluso para el predio propio. AWS sí reemplaza estas variables (es el patrón documentado de acceso por fila). Esa prueba se hace con `demo.py zerotrust --entorno aws`.

---

## 5. Validación realizada

| Prueba | Entorno | Resultado |
|---|---|---|
| Sintaxis HCL de los 9 módulos y 2 entornos | `verificar_terraform.py` | ✅ |
| Variables obligatorias y outputs entre módulos | `verificar_terraform.py` | ✅ (también detecta errores introducidos a propósito) |
| 10 plantillas JSON válidas y sin comodines en Allow | `verificar_terraform.py` | ✅ |
| APIs que Terraform usa para crear y leer (S3, Lambda, DynamoDB, SQS, API GW v2, Athena, Logs) | MiniStack 1.6.1 | ✅ |
| Token falso → 403 · token válido → URL de 300 s | MiniStack | ✅ |
| PUT del CSV (3,2 KB, 60 lecturas) → evento → Lambda → 20 sensores en DynamoDB | MiniStack | ✅ **3,1 s** de punta a punta |
| Alerta HELADA en Z-01 (−0,4 °C ≤ 2 °C) | MiniStack | ✅ |
| Historial JSONL.gz en S3 curated (10,6 KB → 1,0 KB) | MiniStack | ✅ |
| Athena consulta el .gz por zona | MiniStack + DuckDB | ✅ |
| Pico: 50 lotes en paralelo | MiniStack | ✅ subidos en 1,9 s, procesados en 2,9 s |
| Lote malformado → 3 intentos → DLQ | MiniStack | ✅ en **185 s** (antes ~9 min) |
| Flujo completo con IAM evaluado (Zero Trust) | MiniStack `AUTH=true` | ✅ |
| Compactación a Parquet (`UNLOAD`) | MiniStack | ⚠️ MiniStack no soporta `UNLOAD`; queda para AWS |

**Pendiente en el computador del equipo:** ejecutar `terraform init/validate/apply` en los dos entornos. En el entorno donde se preparó la entrega estaba bloqueada la descarga de Terraform y del provider; por eso se validó con el chequeo estático y con un despliegue equivalente en boto3 (`tests/desplegar_equivalente.py`), que usa **los mismos nombres, parámetros y plantillas de política**.

---

## 6. Transacción de la demo (qué muestra `scripts/demo.py`)

```
[1] El gateway pide permiso a API Gateway (POST /v1/lotes)
   ✔ token falso → HTTP 403 (rechazado)
   ✔ token válido → HTTP 200 · URL prefirmada por 300 s
[2] El gateway sube el lote CSV directo a S3 raw (PUT con la URL)
   ✔ PUT → HTTP 200 · 60 lecturas · 3.2 KB
[3] S3 publica el evento ObjectCreated en la cola SQS
   ✔ mensaje en la cola · 0 esperando · 1 en proceso (ocultos 60 s)
[4] La Lambda processor valida el CSV y evalúa umbrales por zona
   ✔ 20 sensores actualizados en DynamoDB · 3.1 s desde el POST
[5] Resultado: estado, alertas e historial
   ✔ ALERTA HELADA en Z-01: -0.4 °C ≤ 2 °C
   ✔ historial en S3 curated (1054 bytes, gzip)
Transacción completa en 3.1 s: API Gateway → S3 → SQS → Lambda → DynamoDB + S3 curated
```

La mayor parte de los ~3 s es la **ventana de 5 s** del *event source mapping*, que junta hasta 10 lotes por invocación. Es una decisión de costo: un lote de helada tarda segundos y el gateway envía cada 5 minutos.

---

## 7. Runbook

### 7.1 Preparación (una vez)
```bash
pip install -r requirements.txt
terraform -version        # ≥ 1.6
```

### 7.2 MiniStack
```bash
ministack -d
terraform -chdir=terraform/envs/ministack init
terraform -chdir=terraform/envs/ministack validate
terraform -chdir=terraform/envs/ministack apply -auto-approve
python scripts/demo.py            # transacción
python scripts/demo.py dlq        # lanzarla al inicio: tarda ~3 min
python scripts/demo.py pico --lotes 50
python scripts/demo.py athena
python scripts/demo.py estado
```
Modo Zero Trust: ver el README (`AUTH=true USE_SSL=1`, `-var endpoint=https://localhost:4566 -var lambda_ca_bundle=<cert>`).

### 7.3 AWS
```bash
export TF_VAR_demo_gateway_token="<token>"
terraform -chdir=terraform/envs/aws init
terraform -chdir=terraform/envs/aws apply
python scripts/demo.py --entorno aws --token "$TF_VAR_demo_gateway_token"
python scripts/demo.py zerotrust --entorno aws
terraform -chdir=terraform/envs/aws apply -var permitir_destroy=true
terraform -chdir=terraform/envs/aws destroy
```

### 7.4 Riesgos de la demo y plan B

| Riesgo | Prevención | Plan B |
|---|---|---|
| Sin internet para `terraform init` | Hacer `init` antes de la clase (queda en `.terraform/`) | `tests/desplegar_equivalente.py` despliega lo mismo sin Terraform |
| `*.execute-api.localhost` no resuelve | `demo.py` usa la cabecera `Host` automáticamente | — |
| La DLQ tarda (~3 min) | Lanzar `demo.py dlq` al principio y mostrar el resultado al final | Mostrar la salida de la prueba de la sección 5 |
| Cuenta AWS nueva con cuota de concurrencia 10 | `processor_reserved_concurrency = -1` en `envs/aws` | — |
| La suscripción por correo de las alarmas no está confirmada | Confirmar el correo de SNS después del `apply` | — |

---

## 8. Costos (sin cambios en el modelo)
Para 25 predios: **US$2,65 al mes** en carga normal y **US$7,14** en pico de heladas, unos **US$2 por predio al año**.

Bajar el timeout a 10 s no cambia el costo, porque Lambda cobra por milisegundo usado. Las alarmas (3 × US$0,10) y el budget ya estaban considerados.
