# Hito 2 — Arquitectura de detalle, seguridad (IAM) y estimación financiera

## AgroSense: Plataforma de Monitoreo Agrícola IoT

| | |
|---|---|
| **Asignatura** | TICS400 – Arquitectura Cloud |
| **Modalidad** | Trabajo en parejas |
| **Integrantes** | José Pablo Bernal · Vicente Zapata |
| **Entrega** | Hito 2 – día prueba 2 |
| **Entorno de simulación** | MiniStack (emulación local de AWS) |
| **Proveedor cloud final** | **AWS** `us-east-1` (sin migración) |
| **Repositorio** | `agrosense/` — diagramas, políticas IAM, código Lambda, modelo de costos y validación |

---

## 0. Respuesta al feedback del Hito 1

| Comentario recibido | Qué hicimos | Sección |
|---|---|---|
| ¿Está verificado que el problema es real? | Evidencia de INIA, U. de Chile, Fedefruta y el Ministerio de Agricultura sobre riego por calendario, baja adopción de sensores y pérdidas por heladas | 1.1 |
| Cuantificar la merma por riego inadecuado y el ahorro potencial | Cifras de agua, energía y rendimiento de estudios chilenos, aplicadas a un predio medio de 20 ha | 1.2 y 1.3 |
| ¿Cuánto pesa cada archivo? | Peso por lectura, por lote y volumen mensual por escenario | 2.3 |
| Conveniencia de S3 frente a conexiones directas | Comparación de 5 alternativas de ingesta con criterios explícitos | 4.1 |
| Relación entre sensores y zonas | Modelo predio → zona de riego → sensores, con reglas de alerta por zona y catálogo en DynamoDB | 2 |
| Implementación de la capa de cómputo | Configuración, algoritmo, manejo de errores y código real de la Lambda, probado en MiniStack | 5 |
| Justificación individual de cada servicio | Una ficha por servicio: rol, motivo, alternativa descartada y configuración | 4 |

---

## 1. Dominio y problema verificado

### 1.1 ¿Es realmente un problema?

| Evidencia | Dato | Fuente |
|---|---|---|
| El riego se decide de forma subjetiva | En Atacama, el 75 % de los productores decidía el riego observando calicatas, el 20 % copiaba a sus vecinos y solo el 5 % usaba la evapotranspiración | U. de Chile, Aqua-LAC 2014 [1] |
| El riego tradicional aplica agua de más | Los huertos de uva de mesa medidos vivían en exceso de humedad permanente, con consumos de 14.000–18.000 m³/ha/año | [1] |
| Casi nadie usa sensores | Menos del 10 % de los productores de uva de mesa usa sensores o estaciones meteorológicas | INIA, 2026 [2] |
| Baja adopción de riego eficiente | Solo un 12 % de los productores de uva de mesa usa tecnologías de riego eficiente | El Mostrador, 2025 [5] |
| Las heladas causan pérdidas masivas | Las heladas de septiembre de 2013 se estimaron entre US$500–600 millones (Ministerio) y cerca de US$1.000 millones (Fedefruta) | [7], [8] |
| Las pérdidas se respaldan con seguros | Alrededor del 60 % de los productores afectados en 2013 tenía seguro, lo que exige registros de condiciones | [9] |

**Conclusión:** el problema está documentado. Los productores riegan sin medir, aplican agua de más, casi no usan sensores y quedan expuestos a heladas sin alerta ni registro.

### 1.2 Merma asociada al riego inadecuado

| Tipo de merma | Cifra observada en Chile | Fuente |
|---|---|---|
| **Agua desperdiciada** | Entre un **20 % y un 50 %** del agua aplicada era evitable sin perder producción | [1] |
| **Mismo rendimiento con menos agua** | Uva Sultanina: 10.239 m³/ha (riego tradicional) vs 7.752 m³/ha (riego con sensores), con la **misma producción** (25,4 kg/planta). Un **24 % menos de agua** | [1], Tabla 1 |
| **Caso O'Higgins (uva de mesa)** | De 7.000 a 3.489 m³/ha: **−50 %** de agua | [1], Tabla 3 |
| **Energía de bombeo** | Ahorro proporcional al agua, valorizado en **US$200–1.000 por hectárea al año** | [1] |
| **Rendimiento perdido** | Un huerto de Red Globe (8 ha) pasó de 22.140 a 31.570 kg/ha al corregir el riego en exceso: el manejo tradicional rendía **~30 % menos** que su potencial | [1], Tabla 2 |
| **Calidad de fruta** | La fruta de calibre grande subió de 50 % a 70 % en el mismo huerto | [1] |

> El aumento de rendimiento del caso Red Globe no se debe solo al riego; el estudio lo atribuye al mejor desarrollo de raíces al eliminar el exceso de humedad. Lo usamos como referencia del potencial, no como promesa.

### 1.3 Ahorro potencial para un predio medio

**Predio medio de referencia:** 20 ha de uva de mesa en la zona central, 10 zonas de riego de 2 ha y 7.000 m³/ha por temporada.

| Concepto | Escenario conservador (−20 % agua) | Escenario observado (−50 % agua) |
|---|---|---|
| Agua aplicada sin sensores | 140.000 m³/temporada | 140.000 m³/temporada |
| **Agua ahorrada** | **28.000 m³** | **70.000 m³** |
| **Energía ahorrada** (US$200–1.000/ha) | **US$4.000/año** | **US$20.000/año** |
| Costo cloud de AgroSense | **~US$2/año** por predio (sección 8) | ~US$2/año |

**Lectura de negocio:** incluso en el escenario conservador, el ahorro de energía de un predio supera en más de mil veces el costo cloud. El costo relevante para el productor es el hardware (sensores y gateway), que queda fuera del alcance del MVP.

### 1.4 Usuario objetivo

| Usuario | Rol en AgroSense | Qué consulta |
|---|---|---|
| **Agrónomo asesor** (usuario principal) | Atiende una **cartera de ~25 predios** y recomienda riego y protección | Tendencias por zona y temporada (Athena) y alertas de sus predios |
| Encargado de fundo | Opera el riego de un predio | Estado actual y alertas de su predio (DynamoDB) |
| Analista / administrador | Opera la plataforma | Métricas agregadas sin datos personales (Athena) |

---

## 2. Modelo físico: predios, zonas de riego y sensores

### 2.1 Jerarquía

```mermaid
flowchart LR
    AG["Agrónomo asesor<br/>cartera ~25 predios"] --> PR["Predio PR-001<br/>20 ha · 1 gateway"]
    PR --> Z1["Zona de riego Z-01<br/>2 ha · 1 válvula · 1 cultivo"]
    PR --> Z2["Zona Z-02"]
    PR --> ZN["… Z-10"]
    Z1 --> S1["Sensor S-001<br/>sobre hilera"]
    Z1 --> S2["Sensor S-002<br/>entre hileras"]
```

| Nivel | Definición | Por qué existe |
|---|---|---|
| **Predio** | Fundo de un productor, con **un gateway** que junta las lecturas | Es la unidad de conexión a internet y de permisos (cada productor ve su predio) |
| **Zona de riego** | Sector controlado por **una válvula**, con un solo cultivo y suelo homogéneo (~2 ha) | Es la unidad donde se **decide** regar o proteger: las alertas se emiten por zona |
| **Sensor** | Sonda multiparámetro: humedad de suelo, humedad relativa, temperatura y pH | **2 sensores por zona** dan redundancia y representatividad: si uno falla, la zona sigue medida |

