# Hito 1 — Propuesta de Negocio, Dominio y Selección de Servicios

## AgroSense: Plataforma de Monitoreo Agrícola IoT

| | |
|---|---|
| **Asignatura** | TICS400 – Arquitectura Cloud |
| **Modalidad** | Trabajo en parejas |
| **Integrantes** | José Pablo Bernal · Vicente Zapata |
| **Entrega** | Hito 1 – 28 de septiembre de 2026 |
| **Entorno de simulación** | MiniStack (emulación local de AWS) |
| **Proveedor cloud final** | **AWS** (predeterminado, sin migración) |

---

## 1. Pitch del dominio

### 1.1 Problema de negocio

Los productores agrícolas de pequeña y mediana escala en Chile (frutales, viñas, hortalizas) toman sus decisiones de riego y protección de cultivos de forma mayormente manual o reactiva. La falta de visibilidad sobre las condiciones del suelo y del ambiente genera tres problemas concretos:

- **Riego ineficiente:** se riega por calendario y no según la necesidad real del suelo, desperdiciando agua en zonas con estrés hídrico.
- **Pérdidas por heladas o golpes de calor detectados tarde:** sin alertas automáticas, el productor se entera del daño cuando ya es irreversible.
- **Ausencia de historial:** no hay registro de condiciones pasadas para comparar temporadas, justificar decisiones agronómicas o respaldar un seguro agrícola.

Los sensores de bajo costo ya existen, pero sus datos quedan en planillas o en el propio equipo, sin procesamiento ni análisis.

### 1.2 Usuario final

| Usuario | Necesidad | Cómo usa AgroSense |
|---|---|---|
| **Encargado de fundo / productor mediano** (sin perfil técnico) | Saber a tiempo si debe regar o proteger su cultivo | Recibe alertas y ve el estado actual de sus parcelas |
| **Agrónomo asesor** | Recomendar acciones a varios predios con datos | Revisa tendencias y reportes por parcela y temporada |
| **Analista / administrador** | Métricas agregadas de la plataforma | Ejecuta consultas SQL sobre el histórico |

### 1.3 Propuesta de valor

AgroSense ingiere lotes periódicos de lecturas de sensores de campo (humedad de suelo, humedad relativa, temperatura y pH), los procesa de forma asíncrona y desacoplada, detecta condiciones fuera de umbral y las persiste para consulta inmediata y análisis histórico. Todo sobre una arquitectura **serverless, elástica y de bajo costo**, cuyo gasto crece solo si crecen los datos: apropiada para el presupuesto de un productor mediano.

1. **Alertas tempranas** automáticas por parcela (helada, golpe de calor, estrés hídrico, pH).
2. **Histórico consultable** para decidir riego y manejo con datos.
3. **Costo proporcional al uso.**

### 1.4 Propuesta de valor en números

| Beneficio | Cifra de referencia | Fuente |
|---|---|---|
| **Ahorro de agua de riego** | 20–40 % menos agua al evitar riegos innecesarios con sensores de humedad de suelo | Portal Frutícola (2025) [1] |
| **Caso chileno (uva de mesa, zona central)** | Casi **50 % menos agua** usando sensores de suelo + datos meteorológicos (INIA La Cruz + CORFO Valparaíso) | INIA / Portal Frutícola [2] |
| **Ahorro de energía** | Menos horas de bombeo: el proyecto INIA proyecta 20 % menos agua y menor costo energético | INIA / Portal Frutícola [3] |
| **Riesgo de heladas** | Las heladas de 2013 causaron pérdidas estimadas entre US$500 y US$1.000 millones en la fruticultura | Ministerio de Agricultura / Fedefruta [4][5] |
| **Brecha de mercado** | Solo ~12 % de los productores de uva de mesa usa tecnologías de riego eficiente | El Mostrador (2025) [6] |
| **Costo de AgroSense (nube)** | ~US$0,5/mes por predio en temporada normal y ~US$1,5/mes en heladas: **~US$10 por predio al año** | Estimación propia, precios de lista AWS `us-east-1` |

**Lectura para el negocio:** incluso con el escenario conservador (20 % de ahorro de agua), el ahorro en agua y energía de un predio supera con amplio margen los ~US$10 anuales de infraestructura cloud. Además, una sola helada detectada a tiempo puede evitar pérdidas de una fracción relevante de la temporada.

