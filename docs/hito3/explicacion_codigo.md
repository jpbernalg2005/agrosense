# AgroSense · Hito 3 — Explicación del código, archivo por archivo

Guía para la demo. Cada archivo tiene tres partes:
- **Qué hace:** el contenido técnico.
- **Para decir:** una frase lista para usar en voz alta.
- **Si preguntan:** el detalle que conviene tener a mano.

El orden sigue el recorrido de un lote: entrada → capas 1 a 5 → herramientas de la demo.

---

## 0. Mapa rápido

```
lambda/                  Código que corre en la nube (2 funciones Python)
  presign/handler.py       Entrada: valida el token y entrega una URL prefirmada
  processor/handler.py     Cerebro: valida el CSV, evalúa alertas y guarda
terraform/
  modules/agrosense/       Módulo raíz: conecta los 9 módulos
  modules/storage/         C1 + C5: buckets S3 raw y curated
  modules/queue/           C2: SQS + DLQ + evento S3→SQS
  modules/compute/         C3: las 2 Lambdas, sus roles y el event source mapping
  modules/database/        C4: DynamoDB (3 tablas) + catálogo de demo
  modules/api/             Entrada: API Gateway HTTP
  modules/analytics/       C5: Glue + Athena
  modules/monitoring/      Alarmas, SNS y presupuesto
  modules/access/          Roles de las personas (Zero Trust)
  envs/ministack/          Entorno local (emulador)
  envs/aws/                Entorno AWS real (mismo código)
scripts/                 Demo, simulador, verificación y costos
tests/                   Despliegue equivalente sin Terraform (plan B)
sql/                     Consultas de Athena
docker/ministack/        Imagen de MiniStack para Windows
Makefile                 Atajos (make apply, make demo, …)
```

**Frase para abrir:** "Cada capa de la arquitectura es un módulo de Terraform, y cada permiso es una plantilla JSON que se puede revisar."

---

## 1. Código de las Lambdas

### `lambda/presign/handler.py` — la puerta de entrada

**Qué hace:**
1. Recibe el `POST /v1/lotes` desde API Gateway con dos headers: `x-predio-id` y `x-device-token`.
2. Valida el formato del predio con la regex `PR-\d{3,6}`. Si falta algo responde **400**.
3. Busca en la tabla `catalogo` el ítem `(predio, "_gateway")`, que guarda el **hash SHA-256** del token (nunca el token en claro).
4. Compara los hashes con `hmac.compare_digest`. Es una comparación en tiempo constante, para que no se pueda adivinar el token midiendo cuánto tarda la respuesta. Si no coinciden responde **403**.
5. **El servidor arma la ruta:** `raw/predio=PR-001/fecha=AAAA-MM-DD/lote-HHMMSS-xxxxxx.csv`.
6. Genera una **URL prefirmada** para `put_object`, con `ContentType: text/csv` dentro de la firma, válida 300 s.

**Para decir:** "El gateway nunca tiene credenciales de AWS. Solo tiene un token, y a cambio recibe una URL que sirve 5 minutos para subir un único CSV a una carpeta que decide el servidor."

**Si preguntan:**
- *¿Por qué no sube el archivo a través de la API?* Así la Lambda no carga el archivo: S3 recibe el PUT directo, lo que es más barato y aguanta más tráfico.
- *¿Cómo se rota el token?* Se cambia el hash del ítem `_gateway` en el catálogo.

### `lambda/processor/handler.py` — el cerebro (C3)

**Qué hace:** procesa los mensajes que llegan desde SQS, hasta 10 por invocación.