Un predio medio tiene **10 zonas × 2 sensores = 20 sensores**. La relación sensor → zona → predio vive en la tabla `agrosense-catalogo`, junto con el cultivo y los umbrales. La Lambda **descarta lecturas de sensores no registrados en la zona declarada**, lo que protege la calidad de los datos e impide inyectar sensores falsos.

### 2.2 Reglas de alerta por zona

| Alerta | Regla (umbral por cultivo, configurable en el catálogo) | Agregación en la zona | Por qué |
|---|---|---|---|
| `HELADA` | temperatura ≤ 2 °C | **Mínimo** de los sensores | Basta un punto bajo cero para dañar la zona |
| `GOLPE_CALOR` | temperatura ≥ 35 °C | **Máximo** | Mismo criterio de peor caso |
| `ESTRES_HIDRICO` | humedad de suelo < 20 % | **Promedio** | Evita que un sensor descalibrado dispare un riego innecesario |
| `PH_FUERA_RANGO` | pH < 5,5 o pH > 7,5 | **Promedio** | Mismo criterio |

### 2.3 Peso de cada archivo y volumen

| Elemento | Tamaño |
|---|---|
| 1 lectura (fila CSV) | ~51 bytes |
| Encabezado del CSV | ~93 bytes |
| **Lote normal** (20 sensores × 3 lecturas, envío cada 15 min) | **~3,2 KB** (medido: 3.200 bytes) |
| **Lote en heladas** (20 sensores × 5 lecturas, envío cada 5 min) | **~5,2 KB** |
| Mensaje SQS (evento S3) | ~1,5 KB, muy por debajo del bloque facturable de 64 KB |
| Ítem DynamoDB | ~250 bytes (< 1 KB: 1 unidad de escritura por ítem) |
| Lote en S3 curated (JSONL comprimido) | ~1 KB |

| Escenario | Lotes/mes | Volumen/mes | Velocidad promedio |
|---|---|---|---|
| Normal, 1 predio | 2.880 | ~9 MB | ~28 bit/s |
| Heladas, 1 predio | 8.640 | ~45 MB | ~139 bit/s |
| Cartera de 25 predios en heladas | 216.000 | ~1,1 GB | ~3,5 kbit/s |

**Volumen anual por predio:** ~250 MB (8 meses normales + 4 de heladas). El costo depende de la **cantidad de operaciones**, no de los megabytes: AgroSense maneja **muchos eventos pequeños**, no grandes volúmenes.

---

## 3. Arquitectura formal

### 3.1 Diagrama de arquitectura con protocolos

```mermaid
flowchart LR
    subgraph CAMPO["Predio (borde)"]
        SEN["20 sensores<br/>LoRa / RS-485"] --> GW["Gateway IoT<br/>buffer local store-and-forward"]
    end

    subgraph AWS["AWS us-east-1 · servicios regionales multi-AZ"]
        APIGW["API Gateway HTTP<br/>POST /v1/lotes"]
        LP["Lambda presign<br/>128 MB · 5 s"]
        RAW[("S3 raw<br/>SSE-S3 · solo TLS")]
        SQS["SQS agrosense-ingest<br/>visibilidad 180 s"]
        DLQ["SQS DLQ<br/>retención 14 días"]
        LPR["Lambda processor<br/>arm64 · 256 MB · 30 s<br/>concurrencia máx. 10"]
        CAT[("DynamoDB<br/>catálogo")]
        LEC[("DynamoDB<br/>lecturas · TTL 30 d")]
        ALE[("DynamoDB<br/>alertas")]
        CUR[("S3 curated<br/>JSONL.gz particionado")]
        GLUE["Glue Data Catalog<br/>partition projection"]
        ATH["Athena<br/>workgroups"]
        CW["CloudWatch<br/>logs + alarmas"]
    end

    AGR["Agrónomo / Analista"]
    ENC["Encargado de fundo"]

    GW -- "① HTTPS TLS 1.2+ · token del gateway" --> APIGW
    APIGW -- "② invocación síncrona (payload v2)" --> LP
    LP -- "③ GetItem (verifica token)" --> CAT
    LP -. "④ URL prefirmada SigV4 · 300 s" .-> GW
    GW -- "⑤ HTTPS PUT text/csv" --> RAW
    RAW -- "⑥ evento ObjectCreated (prefijo raw/, sufijo .csv)" --> SQS
    SQS -- "⑦ event source mapping · long polling 20 s · lote de 10" --> LPR
    SQS -. "tras 3 recepciones fallidas" .-> DLQ
    LPR -- "⑧ GetObject" --> RAW
    LPR -- "⑨ Query catálogo" --> CAT
    LPR -- "⑩ BatchWriteItem" --> LEC
    LPR -- "⑩ BatchWriteItem" --> ALE
    LPR -- "⑪ PutObject" --> CUR
    CUR --> GLUE --> ATH
    AGR -- "⑫ HTTPS · StartQueryExecution" --> ATH
    ENC -- "⑬ Query con LeadingKeys = su predio" --> ALE
    LPR -. "logs JSON" .-> CW
    DLQ -. "alarma si hay mensajes" .-> CW
```

### 3.2 Flujos de datos y protocolos

| # | Origen → destino | Protocolo / puerto | Autenticación | Contenido |
|---|---|---|---|---|
| ① | Gateway → API Gateway | HTTPS 443, TLS 1.2+ | Token propio del gateway (hash SHA-256 en el catálogo) | `x-predio-id`, `x-device-token` |
| ② | API Gateway → Lambda presign | Invocación síncrona AWS (proxy payload v2) | Permiso de recurso de Lambda | Evento HTTP |
| ③ | Lambda presign → DynamoDB catálogo | HTTPS, AWS SDK, SigV4 | Rol `agrosense-presign-role` | `GetItem` del ítem `_gateway` |
| ④ | Lambda presign → Gateway | HTTPS 443 (respuesta) | — | URL prefirmada válida 300 s, ruta fijada por el servidor |
| ⑤ | Gateway → S3 raw | HTTPS 443, `PUT` | Firma SigV4 incluida en la URL | CSV de 3–5 KB |
| ⑥ | S3 → SQS | Notificación de eventos de S3 | Política de la cola (solo ese bucket y cuenta) | JSON `ObjectCreated` (~1,5 KB) |
| ⑦ | SQS → Lambda processor | Event source mapping, long polling 20 s | Rol `agrosense-processor-role` | Lote de hasta 10 mensajes, ventana de 5 s |
| ⑧–⑪ | Lambda → S3 / DynamoDB | HTTPS, AWS SDK, SigV4 | Rol `agrosense-processor-role` | CSV, ítems y JSONL comprimido |
| ⑫ | Agrónomo/Analista → Athena | HTTPS 443, consola o SDK | Rol con workgroup propio | SQL; resultados en `athena-results/` |
| ⑬ | Encargado → DynamoDB (vía app) | HTTPS, SigV4 | Credenciales temporales con etiqueta `predio_id` | `Query` de sus alertas |

### 3.3 Flujo de red

- **Sin VPC propia.** Todos los servicios son administrados y regionales, y se acceden por endpoints públicos de AWS con TLS y firma SigV4. Poner la Lambda en una VPC obligaría a pagar un NAT Gateway por hora, que sería el mayor costo fijo del proyecto, sin ganar seguridad real: el control de acceso lo hace IAM en cada llamada.
- **Única entrada pública:** API Gateway (`POST /v1/lotes`), con limitación de tasa por ruta. Los buckets bloquean todo acceso público y rechazan conexiones sin TLS.
- **Alta disponibilidad incluida:** S3, SQS, DynamoDB y Lambda replican en varias zonas de disponibilidad sin configuración adicional.
- **Evolución:** si se agregara una VPC, se usarían VPC endpoints de tipo gateway para S3 y DynamoDB, que no tienen costo por hora.