> *Nota:* el costo del hardware (sensores y gateway) está fuera del alcance del MVP y no se incluye en la estimación.

**Fuentes:**
[1] https://www.portalfruticola.com/noticias/2025/08/05/sensores-de-humedad/
[2] https://www.portalfruticola.com/?p=612763
[3] https://www.portalfruticola.com/?p=597165
[4] https://www.eldinamo.cl/negocios/2013/10/01/ministro-de-agricultura-cifro-las-perdidas-por-heladas-en-cultivos-en-us-500-a-us-600-millones/
[5] https://www.portalfruticola.com/2013/10/03/terremoto-blanco-dana-principales-zonas-productoras-de-chile/
[6] https://www.elmostrador.cl/agenda-pais/agenda-innovacion/2025/07/07/productores-de-uva-de-mesa-fortalecen-uso-de-sensores-de-suelo-para-enfrentar-la-escasez-hidrica/

### 1.5 Alcance del MVP

| Dentro del alcance | Fuera del alcance |
|---|---|
| Ingesta de lotes CSV de sensores a S3 | Hardware real (se simula con un script Python) |
| Procesamiento por eventos con reintentos y DLQ | Aplicación móvil o frontend completo |
| Persistencia de lecturas y alertas | Notificaciones push/SMS reales |
| Consultas analíticas SQL sobre el histórico | Modelos predictivos / ML |
| Infraestructura 100 % en Terraform | Multi-región |

---

## 2. Diagrama de bloques preliminar (5 capas)

```mermaid
flowchart LR
    GW["Gateway IoT del predio<br/>(simulado con script Python)"]
    API["API Gateway HTTP<br/>+ Lambda presign"]

    subgraph C1["1 · Ingesta y Storage"]
        RAW[("S3<br/>agrosense-raw")]
    end
    subgraph C2["2 · Desacople"]
        SQS["SQS<br/>agrosense-ingest"]
        DLQ["SQS DLQ<br/>agrosense-ingest-dlq"]
    end
    subgraph C3["3 · Cómputo (FaaS)"]
        L["Lambda<br/>agrosense-processor"]
    end
    subgraph C4["4 · Estado"]
        LEC[("DynamoDB<br/>agrosense-lecturas")]
        ALE[("DynamoDB<br/>agrosense-alertas")]
    end
    subgraph C5["5 · Analítica"]
        CUR[("S3<br/>agrosense-curated")]
        GLUE["Glue Data Catalog"]
        ATH["Athena (SQL)"]
    end

    GW -->|solicita URL prefirmada| API
    GW -->|PUT lote CSV| RAW
    RAW -->|evento ObjectCreated| SQS
    SQS -->|trigger por lote| L
    SQS -.->|tras 3 fallos| DLQ
    L -->|GetObject| RAW
    L -->|PutItem| LEC
    L -->|PutItem si supera umbral| ALE
    L -->|JSONL particionado| CUR
    CUR --> GLUE --> ATH
    ATH -->|reportes| AG["Agrónomo / Analista"]
    ALE -->|consulta| PR["Encargado de fundo"]
```

**Servicios transversales:** IAM (roles de menor privilegio), KMS / SSE (cifrado en reposo), CloudWatch Logs (trazabilidad).

### 2.1 Flujo de una transacción (demo del Hito 3)

1. El gateway del predio (simulado) genera un lote CSV con las lecturas de los últimos minutos.
2. El lote se sube a **S3 `agrosense-raw`** en `raw/predio=<id>/fecha=<YYYY-MM-DD>/lote-<hhmm>.csv`.
3. S3 emite un evento **`ObjectCreated`** a la cola **SQS `agrosense-ingest`**.
4. La cola dispara la **Lambda `agrosense-processor`**, que descarga el archivo, valida cada lectura y evalúa los umbrales del cultivo.
5. La Lambda guarda las lecturas en **DynamoDB `agrosense-lecturas`** y las alertas en **`agrosense-alertas`**.
6. La Lambda escribe las lecturas limpias en **S3 `agrosense-curated`** (JSON Lines particionado por fecha).
7. **Athena**, con el esquema en **Glue Data Catalog**, ejecuta las consultas analíticas.

Si un mensaje falla 3 veces, pasa a la **DLQ** para su revisión, sin perder datos.