| Función | Qué hace |
|---|---|
| `lambda_handler` | Recorre los mensajes. Ignora el `s3:TestEvent`. Si un mensaje falla, lo agrega a `batchItemFailures`, así **solo ese mensaje** se reintenta (respuesta parcial de lote) |
| `procesar_lote` | Valida la ruta con `KEY_RE` (de ahí saca predio, fecha y archivo), descarga el CSV, revisa que el encabezado sea exactamente `COLUMNAS`, valida fila por fila y después evalúa, escribe estado y escribe historial |
| `catalogo` | Consulta las zonas del predio (cultivo, sensores, umbrales) y las guarda en `_cache_catalogo`, que se reutiliza mientras la Lambda siga "tibia". Ignora las zonas que empiezan con `_` (el ítem del gateway) |
| `validar_fila` | Descarta la fila si el sensor no pertenece a la zona, si el timestamp es inválido o si un valor está fuera de su rango físico (`RANGOS`: humedad 0–100, temperatura −20 a 60, pH 0–14). **Se descarta la fila, no todo el lote** |
| `evaluar_zonas` | Agrupa por zona. **Helada y calor usan el peor sensor**, porque basta uno para que haya riesgo. **Humedad y pH usan el promedio**, para que un sensor descalibrado no dispare la alerta solo. Las 4 reglas son HELADA, GOLPE_CALOR, ESTRES_HIDRICO y PH_FUERA_RANGO |
| `escribir_estado` | DynamoDB guarda **solo la última lectura de cada sensor**, con TTL de 30 días, más las alertas (`estado: ABIERTA`) |
| `escribir_curated` | Guarda **todas** las lecturas válidas en S3 curated como JSONL comprimido con gzip, en `curated/lecturas/fecha=…/predio=…/archivo.jsonl.gz` |

**Errores:** `LoteInvalido` (ruta mala, encabezado malo, predio sin registrar, lote sin filas válidas) hace fallar el mensaje. Después de 3 intentos, SQS lo mueve a la DLQ.

**Idempotencia:** las claves (`zona#timestamp#sensor`, `zona#timestamp#tipo`, y en S3 el nombre del archivo de origen) se derivan del lote. Reprocesar el mismo lote sobrescribe lo mismo y no duplica nada.

**Para decir:** "La Lambda valida, evalúa por zona de riego, que es donde se decide regar o proteger, y separa dos cosas: DynamoDB tiene el estado reciente para la app y S3 tiene el historial completo para analizar."

**Si preguntan:**
- *¿Por qué DynamoDB guarda solo lo último?* Es lo que consulta la app y mantiene el costo bajo. El historial está en S3, que se consulta con Athena.
- *¿Y si una fila viene mala?* Se descarta y se cuenta en `descartadas` en el log. El lote solo falla completo si no queda ninguna fila válida.

---

## 2. Terraform: módulo raíz y entornos

### `terraform/modules/agrosense/main.tf` (+ `variables.tf`, `outputs.tf`)
**Qué hace:** conecta los 9 módulos y pasa las salidas de uno como entradas de otro. Por ejemplo, el ARN del bucket raw va a la cola y a la Lambda. Obtiene el `account_id` con `aws_caller_identity` y define las **etiquetas comunes** (Proyecto, Curso, Entorno, IaC).

`outputs.tf` expone lo que necesita la demo: URL de la API, buckets, colas, tablas, workgroups y roles. `demo.py` lo lee con `terraform output -json agrosense`.

**Para decir:** "Este archivo es la arquitectura completa en 100 líneas: cada bloque es una capa."

### `terraform/envs/ministack/` y `terraform/envs/aws/`
| Archivo | MiniStack | AWS |
|---|---|---|
| `main.tf` | Llama al módulo `agrosense` con `force_destroy = true`, sin protección contra borrado, 2 predios de demo, y le pasa `AWS_ENDPOINT_URL` a las Lambdas para que hablen con el emulador | El **mismo módulo**, con protección contra borrado (salvo `permitir_destroy`), correo de alarmas, presupuesto de US$10 y concurrencia configurable |
| `providers.tf` | Credenciales `test` y **todos los endpoints** apuntando a `localhost:4566`. `insecure` solo si se usa HTTPS (certificado autofirmado) | Solo región y perfil de `~/.aws` |
| `variables.tf` | Endpoint, certificado para el modo Zero Trust, token de demo | Token **obligatorio y sensible** (sin valor por defecto), correo, concurrencia, `permitir_destroy` |
| `versions.tf` | Terraform ≥ 1.6, provider AWS 5.x, provider archive | Igual |
| `backend.tf` | — | Estado remoto en S3 con lock, comentado y listo para trabajo en equipo |
| `terraform.tfvars.example` | — | Plantilla. El token **no** va ahí, sino en `TF_VAR_demo_gateway_token` |

**Para decir:** "Para pasar a la nube no cambia el código: cambian el provider y cuatro variables."

---

## 3. Módulos por capa

### `modules/storage/` — C1 (raw) y C5 (curated)
- `main.tf` crea **2 buckets** con `for_each` (`agrosense-raw-<cuenta>` y `agrosense-curated-<cuenta>`). Los dos:
  - bloquean todo acceso público;
  - cifran con SSE-S3 (AES256).