### 3.4 Patrón de resiliencia

| Mecanismo | Configuración | Qué evita |
|---|---|---|
| **Desacople por cola** (queue-based load leveling) | S3 → SQS → Lambda | Que un pico de lotes sature el cómputo o la base de datos |
| **Respuesta parcial de lote** | `ReportBatchItemFailures` | Que un archivo malo obligue a reprocesar los 9 buenos del mismo lote |
| **Reintentos + DLQ** | `maxReceiveCount = 3`, DLQ con retención de 14 días | Perder datos o bloquear la cola con un archivo defectuoso |
| **Alarma sobre la DLQ** | CloudWatch: mensajes visibles > 0 | Que un error pase inadvertido |
| **Reprocesamiento (redrive)** | Mover mensajes de la DLQ a la cola tras corregir el error | Pérdida definitiva de un lote |
| **Visibilidad = 6 × timeout** | 180 s para una Lambda de 30 s | Que un mensaje se procese dos veces en paralelo |
| **Idempotencia** | Claves de DynamoDB y S3 derivadas del archivo de origen | Duplicados cuando un mensaje se entrega más de una vez |
| **Concurrencia acotada** | Máximo 10 ejecuciones (ESM + concurrencia reservada) | Que un pico dispare costos o sature DynamoDB: el exceso espera en la cola |
| **Store-and-forward en el gateway** | Buffer local cuando no hay señal | Pérdida de lecturas por cortes de conectividad rural |
| **Copia original en S3 raw** | Retención de 400 días | Poder reprocesar todo si se corrige un error en la Lambda |

### 3.5 Secuencia de una transacción

```mermaid
sequenceDiagram
    autonumber
    participant G as Gateway PR-001
    participant A as API Gateway
    participant P as Lambda presign
    participant R as S3 raw
    participant Q as SQS
    participant L as Lambda processor
    participant D as DynamoDB
    participant C as S3 curated
    G->>A: POST /v1/lotes (token)
    A->>P: invoca
    P->>D: GetItem catálogo (_gateway)
    P-->>G: URL prefirmada (300 s)
    G->>R: PUT lote.csv
    R->>Q: ObjectCreated
    Q->>L: lote de mensajes
    L->>R: GetObject
    L->>D: Query catálogo (zonas y umbrales)
    L->>D: BatchWriteItem lecturas + alertas
    L->>C: PutObject JSONL.gz
    L-->>Q: batchItemFailures = [] → mensaje eliminado
```

---

## 4. Justificación individual de servicios

| Servicio | Rol | Por qué este servicio | Alternativa descartada | Configuración clave |
|---|---|---|---|---|
| **API Gateway HTTP** | Única puerta pública para los gateways | Más barato que REST API para un endpoint simple y con integración nativa con Lambda | REST API: cuesta más y sus funciones extra (API keys, planes de uso) no se necesitan | `POST /v1/lotes`, limitación de tasa, solo HTTPS |
| **Lambda presign** | Entrega URLs prefirmadas | El dispositivo nunca guarda credenciales AWS y la ruta la decide el servidor | Claves IAM en el dispositivo: si se roban, dan acceso a la cuenta | 128 MB, 5 s, URL de 300 s |
| **S3 raw** (capa 1) | Recibe y conserva el CSV original | Barato, durable, emite eventos nativos y deja una copia auditable para reprocesar | Ver sección 4.1 | Privado, SSE-S3, solo TLS, solo CSV en `raw/`, ciclo de vida a Glacier IR a los 30 días |
| **SQS + DLQ** (capa 2) | Desacopla ingesta y cómputo | Garantiza entrega, reintentos, DLQ y trigger nativo a Lambda; 1 millón de requests gratis al mes | SNS: no guarda ni reintenta; EventBridge: reglas que no necesitamos | Visibilidad 180 s, long polling 20 s, DLQ tras 3 intentos |
| **Lambda processor** (capa 3) | Valida, evalúa zonas y persiste | Carga intermitente, costo cero en reposo, escala con la cola | ECS Fargate o EC2: costo base y operación sin beneficio | Python 3.12, arm64, 256 MB, 30 s, concurrencia 10 |
| **DynamoDB** (capa 4) | Estado reciente y alertas | Consultas por clave (predio + zona + tiempo) en milisegundos; serverless; permite seguridad por fila | RDS: instancia 24/7 y conexiones desde Lambda; Timestream: no está en MiniStack | On-demand, PK `predio_id`, TTL de 30 días |
| **S3 curated + Glue + Athena** (capa 5) | Historial y reportes del agrónomo | SQL sin servidores, se paga por consulta y los datos quedan en formato abierto | Redshift: costo fijo alto; EMR: sobredimensionado | JSONL gzip particionado; *partition projection* (sin crawlers) |
| **IAM** | Control de acceso | Un rol por función y por actor, con menor privilegio | Un rol compartido: un error expondría todo | 9 políticas (sección 7) |
| **CloudWatch** | Logs y alarmas | Integrado con Lambda y SQS, sin agentes | Herramientas externas: más costo y configuración | Retención de logs 14 días; alarmas de DLQ y errores |
| **Cifrado SSE-S3 y clave de AWS en DynamoDB** | Cifrado en reposo | Gratis y automático | Clave KMS propia: tiene costo mensual sin requisito que lo justifique | Activado en buckets y tablas |

### 4.1 ¿Por qué S3 y no una conexión directa?

| Criterio | **S3 con URL prefirmada (elegida)** | API → Lambda síncrona (lectura por lectura) | Escritura directa a DynamoDB/SQS | AWS IoT Core (MQTT) | Kinesis Data Streams |
|---|---|---|---|---|---|
| Credenciales en el dispositivo | Ninguna permanente (token propio + URL de 300 s) | Token | **Claves IAM en cada gateway** | Certificado X.509 por dispositivo | Claves IAM |
| Tolerancia a cortes rurales | Alta: el gateway guarda lotes y los sube al volver la señal | Baja: si falla la llamada, la lectura se pierde | Baja | Media: requiere conexión persistente | Baja |
| Copia original auditable | **Sí, el CSV queda en S3** | No | No | Solo si una regla la guarda en S3 | Temporal (retención limitada) |
| Invocaciones por predio al día (heladas) | **288** | ~28.800 (una por lectura) | ~28.800 escrituras | ~28.800 mensajes | Por registro |
| Costo fijo | Ninguno | Ninguno | Ninguno | Por minuto de conexión | **Por shard-hora, aunque no lleguen datos** |
| Cumple la capa 1 del marco (*object storage*) | **Sí** | No | No | Necesita S3 detrás | Necesita S3 detrás |
| Bidireccional (enviar órdenes al riego) | No | No | No | **Sí** | No |
| Complejidad para la demo | Baja | Baja | Baja | Alta | Media |

**Decisión:** S3 con URL prefirmada. Los datos llegan en **lotes periódicos y pequeños** desde zonas con **conectividad intermitente**; S3 conserva el original, genera **100 veces menos invocaciones** que una conexión por lectura y es justamente la capa 1 que exige el marco. **IoT Core queda como evolución** si AgroSense pasa a **controlar las válvulas** de riego, porque ahí sí se necesita comunicación bidireccional. Se conectaría al mismo bucket sin cambiar el resto.

---

## 5. Implementación de la capa de cómputo

### 5.1 Configuración