### 2.2 Peso de los archivos y volumen de datos

**Predio medio de referencia:** 10 parcelas con 20 sensores en total.

| Elemento | Tamaño aproximado |
|---|---|
| 1 lectura (fila CSV) | ~51 bytes |
| Encabezado del CSV | ~93 bytes por lote |
| **Lote en temporada normal** (20 sensores × 3 lecturas, envío cada 15 min) | **~3,2 KB** |
| **Lote en heladas** (20 sensores × 5 lecturas, envío cada 5 min) | **~5,2 KB** |
| Ítem en DynamoDB (incluye nombres de atributos y sobrecarga) | ~250 bytes |

| Escenario | Lotes/mes | Por día | **Por mes** | Velocidad promedio requerida |
|---|---|---|---|---|
| Normal (1 predio) | 2.880 | ~0,3 MB | **~9 MB** | ~28 bit/s |
| Heladas (1 predio) | 8.640 | ~1,5 MB | **~45 MB** | ~139 bit/s |
| Agrónomo con 25 predios en heladas | 216.000 | ~37 MB | **~1,1 GB** | ~3,5 kbit/s |

**Volumen anual por predio** (4 meses de heladas + 8 normales): **~250 MB**.

**Conclusiones:**
- El volumen es muy bajo: el gateway funciona incluso con conectividad rural limitada (2G/3G, LoRaWAN).
- Cada envío agrega ~2–5 KB de encabezados HTTP/TLS, así que el tráfico real es aproximadamente el doble del contenido. Por eso conviene enviar lotes y no lecturas sueltas.
- El costo del sistema depende de la **cantidad de operaciones** (escrituras en DynamoDB y PUT en S3), no del volumen en megabytes. AgroSense es un problema de **eventos frecuentes y pequeños**, no de *big data*, lo que justifica una arquitectura serverless orientada a eventos.

---

## 3. Selección de servicios por capa

| Capa | Servicio AWS (MiniStack) | Función en AgroSense | Justificación |
|---|---|---|---|
| Entrada | API Gateway HTTP + Lambda `presign` | Entrega URL prefirmada al gateway | El dispositivo nunca tiene credenciales permanentes |
| 1. Ingesta y Storage | **Amazon S3** (`agrosense-raw`) | Recibe lotes CSV por predio y fecha; conserva el original para auditoría | Barato, durable y con eventos nativos |
| 2. Desacople | **Amazon SQS** + DLQ | Encola cada archivo nuevo | Reintentos, DLQ y trigger nativo a Lambda; absorbe picos |
| 3. Cómputo | **AWS Lambda** (Python 3.12) | Valida, normaliza y detecta alertas | Carga intermitente, pago por invocación, escala con la cola |
| 4. Estado | **Amazon DynamoDB** | Estado reciente de lecturas y alertas por parcela | Acceso por clave (parcela + tiempo), serverless, baja latencia |
| 5. Analítica | **S3 curated + Glue Data Catalog + Athena** | SQL sobre el histórico para reportes ejecutivos | Sin clúster, pago por consulta, formato abierto |
| Transversal | IAM, KMS, CloudWatch Logs | Seguridad y observabilidad | Menor privilegio, cifrado y auditoría |

### 3.1 Justificación del paradigma de cómputo: Serverless (FaaS)

| Criterio | **Lambda (FaaS) ✅** | ECS / Fargate (CaaS) | EC2 (IaaS) |
|---|---|---|---|
| Patrón de carga | Ideal para lotes periódicos e intermitentes | Servicios siempre activos | Cargas estables y largas |
| Costo en reposo | Cero | Tareas corriendo, o escalar a cero con más configuración | Instancia encendida 24/7 |
| Escalado | Automático según mensajes en SQS | Políticas de autoscaling | Manual o con Auto Scaling Groups |
| Operación | Sin servidores que parchar | Imágenes, task definitions y servicios | SO, parches, red y disponibilidad |
| Integración con SQS | *Event source mapping* nativo | Polling propio | Polling propio |

**Decisión:** las lecturas llegan en lotes intermitentes y predecibles, sin necesidad de un proceso escuchando todo el tiempo. Cada lote se procesa en poco tiempo y sin estado, muy por debajo del límite de 15 minutos de Lambda. Es exactamente el caso de uso de FaaS.