- **Ciclo de vida:**
  - raw borra los CSV a los **400 días** y limpia subidas incompletas;
  - curated es permanente, solo borra los resultados de Athena.
  - No hay transición a Glacier porque los lotes pesan ~3 KB: S3 no mueve objetos de menos de 128 KB, y Glacier cobra un mínimo de 128 KB por objeto.
- `policies/raw-bucket-policy.json.tftpl`: **SoloTLS** (rechaza HTTP sin cifrar) y **SoloArchivosCSVEnPrefijoRaw** (`Deny PutObject` con `NotResource raw/*.csv`).
- `policies/curated-bucket-policy.json.tftpl`: solo TLS.

**Si preguntan:** esta política se corrigió en el Hito 3. La versión anterior usaba `s3:content-type`, que no es una clave de condición de S3, y habría bloqueado todas las subidas.

### `modules/queue/` — C2 desacople
- `main.tf`:
  - **DLQ** con retención de 14 días.
  - **Cola `ingest`** con visibilidad de 60 s, long polling de 20 s, retención de 4 días, cifrado y `redrive_policy` (3 intentos y luego a la DLQ).
  - **Notificación S3→SQS**, solo para `raw/*.csv`.
- `policies/ingest-queue-policy.json.tftpl`: solo el servicio S3, solo desde **este** bucket raw y **esta** cuenta (`aws:SourceArn` + `aws:SourceAccount`) puede enviar mensajes a la cola.

**Para decir:** "La cola absorbe los picos y aísla los errores: un lote corrupto no bloquea a los demás, termina en la DLQ y suena una alarma."

**Si preguntan por los 14 días:** la retención no agrega latencia. Solo afecta a lotes que ya fallaron 3 veces, no cuesta nada y la DLQ guarda solo el aviso: el CSV sigue 400 días en S3 raw. Además, AWS recomienda que la DLQ retenga más que la cola de origen (4 días).

### `modules/compute/` — C3 cómputo
- `main.tf`:
  - **Empaquetado:** `archive_file` arma un zip por Lambda.
  - **IAM:** un rol y una política **por función** (`for_each`).
  - **Logs:** log groups con retención de 14 días.
  - **Lambda `processor`:** Python 3.12, **arm64** (más barato), 256 MB, timeout de 10 s, concurrencia reservada de 10.
  - **Event source mapping:** lotes de 10 mensajes, ventana de 5 s, `ReportBatchItemFailures`, máximo 10 Lambdas en paralelo.
  - **`precondition`:** si la visibilidad de la cola es **menor que 6 × timeout**, Terraform no aplica (recomendación de AWS).
  - **Lambda `presign`:** 128 MB, timeout de 5 s.
- `policies/processor-policy.json.tftpl`: consumir **solo** la cola de ingesta, leer **solo** `raw/*`, escribir **solo** `curated/lecturas/*`, `PutItem`/`BatchWriteItem` **solo** en lecturas y alertas, `Query` **solo** en el catálogo y logs **solo** en su propio log group.
- `policies/presign-policy.json.tftpl`: `PutObject` en `raw/*` (necesario para firmar la URL), `GetItem` en el catálogo y sus logs.
- `policies/lambda-trust-policy.json.tftpl`: solo el servicio Lambda de **esta cuenta** puede asumir el rol.

**Para decir:** "Cada Lambda tiene su propio rol con lo mínimo. La que firma URLs no puede leer datos, y la que procesa no puede firmar nada."

### `modules/database/` — C4 estado
- `main.tf` crea **3 tablas** on-demand con `for_each`. Todas usan `predio_id` como clave de partición, lo que permite filtrar por fila en IAM con `LeadingKeys`.

  | Tabla | Clave de ordenamiento | Contenido |
  |---|---|---|
  | `catalogo` | `zona_id` | Zonas, sensores, umbrales y hash del token del gateway |
  | `lecturas` | `zona_ts_sensor` | Última lectura de cada sensor, con TTL |
  | `alertas` | `zona_ts_tipo` | Alertas por zona |

- También carga el **catálogo de demo**: un ítem `_gateway` por predio (con `sha256(token)`) y N zonas con sus sensores y umbrales de uva de mesa.

**Para decir:** "Un solo DynamoDB con tres tablas. La partición por predio permite que IAM limite a cada usuario a su propio predio."