| Parámetro | `agrosense-processor` | `agrosense-presign` | Justificación |
|---|---|---|---|
| Runtime | Python 3.12 | Python 3.12 | Librerías estándar para CSV/JSON y `boto3` incluido |
| Arquitectura | **arm64** (Graviton) | arm64 | Un 20 % más barato por GB-segundo que x86 |
| Memoria | 256 MB | 128 MB | El lote pesa ~5 KB; más memoria no acelera el proceso |
| Timeout | 30 s | 5 s | Medido: 0,1–1,7 s por invocación en MiniStack |
| Trigger | SQS: lote de 10, ventana de 5 s | API Gateway | Agrupar mensajes reduce invocaciones |
| Respuesta | `ReportBatchItemFailures` | HTTP 200/400/403 | Reintenta solo lo que falló |
| Concurrencia | Máximo 10 | Por defecto | Protege a DynamoDB y acota el costo en un pico |
| Variables de entorno | `CURATED_BUCKET`, `TABLA_*`, `TTL_DIAS` | `RAW_BUCKET`, `TABLA_CATALOGO` | Sin nombres fijos en el código: el mismo paquete sirve en MiniStack y AWS |

### 5.2 Algoritmo de `agrosense-processor`

1. Recibe hasta 10 mensajes de SQS. Ignora el `s3:TestEvent` que S3 envía al configurar la notificación.
2. Valida la ruta `raw/predio=<id>/fecha=<YYYY-MM-DD>/<archivo>.csv` y obtiene el predio.
3. Descarga el CSV y verifica que el encabezado sea exactamente el esperado.
4. Carga del catálogo las zonas, sensores y umbrales del predio (en caché entre invocaciones).
5. Valida cada fila: sensor registrado en esa zona, fecha ISO-8601 y valores dentro de rangos físicos. Las filas inválidas se descartan y se cuentan.
6. Agrupa por zona y evalúa las 4 reglas de la sección 2.2.
7. Escribe en DynamoDB la **última lectura de cada sensor** (20 ítems con TTL de 30 días) y las alertas.
8. Escribe **todas** las lecturas válidas en S3 curated, comprimidas y particionadas por fecha y predio.
9. Registra un log JSON por lote y devuelve `batchItemFailures` con los mensajes que fallaron.

El código completo está en `lambda/processor/handler.py` (≈ 200 líneas).

### 5.3 Manejo de errores

| Situación | Comportamiento | Resultado |
|---|---|---|
| Fila con valor inválido o sensor desconocido | Se descarta la fila y el lote continúa | Log con el número de filas descartadas |
| Encabezado incorrecto, predio no registrado o lote sin filas válidas | `LoteInvalido`: el mensaje se marca como fallido | 3 intentos y luego DLQ + alarma |
| Error temporal (por ejemplo, limitación de DynamoDB) | Excepción: el mensaje se marca como fallido | Se reintenta; normalmente funciona en el 2.º intento |
| Mensaje entregado dos veces | Las claves se repiten y se sobrescribe con el mismo dato | Sin duplicados |
| Timeout de la Lambda | SQS vuelve a mostrar el mensaje tras 180 s | Reintento sin pérdida |

### 5.4 Rendimiento medido en MiniStack

| Medición | Resultado |
|---|---|
| Lote individual (60–100 filas) | 70–350 ms |
| Lote de 10 mensajes (pico) | ~1,6 s |
| 20 lotes simultáneos | Cola vacía en 2,7 s |
| Supuesto usado en el presupuesto | 500 ms por lote (conservador) |

---

## 6. Modelo de datos

### 6.1 Tablas DynamoDB (on-demand)

| Tabla | Partition key | Sort key | Contenido | TTL |
|---|---|---|---|---|
| `agrosense-catalogo` | `predio_id` | `zona_id` | Cultivo, superficie, lista de sensores, umbrales; ítem `_gateway` con el hash del token | No |
| `agrosense-lecturas` | `predio_id` | `zona_ts_sensor` = `Z-01#2026-11-01T06:00:00Z#S-001` | Última lectura de cada sensor por lote | 30 días |
| `agrosense-alertas` | `predio_id` | `zona_ts_tipo` = `Z-01#2026-11-01T06:00:00Z#HELADA` | Tipo, valor, umbral, cultivo, estado | No |

**Cambio respecto del Hito 1:** la partition key pasa de `parcela_id` a **`predio_id`**. Así, una sola `Query` trae todas las zonas de un predio, y IAM puede limitar a cada usuario a su predio con `dynamodb:LeadingKeys`.

| Patrón de acceso | Operación |
|---|---|
| Estado actual de un predio | `Query predio_id = PR-001` |
| Historial reciente de una zona | `Query predio_id = PR-001 AND zona_ts_sensor BETWEEN 'Z-01#t1' AND 'Z-01#t2'` |
| Alertas de una zona | `Query predio_id = PR-001 AND begins_with(zona_ts_tipo, 'Z-01#')` |
| Configuración de un predio | `Query` en el catálogo (una vez, luego en caché) |

### 6.2 Organización en S3

| Bucket / prefijo | Contenido | Ciclo de vida |
|---|---|---|
| `agrosense-raw-<cuenta>/raw/predio=PR-001/fecha=2026-11-01/lote-060000-a1b2c3.csv` | CSV original | Glacier Instant Retrieval a los 30 días; se elimina a los 400 días |
| `agrosense-curated-<cuenta>/curated/lecturas/fecha=…/predio=…/*.jsonl.gz` | Historial limpio, sin datos personales | Permanente |
| `agrosense-curated-<cuenta>/athena-results/{agronomos,analistas}/` | Resultados de consultas | Se eliminan a los 7 días |

El sufijo `<cuenta>` (ID de la cuenta AWS) hace únicos los nombres de bucket, que en AWS son globales.

### 6.3 Tabla Glue `agrosense.lecturas_curated`

- Formato JSON comprimido (gzip), con particiones `fecha` y `predio`.
- **Partition projection:** Athena deduce las particiones desde la ruta, sin pagar crawlers.
- Las consultas filtran por `fecha` y `predio`, así que solo leen los archivos necesarios.

---

## 7. Seguridad Zero Trust e IAM

### 7.1 Principios aplicados

| Principio | Cómo se aplica |
|---|---|
| **Nunca confiar en la red** | Cada llamada se autentica con SigV4 o con el token del gateway; no hay red "interna" de confianza |
| **Menor privilegio** | Un rol por función y por actor; acciones listadas una por una, sobre recursos con ARN específico |
| **Defensa en profundidad** | Políticas de identidad + políticas de recurso (bucket y cola) + cifrado |
| **Identidad por dispositivo** | Cada gateway tiene su token; revocarlo es cambiar un ítem del catálogo |
| **Acceso por fila** | `dynamodb:LeadingKeys` limita a cada usuario a su `predio_id` |
| **Credenciales temporales** | Personas y funciones usan roles (STS); no existen claves de larga duración |
| **Trazabilidad** | Logs JSON por lote en CloudWatch y CloudTrail para llamadas a la API |

### 7.2 Roles y políticas