---

## 4. Matriz comparativa tecnológica (taller con IA)

### 4.1 Metodología

Usamos **Claude (Anthropic)** como copiloto técnico. Para cada capa:

1. Pedimos alternativas con pros y contras **para nuestro caso** (lotes IoT periódicos, presupuesto bajo, demo en MiniStack).
2. **Validamos** cada propuesta con la documentación de MiniStack y AWS.
3. El **equipo tomó la decisión final**, descartando opciones no emulables localmente o sobredimensionadas.

### 4.2 Matriz por capa

**Capa 1 — Ingesta**

| Alternativa | Pros | Contras | Decisión |
|---|---|---|---|
| **Amazon S3** | Simple, barato, eventos nativos, guarda el archivo original | No es tiempo real estricto | ✅ Elegida |
| Kinesis Data Streams | Streaming en tiempo real | Costo por shard y más complejidad; no necesitamos latencia de segundos | ❌ |
| AWS IoT Core | MQTT y gestión de dispositivos | Curva de aprendizaje alta para el alcance del curso | ❌ Evolución futura |

**Capa 2 — Desacople**

| Alternativa | Pros | Contras | Decisión |
|---|---|---|---|
| **Amazon SQS** | Garantiza entrega, DLQ, reintentos, trigger Lambda nativo | Orden no garantizado (no crítico aquí) | ✅ Elegida |
| SNS + SQS (fan-out) | Varios consumidores en paralelo (p. ej. notificaciones + procesamiento) | Complejidad innecesaria con un solo flujo | ❌ Se reevalúa en Hito 2 si se agregan notificaciones |
| EventBridge | Reglas y filtrado avanzado | Más de lo necesario para un solo flujo | ❌ |

**Capa 3 — Cómputo**

| Alternativa | Pros | Contras | Decisión |
|---|---|---|---|
| **AWS Lambda** | Pago por uso, escala sola, sin servidores | Límite de 15 min, cold starts | ✅ Elegida |
| ECS / Fargate | Sin límite de duración, portabilidad Docker | Mayor costo base y configuración | ❌ Sobredimensionado |
| EC2 | Control total del SO | Parches, escalado manual, costo con baja utilización | ❌ |

**Capa 4 — Estado**

| Alternativa | Pros | Contras | Decisión |
|---|---|---|---|
| **Amazon DynamoDB** | Escrituras de alto volumen a baja latencia; clave parcela + tiempo encaja con series temporales | Consultas ad-hoc limitadas (se resuelven en la capa 5) | ✅ Elegida |
| RDS PostgreSQL | SQL completo, joins, ACID | Instancia siempre encendida; no hay relaciones complejas que lo justifiquen | ❌ |
| Amazon Timestream | Diseñada para series de tiempo | No es emulada por MiniStack | ❌ |

**Capa 5 — Analítica**

| Alternativa | Pros | Contras | Decisión |
|---|---|---|---|
| **S3 + Glue Catalog + Athena** | SQL sin clúster, pago por consulta, datos en S3 | Segundos de latencia por consulta | ✅ Elegida |
| Lambda programada + tabla de agregados en DynamoDB | Muy simple | Solo agregados predefinidos; no permite consultas ad-hoc ni es un data lake | ❌ |
| Amazon Redshift | Data warehouse de alto rendimiento | Costo fijo alto para nuestro volumen | ❌ |
| Amazon EMR | Procesamiento masivo con Spark | Sobredimensionado para el MVP | ❌ |

### 4.3 Prompts utilizados (evidencia)

> **Prompt 1:** "Estamos diseñando AgroSense, una plataforma que recibe lotes CSV de sensores agrícolas cada pocos minutos. Compara S3, Kinesis Data Streams y AWS IoT Core para la ingesta, con pros y contras para un MVP universitario que debe simularse en MiniStack."

> **Prompt 2:** "Para procesar cada archivo que llega a S3 a través de SQS, compara Lambda, ECS Fargate y EC2 considerando costo en reposo, escalado y operación."

> **Prompt 3:** "Necesitamos guardar lecturas por parcela y por tiempo y luego hacer reportes. Compara DynamoDB, RDS PostgreSQL y Timestream, y propone cómo separar el estado reciente del histórico analítico."