### `modules/api/` — entrada pública
- `main.tf` crea:
  - una **API HTTP** con una sola ruta, `POST /v1/lotes`, que llama a la Lambda presign (integración proxy con timeout de 5 s);
  - un stage `$default` con **throttling de 20 rps y ráfagas de 50**, y logs de acceso en JSON (IP, ruta, estado, latencia);
  - un `aws_lambda_permission`: **solo esta API y solo esta ruta** pueden invocar la Lambda.

**Para decir:** "Es el único endpoint público, y tiene un tope de tráfico para que nadie pueda subir la factura."

### `modules/analytics/` — C5 historial consultable
- `main.tf`:
  - Base de datos de Glue y tabla **`lecturas_curated`** (JSON + gzip) con **partition projection**: Athena calcula las particiones `fecha` y `predio` sin crawlers.
  - Tabla **`lecturas_parquet`**, la evolución a formato columnar.
  - **2 workgroups** (agrónomos y analistas). Cada uno tiene su carpeta de resultados cifrada y un **tope de bytes por consulta**.
  - **3 consultas guardadas:** resumen diario por zona, riesgo de helada y compactación de un día a Parquet con `UNLOAD`.

**Para decir:** "No hay servidores de base de datos para el historial: Athena hace SQL directo sobre los archivos de S3 y cobra solo por los bytes que lee."

### `modules/monitoring/` — observabilidad
- `main.tf` crea un tema SNS (con correo opcional) y 3 alarmas:
  1. **DLQ con mensajes:** algún lote agotó sus 3 intentos.
  2. **`lotes-atrasados`:** el mensaje más antiguo de la cola lleva más de 300 s esperando. Eso significa que una alerta de helada llegaría tarde.
  3. **Errores de la Lambda processor.**
- Además crea un **presupuesto mensual** (solo en AWS) que avisa al 80 % del pronóstico y al 100 % del gasto real.

### `modules/access/` — personas (Zero Trust)
- `main.tf` crea **3 roles** (agrónomo, encargado, analista) con sesiones de máximo 1 hora.
- `policies/user-trust-policy.json.tftpl`: para asumir el rol de agrónomo o encargado, la sesión **tiene que** llevar la etiqueta `predio_id = PR-*`.
- `policies/agronomo-policy.json.tftpl`: lee lecturas y alertas **solo de su predio** (`dynamodb:LeadingKeys = ${aws:PrincipalTag/predio_id}`), usa Athena solo en su workgroup y en S3 solo lee el historial de su predio.
- `policies/encargado-policy.json.tftpl`: solo lectura de su predio en DynamoDB.
- `policies/analista-policy.json.tftpl`: Athena en su workgroup, todo el historial curated (sin datos personales) y escritura en `curated/parquet/` para compactar. Tiene **Deny explícito** sobre DynamoDB y sobre los lotes crudos.

**Para decir:** "Las credenciales son temporales y la sesión lleva el predio como etiqueta. IAM filtra por fila: un agrónomo de PR-001 no puede ver PR-002."

### Archivos `variables.tf`, `outputs.tf` y `versions.tf` de cada módulo
- **`variables.tf`:** entradas con valores por defecto documentados. Por ejemplo `visibility_timeout_seconds = 60`, `dlq_retention_seconds = 14 días`, `lecturas_ttl_days = 30`, `max_message_age_s = 300`.
- **`outputs.tf`:** lo que cada módulo entrega a los demás (ARN, nombres, URL).
- **`versions.tf`:** fija el provider AWS 5.x.

---

## 4. Scripts y herramientas de la demo

### `scripts/demo.py` — la demo en vivo
Lee la configuración desde `terraform output` y tiene 6 subcomandos:

| Comando | Qué muestra |
|---|---|
| `transaccion` (por defecto) | Los 5 pasos: token falso → 403, token válido → URL, PUT del CSV, mensaje en SQS, sensores actualizados en DynamoDB, alerta de HELADA en Z-01 y archivo en curated. Mide el tiempo total (~3 s). `--pausa` espera un Enter entre pasos |
| `dlq` | Sube un CSV malformado y espera hasta que aparece en la DLQ (~185 s) |
| `pico --lotes 50` | 50 lotes en paralelo: la cola los absorbe con un máximo de 10 Lambdas |
| `athena` | Consulta SQL del día por zona en el workgroup de agrónomos |
| `zerotrust` | Asume cada rol y prueba lo que **debe** fallar: agrónomo sin etiqueta, analista leyendo DynamoDB o raw, encargado escribiendo una alerta falsa o haciendo Scan. También prueba lo que **debe** funcionar: el analista en su workgroup |
| `estado` | Mensajes en las colas e ítems por tabla |