| Actor | Rol | Política (`iam/`) | Puede | No puede |
|---|---|---|---|---|
| Lambda processor | `agrosense-processor-role` | `processor-policy.json` | Consumir la cola, leer `raw/`, escribir lecturas/alertas y `curated/lecturas/`, leer el catálogo, escribir sus logs | Borrar datos, leer otras tablas, administrar IAM |
| Lambda presign | `agrosense-presign-role` | `presign-policy.json` | Firmar `PUT` solo en `raw/`, leer el catálogo | Leer lotes, escribir en curated |
| Gateway IoT | — (sin identidad AWS) | Token + URL prefirmada | Subir 1 CSV a la ruta que le asigna el servidor, durante 300 s | Leer, listar o borrar |
| Encargado de fundo | `agrosense-encargado` | `encargado-fundo-policy.json` | `Query`/`GetItem` en lecturas y alertas **de su predio** | Otros predios, Athena, S3 |
| Agrónomo asesor | `agrosense-agronomo` | `agronomo-policy.json` | Estado y alertas del predio en sesión; Athena sobre las particiones de ese predio | Otros predios, datos crudos, escribir |
| Analista | `agrosense-analista` | `analista-policy.json` | Athena sobre todo el historial anonimizado | DynamoDB y bucket raw (denegación explícita) |
| Servicio S3 | — | `ingest-queue-policy.json` | Enviar eventos a la cola **solo desde el bucket raw de esta cuenta** | Cualquier otro origen |
| Todos | — | `raw-bucket-policy.json`, `curated-bucket-policy.json` | — | Conexiones sin TLS; escribir fuera de `raw/`; subir algo que no sea CSV |

**Agrónomo con varios predios:** la aplicación verifica qué predios tiene asignados y, al abrir uno, obtiene credenciales temporales (`sts:AssumeRole`) con la etiqueta de sesión `predio_id`. Esa etiqueta se usa en las condiciones de DynamoDB y en las rutas de S3, así que cada sesión solo ve un predio.

### 7.3 Políticas JSON principales

`ACCOUNT_ID` se reemplaza en Terraform por la cuenta real (en MiniStack: `000000000000`).

**Lambda processor** — `iam/processor-policy.json`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ConsumirColaIngesta",
      "Effect": "Allow",
      "Action": [
        "sqs:ReceiveMessage",
        "sqs:DeleteMessage",
        "sqs:ChangeMessageVisibility",
        "sqs:GetQueueAttributes"
      ],
      "Resource": "arn:aws:sqs:us-east-1:ACCOUNT_ID:agrosense-ingest"
    },
    {
      "Sid": "LeerLotesCrudos",
      "Effect": "Allow",
      "Action": [
        "s3:GetObject"
      ],
      "Resource": "arn:aws:s3:::agrosense-raw-ACCOUNT_ID/raw/*"
    },
    {
      "Sid": "EscribirHistoricoCurado",
      "Effect": "Allow",
      "Action": [
        "s3:PutObject"
      ],
      "Resource": "arn:aws:s3:::agrosense-curated-ACCOUNT_ID/curated/lecturas/*"
    },
    {
      "Sid": "EscribirEstadoYAlertas",
      "Effect": "Allow",
      "Action": [
        "dynamodb:PutItem",
        "dynamodb:BatchWriteItem"
      ],
      "Resource": [
        "arn:aws:dynamodb:us-east-1:ACCOUNT_ID:table/agrosense-lecturas",
        "arn:aws:dynamodb:us-east-1:ACCOUNT_ID:table/agrosense-alertas"
      ]
    },
    {
      "Sid": "LeerCatalogoZonas",
      "Effect": "Allow",
      "Action": [
        "dynamodb:Query"
      ],
      "Resource": "arn:aws:dynamodb:us-east-1:ACCOUNT_ID:table/agrosense-catalogo"
    },
    {
      "Sid": "EscribirLogsPropios",
      "Effect": "Allow",
      "Action": [
        "logs:CreateLogStream",
        "logs:PutLogEvents"
      ],
      "Resource": "arn:aws:logs:us-east-1:ACCOUNT_ID:log-group:/aws/lambda/agrosense-processor:*"
    }
  ]
}
```

**Lambda presign** — `iam/presign-policy.json`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "FirmarSubidaSoloEnRaw",
      "Effect": "Allow",
      "Action": [
        "s3:PutObject"
      ],
      "Resource": "arn:aws:s3:::agrosense-raw-ACCOUNT_ID/raw/*"
    },
    {
      "Sid": "VerificarTokenGateway",
      "Effect": "Allow",
      "Action": [
        "dynamodb:GetItem"
      ],
      "Resource": "arn:aws:dynamodb:us-east-1:ACCOUNT_ID:table/agrosense-catalogo"
    },
    {
      "Sid": "EscribirLogsPropios",
      "Effect": "Allow",
      "Action": [
        "logs:CreateLogStream",
        "logs:PutLogEvents"
      ],
      "Resource": "arn:aws:logs:us-east-1:ACCOUNT_ID:log-group:/aws/lambda/agrosense-presign:*"
    }
  ]
}
```

**Agrónomo asesor** — `iam/agronomo-policy.json`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "EstadoRecienteDelPredioAsignado",
      "Effect": "Allow",
      "Action": [
        "dynamodb:Query",
        "dynamodb:GetItem"
      ],
      "Resource": [
        "arn:aws:dynamodb:us-east-1:ACCOUNT_ID:table/agrosense-lecturas",
        "arn:aws:dynamodb:us-east-1:ACCOUNT_ID:table/agrosense-alertas"
      ],
      "Condition": {
        "ForAllValues:StringEquals": {
          "dynamodb:LeadingKeys": [
            "${aws:PrincipalTag/predio_id}"
          ]
        }
      }
    },
    {
      "Sid": "ConsultasAthenaEnSuWorkgroup",
      "Effect": "Allow",
      "Action": [
        "athena:StartQueryExecution",
        "athena:GetQueryExecution",
        "athena:GetQueryResults",
        "athena:StopQueryExecution"
      ],
      "Resource": "arn:aws:athena:us-east-1:ACCOUNT_ID:workgroup/agrosense-agronomos"
    },
    {
      "Sid": "LeerEsquemaGlue",
      "Effect": "Allow",
      "Action": [
        "glue:GetDatabase",
        "glue:GetTable",
        "glue:GetPartitions"
      ],
      "Resource": [
        "arn:aws:glue:us-east-1:ACCOUNT_ID:catalog",
        "arn:aws:glue:us-east-1:ACCOUNT_ID:database/agrosense",
        "arn:aws:glue:us-east-1:ACCOUNT_ID:table/agrosense/lecturas_curated"
      ]
    },
    {
      "Sid": "ListarHistorico",
      "Effect": "Allow",
      "Action": [
        "s3:ListBucket",
        "s3:GetBucketLocation"
      ],
      "Resource": "arn:aws:s3:::agrosense-curated-ACCOUNT_ID",
      "Condition": {
        "StringLike": {
          "s3:prefix": [
            "curated/lecturas/*",
            "athena-results/agronomos/*"
          ]
        }
      }
    },
    {
      "Sid": "LeerHistoricoSoloSuPredio",
      "Effect": "Allow",
      "Action": [
        "s3:GetObject"
      ],
      "Resource": "arn:aws:s3:::agrosense-curated-ACCOUNT_ID/curated/lecturas/fecha=*/predio=${aws:PrincipalTag/predio_id}/*"
    },
    {
      "Sid": "ResultadosDeSusConsultas",
      "Effect": "Allow",
      "Action": [
        "s3:GetObject",
        "s3:PutObject"
      ],
      "Resource": "arn:aws:s3:::agrosense-curated-ACCOUNT_ID/athena-results/agronomos/*"
    }
  ]
}
```

**Política de la cola** — `iam/ingest-queue-policy.json`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "SoloEventosDelBucketRaw",
      "Effect": "Allow",
      "Principal": {
        "Service": "s3.amazonaws.com"
      },
      "Action": "sqs:SendMessage",
      "Resource": "arn:aws:sqs:us-east-1:ACCOUNT_ID:agrosense-ingest",
      "Condition": {
        "ArnEquals": {
          "aws:SourceArn": "arn:aws:s3:::agrosense-raw-ACCOUNT_ID"
        },
        "StringEquals": {
          "aws:SourceAccount": "ACCOUNT_ID"
        }
      }
    }
  ]
}
```