*(Capturas de la conversación en el anexo de la presentación.)*

### 4.4 Qué validamos y corregimos

| Propuesta evaluada | Validación del equipo | Resultado |
|---|---|---|
| Timestream para series de tiempo | MiniStack no lo emula | DynamoDB + histórico en S3 |
| Un objeto S3 por lectura individual | Genera una invocación por lectura y encarece el escenario de pico | Lotes CSV por predio |
| Analítica con Lambda programada y tabla de agregados | No cumple la idea de Data Lake / ETL del marco | S3 curated + Glue + Athena |
| IoT Core como punto de entrada | Aumenta la complejidad sin aportar a la demo | Evolución futura |

---

## 5. Declaración de proveedor cloud final

**Proveedor elegido: AWS. No se realizará migración a Azure ni GCP.**

- MiniStack emula todos los servicios elegidos con la misma API que AWS, lo que minimiza el riesgo técnico dado el plazo del proyecto.
- El equipo ya trabajó sobre AWS en los laboratorios del curso (ECS, Kubernetes/EKS, Terraform), lo que reduce la curva de aprendizaje para el Hito 3.
- El mismo código Terraform se aplica a ambos entornos cambiando solo la configuración del *provider* (endpoints locales vs. reales), clave para la demo en MiniStack **y** en la nube.

---

## 6. Datos sensibles y requisitos de acceso

### 6.1 Clasificación

| Dato | Sensibilidad | Motivo |
|---|---|---|
| Credenciales de gateways / dispositivos | **Crítica** | Permitirían inyectar datos falsos |
| Identidad y contacto del productor (nombre, RUT, teléfono) | **Alta** | Dato personal (Ley 19.628 / Ley 21.719) |
| Ubicación de predios y sensores | **Alta** | Información comercial y exposición de activos |
| Infraestructura (Terraform state, IAM) | **Alta** | Control total de la plataforma |
| Datos productivos y de manejo | **Media** | Valor comercial para el productor |
| Lecturas históricas y alertas | **Media-baja** | Útiles solo asociadas a un predio |

### 6.2 Actores y accesos (preliminar)

Se formalizarán en el Hito 2 como políticas IAM en JSON bajo menor privilegio.

| Actor | Acceso permitido | Acceso denegado |
|---|---|---|
| Gateway IoT (`sensor-device`) | `s3:PutObject` solo en `raw/predio=<su_id>/*`, vía URL prefirmada | Leer o borrar cualquier objeto |
| Lambda `processor` | Leer `raw/`, consumir SQS, escribir en ambas tablas y en `curated/` | Borrar datos, administrar IAM |
| Encargado de fundo | Leer lecturas y alertas **solo de sus parcelas** | Datos de otros productores |
| Agrónomo asesor | Leer parcelas **asignadas** | Datos personales de productores no asignados |
| Analista | Athena sobre `curated/` (sin datos personales) | Tablas DynamoDB y bucket `raw/` |
| Administrador | Infraestructura vía Terraform, con MFA | Uso de credenciales root |

### 6.3 Controles base

- Cifrado en reposo (SSE-S3/KMS, cifrado de DynamoDB) y TLS en tránsito.
- Buckets privados con *Block Public Access*.
- Un rol IAM por función, sin comodines `*` en acciones ni recursos críticos.
- Datos personales separados de las lecturas: el histórico analítico usa solo `parcela_id`.
- Logs en CloudWatch para auditoría.

---

## 7. Próximos pasos

| Hito | Entregables |
|---|---|
| **Hito 2** (día prueba 2) | Diagrama formal con protocolos y flujos; políticas IAM JSON de menor privilegio; costos mensuales en carga normal vs. pico de demanda (temporada de heladas y riego) |
| **Hito 3** (día de examen) | Terraform modular; `terraform apply` en MiniStack y AWS; transacción end-to-end en vivo; consulta en Athena |

---

## Anexo A — Modelo de datos preliminar

### A.1 Archivo de entrada (CSV)

```csv
sensor_id,parcela_id,timestamp,humedad_suelo_pct,humedad_relativa_pct,temperatura_c,ph_suelo
S-001,P-001,2026-09-28T06:00:00Z,23.4,88.0,1.6,6.8
S-002,P-001,2026-09-28T06:00:00Z,18.9,86.5,1.4,6.9
S-003,P-002,2026-09-28T06:00:00Z,31.2,79.0,3.8,7.9
```