Detalles técnicos: la clase `Nube` arma los clientes para MiniStack o AWS. `http()` resuelve `*.execute-api.localhost` con el header `Host` cuando el DNS local no lo resuelve. `generar_csv` crea 10 zonas × 2 sensores × 3 lecturas, y en el escenario de helada pone la zona Z-01 bajo 2 °C.

### `scripts/simular_sensores.py` — simulador de gateways
Genera lecturas realistas con un ciclo diario (seno: mínimo cerca de las 03:00, máximo cerca de las 15:00) más ruido. Escenarios: normal, helada, calor, sequía, pH, mixto y malformado. Puede subir directo a S3, pasar por la API (`--api-url`), simular picos (`--pico`) o solo guardar los archivos localmente (`--dry-run`).

### `scripts/verificar_terraform.py` — control de calidad
Sin descargar providers, revisa:
1. que todos los `.tf` se puedan parsear;
2. que cada módulo reciba variables existentes y todas las obligatorias;
3. que cada `module.X.Y` y `var.Z` usados existan;
4. que las 10 plantillas JSON sean válidas;
5. **que ningún `Allow` use `*` ni `servicio:*` en la acción, ni `*` en el recurso.**

**Para decir:** "Si alguien agrega un comodín en un permiso, este script falla."

### `scripts/modelo_costos.py` — modelo de costos
Calcula el costo mensual para 25 predios en dos escenarios (normal: lotes cada 15 min; heladas: cada 5 min), componente por componente, con y sin nivel gratuito. También calcula el costo anual por predio (8 meses normales + 4 de heladas, cerca de US$2) y la sensibilidad a 1, 100 y 500 predios. Genera `costos.json`.

### `tests/desplegar_equivalente.py` — plan B
Crea en MiniStack, con boto3 y **sin Terraform**, los mismos recursos con los mismos nombres y **las mismas plantillas de política** (emula `templatefile`). Escribe una salida con el mismo formato que `terraform output`, que se usa con `demo.py --config`. Sirve para comprobar que MiniStack soporta todo y como respaldo si `apply` falla en vivo.

### `sql/athena_queries.sql`
4 consultas de ejemplo: resumen diario por zona, horas en riesgo de helada, zonas más secas (apoyo para decidir el riego) y comparación entre predios para el analista. Todas filtran por `fecha` y `predio`, así Athena solo lee esas particiones.

### `Makefile`
Atajos: `make ministack`, `init`, `plan`, `apply`, `destroy`, `verificar`, `demo`, `dlq`, `pico`, `athena`, `zerotrust`, `estado`. `ENV=aws` cambia de entorno.

### `docker/ministack/Dockerfile`
Imagen de MiniStack 1.6.1 con DuckDB para que Athena ejecute SQL real. Existe porque en **Windows** MiniStack nativo no puede ejecutar Lambdas (usa `pass_fds`). Usa una base Debian porque DuckDB no publica paquetes para Alpine.

### `requirements.txt` y `.gitignore`
- **Dependencias:** ministack, boto3, duckdb y python-hcl2.
- **`.gitignore`:** excluye el estado de Terraform, los `*.tfvars` (pueden tener secretos), los zips de `.build/` y las salidas locales.

---

## 5. Hilo para contar la transacción (en 30 segundos)

1. **`presign/handler.py`** valida el token → URL de 5 min.
2. El gateway hace el **PUT** a S3 raw (`storage`). La política del bucket solo acepta `raw/*.csv` por TLS.
3. S3 avisa a **SQS** (`queue`). Si algo falla: 3 intentos y luego la DLQ con alarma (`monitoring`).
4. El **event source mapping** (`compute`) entrega lotes de 10 a **`processor/handler.py`**, que valida, evalúa por zona y escribe.
5. **DynamoDB** (`database`) queda con el estado reciente y las alertas. **S3 curated** queda con el historial, que se consulta con **Athena** (`analytics`).
6. Las personas entran con **roles temporales** (`access`) que solo ven su predio.