**Política del bucket raw** — `iam/raw-bucket-policy.json`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "SoloTLS",
      "Effect": "Deny",
      "Principal": "*",
      "Action": "s3:*",
      "Resource": [
        "arn:aws:s3:::agrosense-raw-ACCOUNT_ID",
        "arn:aws:s3:::agrosense-raw-ACCOUNT_ID/*"
      ],
      "Condition": {
        "Bool": {
          "aws:SecureTransport": "false"
        }
      }
    },
    {
      "Sid": "SoloEscriturasEnPrefijoRaw",
      "Effect": "Deny",
      "Principal": "*",
      "Action": "s3:PutObject",
      "NotResource": "arn:aws:s3:::agrosense-raw-ACCOUNT_ID/raw/*"
    },
    {
      "Sid": "SoloCSV",
      "Effect": "Deny",
      "Principal": "*",
      "Action": "s3:PutObject",
      "Resource": "arn:aws:s3:::agrosense-raw-ACCOUNT_ID/raw/*",
      "Condition": {
        "StringNotEquals": {
          "s3:content-type": "text/csv"
        }
      }
    }
  ]
}
```

Las políticas del encargado, el analista, el bucket curated y la confianza de Lambda están en el Anexo A.

### 7.4 Uso de comodines

- **Ninguna sentencia `Allow` usa `*` en `Action`** ni en un recurso completo. El script de generación lo verifica automáticamente.
- El `*` solo aparece como **sufijo de un prefijo de objeto** (`raw/*`, `curated/lecturas/*`), que es la única forma de referirse a objetos dentro de una carpeta.
- `s3:*` aparece solo en la sentencia **`Deny`** que rechaza conexiones sin TLS. Es una barrera, no un permiso, y es la práctica recomendada por AWS.

### 7.5 Cifrado, datos personales y auditoría

| Control | Implementación |
|---|---|
| Cifrado en tránsito | TLS 1.2+ en API Gateway; buckets rechazan HTTP |
| Cifrado en reposo | SSE-S3 en buckets; cifrado con clave de AWS en DynamoDB |
| Datos personales (Ley 19.628 / 21.719) | El RUT y el contacto del productor **no entran al pipeline**; las lecturas solo llevan `predio_id`, `zona_id` y `sensor_id` |
| Secretos | Solo se guarda el hash SHA-256 del token del gateway; la comparación es en tiempo constante |
| Auditoría | Logs JSON por lote (retención 14 días), CloudTrail y alarma sobre la DLQ |
| Administración | Terraform con un rol de despliegue y MFA; la cuenta root no se usa |

### 7.6 Responsabilidad compartida

| AWS se encarga de | AgroSense se encarga de |
|---|---|
| Seguridad física, hardware, red global | Políticas IAM y de recursos |
| Parches del runtime de Lambda | Código de la Lambda y sus dependencias |
| Durabilidad y replicación de S3, SQS y DynamoDB | Clasificación de datos, cifrado activado y ciclo de vida |
| Disponibilidad de los endpoints | Tokens de los gateways y rotación de credenciales |

### 7.7 Consideraciones del entorno

- **MiniStack solo exige las políticas IAM si se inicia con `AUTH=true`.** La validación funcional (sección 9) corre sin esa opción; antes del Hito 3 repetiremos las pruebas con `AUTH=true`.
- **AWS Academy (Learner Lab):** si la cuenta del curso no permite crear roles, usaremos el `LabRole` existente y adjuntaremos estas políticas como documentación del diseño.

---

## 8. Presupuesto estimado

### 8.1 Supuestos

Cartera del **agrónomo asesor: 25 predios medianos** (20 sensores cada uno), región `us-east-1`.

| Parámetro | Carga normal | Pico de demanda (heladas) |
|---|---|---|
| Frecuencia de lectura | cada 5 min | **cada 1 min** |
| Envío de lotes | cada 15 min | **cada 5 min** |
| Lotes al mes (25 predios) | 72.000 | **216.000** (3×) |
| Escrituras en DynamoDB | 1,44 M | 4,35 M |
| Alertas por predio al mes | 20 | 1.000 |
| Consultas Athena (agrónomo + analista) | 200 | 1.000 |
| Consultas a DynamoDB desde la app | 125.000 | 500.000 |
| Duración de la Lambda processor | 500 ms a 256 MB | 500 ms a 256 MB |

**Precios de lista** (nov-2026): API Gateway HTTP US$1,00 por millón; Lambda US$0,20 por millón + US$0,0000133334 por GB-s (arm64); SQS US$0,40 por millón; S3 US$0,005 por 1.000 PUT, US$0,0004 por 1.000 GET y US$0,023 por GB-mes; DynamoDB on-demand US$0,625 por millón de escrituras, US$0,125 por millón de lecturas y US$0,25 por GB-mes; Athena US$5 por TB (mínimo 10 MB por consulta); CloudWatch Logs US$0,50 por GB y US$0,10 por alarma.

### 8.2 Costo mensual por componente (USD)

| Componente | Carga normal | Pico de demanda |
|---|---|---|
| API Gateway HTTP | 0,07 | 0,22 |
| Lambda (presign + processor) | 0,16 | 0,48 |
| S3 (requests + almacenamiento) | 0,78 | 2,39 |
| SQS (cola + DLQ, incluye *long polling*) | 0,35 | 0,52 |
| DynamoDB on-demand | 1,02 | 3,08 |
| Athena + Glue Data Catalog | 0,01 | 0,05 |
| CloudWatch (logs + 2 alarmas) | 0,27 | 0,42 |
| **Total precio de lista** | **US$2,65** | **US$7,14** |
| Con nivel siempre gratuito (Lambda, SQS, Logs, 25 GB DynamoDB) | US$1,98 | US$5,78 |
| **Por predio** | **US$0,11** | **US$0,29** |

**Costo anual por predio** (8 meses normales + 4 de heladas): **~US$2**. La estimación del Hito 1 (~US$10) era más alta porque escribía cada lectura en DynamoDB; ahora DynamoDB guarda solo la última lectura de cada sensor y el historial completo vive en S3.

### 8.3 Escalabilidad

| Escala | Normal (USD/mes) | Pico (USD/mes) | Pico por predio |
|---|---|---|---|
| 1 predio | 0,55 | 0,73 | 0,73 |
| 25 predios (1 agrónomo) | 2,65 | 7,14 | 0,29 |
| 100 predios | 9,23 | 27,20 | 0,27 |
| 500 predios | 44,33 | 134,15 | 0,27 |

El costo crece **en proporción a los datos**: no hay instancias ni costos por hora. Con pocos predios, el costo por predio es mayor porque pesan las partes casi fijas (*polling* de SQS y alarmas), que el nivel gratuito cubre.

### 8.4 Ráfaga por reconexión (traffic surge)

Si los 25 gateways pierden señal durante 6 horas en una noche de helada, al reconectarse suben **1.800 lotes** casi al mismo tiempo.

- SQS los recibe todos sin límite práctico de entrada.
- La Lambda procesa con un máximo de 10 ejecuciones en paralelo; el resto espera en la cola.
- Con ~1,6 s por grupo de 10 lotes (medido), la cola se vacía en **menos de un minuto**.
- **Costo adicional:** el mismo que procesar esos lotes en horario normal, porque se cobra por uso y no por velocidad.

### 8.5 Decisiones que reducen el costo

| Decisión | Efecto |
|---|---|
| Lotes en lugar de lecturas sueltas | 100× menos invocaciones, mensajes y PUT |
| DynamoDB solo con la última lectura por sensor y TTL de 30 días | −67 % a −80 % en escrituras; el TTL borra gratis |
| Historial comprimido y particionado en S3 | Athena lee pocos MB por consulta |
| *Partition projection* | Sin costo de crawlers de Glue |
| Lambda en arm64 con 256 MB | −20 % por GB-s frente a x86 |
| Sin VPC ni NAT Gateway | Evita el mayor costo fijo posible |
| SSE-S3 y clave de AWS en DynamoDB | Cifrado sin costo |
| Retención de logs de 14 días y ciclo de vida en S3 | El almacenamiento no crece sin control |
| Concurrencia máxima de 10 | Un pico no dispara el gasto |
| Alarma de AWS Budgets en US$5 | Aviso temprano ante cualquier desvío |

**Sensibilidad:** si DynamoDB se cobrara a la tarifa anterior de US$1,25 por millón de escrituras, el pico subiría de US$7,14 a ~US$9,95 al mes. La conclusión no cambia.

---

## 9. Validación previa en MiniStack

El script `scripts/validar_ministack.py` crea la arquitectura con boto3 (la misma que Terraform creará en el Hito 3), ejecuta los escenarios de la demo y verifica cada capa. Resultado de la ejecución del 1 de noviembre de 2026 (MiniStack 1.5.35):

| # | Verificación | Resultado |
|---|---|---|
| 1 | Buckets raw y curated privados, cifrados y con política TLS | ✅ agrosense-raw-000000000000, agrosense-curated-000000000000 |
| 2 | Cola con DLQ (maxReceiveCount=3) y evento S3 → SQS | ✅ visibilidad 15 s, long polling 20 s |
| 3 | Tablas catálogo, lecturas (TTL) y alertas | ✅ on-demand, PK predio_id |
| 4 | Lambda arm64 256 MB, concurrencia reservada 10, trigger SQS con respuesta parcial | ✅  |
| 5 | Lecturas en DynamoDB (1 ítem por sensor por lote) | ✅ PR-001=20, PR-002=20 en 2.4 s |
| 6 | Histórico JSONL.gz en S3 curated, particionado fecha/predio | ✅ 2 objetos |
| 7 | Alerta HELADA generada por zona | ✅ Z-01 · -2 °C ≤ 2 °C |
| 8 | Mensaje inválido aislado en la DLQ sin bloquear la cola | ✅  |
| 9 | La cola absorbe el pico y se vacía | ✅ 2.7 s |
| 10 | Esquema registrado en Glue Data Catalog | ✅ agrosense.lecturas_curated |
| 11 | Consulta SQL en Athena sobre el histórico | ✅ Top zonas más frías de PR-001: Z-01 t_min -2.0 °C; Z-04 t_min 13.7 °C; Z-10 t_min 13.9 °C |
| 12 | Token válido → 200 con URL; token falso → 403 | ✅ 200 / 403 |
| 13 | PUT con URL prefirmada dispara el pipeline completo | ✅ PUT 200 · lote-185739-568552.csv → HELADA en PR-002 |

**Resultado: 13/13 verificaciones correctas.**

```bash
pip install ministack boto3 duckdb
ministack -d                                   # MiniStack en localhost:4566
python scripts/validar_ministack.py --limpiar  # despliega, prueba y limpia
```

---

## 10. Riesgos actualizados

| Riesgo | Mitigación |
|---|---|
| IAM no se exige en MiniStack sin `AUTH=true` | Repetir la validación con `AUTH=true` antes del Hito 3 |
| La cuenta del curso no permite crear roles IAM | Usar `LabRole` y documentar las políticas de diseño |
| Diferencias entre MiniStack y AWS | Mismo código y mismo script de validación en ambos entornos |
| Gateway comprometido | Token por gateway, revocable; ruta fijada por el servidor; validación de sensores por zona |
| Sensor descalibrado | 2 sensores por zona y reglas con promedio para humedad y pH |
| Tarifas de AWS cambian | Modelo de costos parametrizado en `scripts/modelo_costos.py` |
| Costos inesperados en la nube | AWS Budgets, concurrencia máxima y `terraform destroy` después de cada prueba |

---

## 11. Próximos pasos (Hito 3)

| Tarea | Base ya lista en este hito |
|---|---|
| Terraform modular (storage, messaging, compute, database, analytics, iam) | Recursos y parámetros definidos en `validar_ministack.py` y políticas en `iam/` |
| `terraform apply` en MiniStack y en AWS | Provider con endpoints conmutables |
| Transacción end-to-end en vivo | `simular_sensores.py` con escenarios normal, helada, malformado y pico |
| Consulta analítica final | Tabla Glue y consultas de `sql/athena_queries.sql` |

---

## 12. Estructura del repositorio

```text
agrosense/
├── README.md
├── docs/
│   ├── hito1/AgroSense_Hito1_Resumen.md
│   └── hito2/AgroSense_Hito2.md          # este documento
├── iam/                                   # 9 políticas JSON (sección 7)
├── lambda/
│   ├── processor/handler.py               # capa 3 (sección 5)
│   └── presign/handler.py                 # entrada vía API Gateway
├── scripts/
│   ├── simular_sensores.py                # gateways IoT simulados
│   ├── validar_ministack.py               # validación previa (sección 9)
│   ├── reporte_validacion.json            # evidencia de la ejecución
│   └── modelo_costos.py                   # presupuesto (sección 8)
├── sql/athena_queries.sql
└── terraform/                             # Hito 3
```

---

## Anexo A — Políticas restantes

**Encargado de fundo** — `iam/encargado-fundo-policy.json`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "LeerSoloSuPredio",
      "Effect": "Allow",
      "Action": [
        "dynamodb:Query",
        "dynamodb:GetItem"
      ],
      "Resource": [
        "arn:aws:dynamodb:us-east-1:ACCOUNT_ID:table/agrosense-lecturas",
        "arn:aws:dynamodb:us-east-1:ACCOUNT_ID:table/agrosense-alertas"
      ],
      "Condition": {
        "ForAllValues:StringEquals": {
          "dynamodb:LeadingKeys": [
            "${aws:PrincipalTag/predio_id}"
          ]
        }
      }
    }
  ]
}
```

**Analista** — `iam/analista-policy.json`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ConsultasAthenaEnSuWorkgroup",
      "Effect": "Allow",
      "Action": [
        "athena:StartQueryExecution",
        "athena:GetQueryExecution",
        "athena:GetQueryResults",
        "athena:StopQueryExecution"
      ],
      "Resource": "arn:aws:athena:us-east-1:ACCOUNT_ID:workgroup/agrosense-analistas"
    },
    {
      "Sid": "LeerEsquemaGlue",
      "Effect": "Allow",
      "Action": [
        "glue:GetDatabase",
        "glue:GetTable",
        "glue:GetPartitions"
      ],
      "Resource": [
        "arn:aws:glue:us-east-1:ACCOUNT_ID:catalog",
        "arn:aws:glue:us-east-1:ACCOUNT_ID:database/agrosense",
        "arn:aws:glue:us-east-1:ACCOUNT_ID:table/agrosense/lecturas_curated"
      ]
    },
    {
      "Sid": "ListarHistorico",
      "Effect": "Allow",
      "Action": [
        "s3:ListBucket",
        "s3:GetBucketLocation"
      ],
      "Resource": "arn:aws:s3:::agrosense-curated-ACCOUNT_ID",
      "Condition": {
        "StringLike": {
          "s3:prefix": [
            "curated/lecturas/*",
            "athena-results/analistas/*"
          ]
        }
      }
    },
    {
      "Sid": "LeerHistoricoAnonimizado",
      "Effect": "Allow",
      "Action": [
        "s3:GetObject"
      ],
      "Resource": "arn:aws:s3:::agrosense-curated-ACCOUNT_ID/curated/lecturas/*"
    },
    {
      "Sid": "ResultadosDeSusConsultas",
      "Effect": "Allow",
      "Action": [
        "s3:GetObject",
        "s3:PutObject"
      ],
      "Resource": "arn:aws:s3:::agrosense-curated-ACCOUNT_ID/athena-results/analistas/*"
    },
    {
      "Sid": "SinAccesoADatosOperacionales",
      "Effect": "Deny",
      "Action": [
        "dynamodb:GetItem",
        "dynamodb:Query",
        "dynamodb:Scan",
        "dynamodb:BatchGetItem"
      ],
      "Resource": [
        "arn:aws:dynamodb:us-east-1:ACCOUNT_ID:table/agrosense-lecturas",
        "arn:aws:dynamodb:us-east-1:ACCOUNT_ID:table/agrosense-alertas",
        "arn:aws:dynamodb:us-east-1:ACCOUNT_ID:table/agrosense-catalogo"
      ]
    },
    {
      "Sid": "SinAccesoALotesCrudos",
      "Effect": "Deny",
      "Action": [
        "s3:GetObject"
      ],
      "Resource": "arn:aws:s3:::agrosense-raw-ACCOUNT_ID/*"
    }
  ]
}
```

**Bucket curated** — `iam/curated-bucket-policy.json`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "SoloTLS",
      "Effect": "Deny",
      "Principal": "*",
      "Action": "s3:*",
      "Resource": [
        "arn:aws:s3:::agrosense-curated-ACCOUNT_ID",
        "arn:aws:s3:::agrosense-curated-ACCOUNT_ID/*"
      ],
      "Condition": {
        "Bool": {
          "aws:SecureTransport": "false"
        }
      }
    }
  ]
}
```

**Confianza de los roles de Lambda** — `iam/lambda-trust-policy.json`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "LambdaAsumeRol",
      "Effect": "Allow",
      "Principal": {
        "Service": "lambda.amazonaws.com"
      },
      "Action": "sts:AssumeRole",
      "Condition": {
        "StringEquals": {
          "aws:SourceAccount": "ACCOUNT_ID"
        }
      }
    }
  ]
}
```

## Anexo B — Consultas analíticas (Athena)

```sql
-- AgroSense · consultas analíticas (Athena sobre agrosense.lecturas_curated)
-- Filtrar siempre por fecha y predio: Athena solo lee esas particiones.

-- 1. Resumen diario por zona: temperatura mínima/máxima y humedad promedio
SELECT fecha, zona_id,
       ROUND(MIN(temperatura_c), 1)     AS temp_min,
       ROUND(MAX(temperatura_c), 1)     AS temp_max,
       ROUND(AVG(humedad_suelo_pct), 1) AS humedad_prom
FROM agrosense.lecturas_curated
WHERE predio = 'PR-001'
  AND fecha BETWEEN '2026-10-01' AND '2026-10-31'
GROUP BY fecha, zona_id
ORDER BY fecha, zona_id;

-- 2. Horas en riesgo de helada por zona (lecturas cada 1 min en temporada de heladas)
SELECT zona_id,
       COUNT(*)                     AS lecturas_bajo_2c,
       ROUND(COUNT(*) / 60.0 / 2, 1) AS horas_aprox   -- 2 sensores por zona
FROM agrosense.lecturas_curated
WHERE predio = 'PR-001'
  AND fecha BETWEEN '2026-09-01' AND '2026-10-31'
  AND temperatura_c <= 2
GROUP BY zona_id
ORDER BY lecturas_bajo_2c DESC;

-- 3. Zonas que pasaron más tiempo bajo el umbral de humedad (apoyo a la decisión de riego)
SELECT zona_id,
       ROUND(100.0 * SUM(CASE WHEN humedad_suelo_pct < 20 THEN 1 ELSE 0 END) / COUNT(*), 1)
         AS pct_lecturas_secas
FROM agrosense.lecturas_curated
WHERE predio = 'PR-001'
  AND fecha >= '2026-10-01'
GROUP BY zona_id
ORDER BY pct_lecturas_secas DESC;

-- 4. Comparación entre predios de la cartera (analista, sin datos personales)
SELECT predio,
       ROUND(AVG(humedad_suelo_pct), 1) AS humedad_prom,
       ROUND(MIN(temperatura_c), 1)     AS temp_min
FROM agrosense.lecturas_curated
WHERE fecha = '2026-10-15'
GROUP BY predio
ORDER BY temp_min;
```

---

## Fuentes

1. Callejas, R. et al. (2014). *Generación e integración de tecnologías destinada al ahorro de agua de riego en dos regiones productoras de fruta en Chile*. Aqua-LAC 6(2), U. de Chile. https://research.csiro.au/gestionrapel/wp-content/uploads/sites/79/2016/11/Generaci%C3%B3n-e-integraci%C3%B3n-de-tecnolog%C3%ADas-destinada-al-ahorro-de-agua-de-riego-en-dos-regiones-productores-de-fruta-en-Chile-2014.pdf
2. FreshFruitPortal (2026). *Chilean researchers want to grow table grapes with less water while sustaining exports*. https://www.freshfruitportal.com/news/2026/03/12/table-grapes-chile-water/
3. Portal Frutícola. *INIA evalúa producir uva de mesa con la mitad del agua en la zona central de Chile*. https://www.portalfruticola.com/?p=612763
4. Portal Frutícola. *Iniciativa busca optimizar el uso del agua en parronales de uva de mesa*. https://www.portalfruticola.com/?p=597165
5. El Mostrador (2025). *Productores de uva de mesa fortalecen uso de sensores de suelo*. https://www.elmostrador.cl/agenda-pais/agenda-innovacion/2025/07/07/productores-de-uva-de-mesa-fortalecen-uso-de-sensores-de-suelo-para-enfrentar-la-escasez-hidrica/
6. Portal Frutícola (2025). *Sensores de humedad*. https://www.portalfruticola.com/noticias/2025/08/05/sensores-de-humedad/
7. El Dínamo (2013). *Ministro de Agricultura cifró las pérdidas por heladas en US$500 a US$600 millones*. https://www.eldinamo.cl/negocios/2013/10/01/ministro-de-agricultura-cifro-las-perdidas-por-heladas-en-cultivos-en-us-500-a-us-600-millones/
8. Portal Frutícola (2013). *Terremoto blanco daña principales zonas productoras de Chile*. https://www.portalfruticola.com/2013/10/03/terremoto-blanco-dana-principales-zonas-productoras-de-chile/
9. Diario de Cuyo (2013). *Hay fuertes daños por las heladas en Chile*. https://www.diariodecuyo.com.ar/noticias/hay-fuertes-danos-por-las-heladas-en-chile-743712.html
10. AWS Lambda pricing. https://aws.amazon.com/lambda/pricing/
11. Amazon SQS pricing. https://aws.amazon.com/sqs/pricing/
12. Amazon API Gateway pricing. https://aws.amazon.com/api-gateway/pricing/
13. Amazon DynamoDB on-demand pricing (verificación de tarifas vigentes). https://costbench.com/verify/dynamodb/
14. CloudBurn (2026). *Amazon SQS Pricing* (costo del *long polling* de triggers de Lambda). https://cloudburn.io/blog/amazon-sqs-pricing