Ruta en S3: `s3://agrosense-raw/raw/predio=PR-001/fecha=2026-09-28/lote-0600.csv`

### A.2 Tablas DynamoDB

| Tabla | Partition key | Sort key | Atributos principales |
|---|---|---|---|
| `agrosense-lecturas` | `parcela_id` | `ts_sensor` (`<timestamp>#<sensor_id>`) | humedad suelo, humedad relativa, temperatura, pH, predio_id, `ttl` |
| `agrosense-alertas` | `parcela_id` | `ts_tipo` (`<timestamp>#<tipo>`) | tipo, valor, umbral, estado (`ABIERTA`/`CERRADA`) |

DynamoDB guarda el estado reciente (TTL configurable); el histórico completo vive en S3 curated.

### A.3 Reglas de alerta iniciales

Valores de ejemplo, configurables por cultivo:

| Tipo | Condición |
|---|---|
| `HELADA` | temperatura ≤ 2 °C |
| `GOLPE_CALOR` | temperatura ≥ 35 °C |
| `ESTRES_HIDRICO` | humedad de suelo < 20 % |
| `PH_FUERA_RANGO` | pH < 5.5 o pH > 7.5 |

### A.4 Consultas analíticas objetivo (Athena)

```sql
-- Promedio, mínimo y máximo diario por parcela
SELECT parcela_id, fecha,
       AVG(humedad_suelo_pct) AS humedad_prom,
       MIN(temperatura_c)     AS temp_min,
       MAX(temperatura_c)     AS temp_max
FROM agrosense.lecturas_curated
GROUP BY parcela_id, fecha
ORDER BY fecha, parcela_id;

-- Lecturas en riesgo de helada por parcela
SELECT parcela_id, COUNT(*) AS lecturas_bajo_2c
FROM agrosense.lecturas_curated
WHERE temperatura_c <= 2
GROUP BY parcela_id
ORDER BY lecturas_bajo_2c DESC;
```

---

## Anexo B — Compatibilidad con MiniStack

| Servicio | Soporte | Nota para el proyecto |
|---|---|---|
| S3 | ✅ | Notificaciones de eventos despachadas a SQS |
| SQS | ✅ | Colas, DLQ, visibilidad |
| Lambda | ✅ | Ejecución real de Python y *event source mapping* desde SQS |
| DynamoDB | ✅ | Tablas, query, TTL |
| IAM / STS | ✅ | Políticas exigidas solo con `AUTH=true`; sin ello se almacenan pero no se aplican |
| Glue | ✅ | Data Catalog |
| Athena | ✅ | SQL sobre S3 respaldado por DuckDB (debe estar instalado) |
| API Gateway v2 | ✅ | HTTP APIs con integración Lambda |
| CloudWatch Logs | ✅ | Grupos y eventos de log |

## Anexo C — Riesgos y mitigaciones

| Riesgo | Mitigación |
|---|---|
| Diferencias de comportamiento entre MiniStack y AWS | Probar temprano S3→SQS→Lambda en ambos entornos |
| IAM no se exige por defecto en MiniStack | Levantar MiniStack con `AUTH=true` para validar políticas |
| Athena local depende de DuckDB | Incluir DuckDB en el setup documentado del repositorio |
| Archivos mal formados | Validación en Lambda + DLQ para no bloquear la cola |
| Costos inesperados en la nube | Presupuesto y alarma de facturación (Hito 2) |

## Anexo D — Estructura propuesta del repositorio

```text
agrosense/
├── README.md
├── docs/
│   ├── hito1/AgroSense_Hito1_Resumen.md
│   └── hito2/ (diagramas, políticas IAM, costos)
├── terraform/
│   ├── main.tf
│   ├── providers.tf        # endpoints MiniStack vs AWS
│   ├── variables.tf
│   └── modules/
│       ├── storage/        # S3 raw + curated
│       ├── messaging/      # SQS + DLQ
│       ├── compute/        # Lambda + event source mapping
│       ├── database/       # DynamoDB
│       ├── analytics/      # Glue + Athena
│       └── iam/            # roles y políticas
├── lambda/processor/handler.py
├── scripts/simular_sensores.py
└── sql/athena_queries.sql
```
