# AgroSense · Hito 3 — Guion de la demo en vivo (20 min)

**Antes de la clase (en casa, el mismo día):**
- [ ] `pip install -r requirements.txt` y `terraform -version` (≥ 1.6).
- [ ] `terraform init` en `envs/ministack` y en `envs/aws` (este último solo para `validate`), para que los providers queden descargados.
- [ ] Ensayo completo en MiniStack: `apply` → `demo.py` → `destroy`.
- [ ] Dejar abiertas tres terminales (T1 MiniStack y Terraform, T2 demo, T3 DLQ) y el editor en `terraform/`.
- [ ] Fuente grande en las terminales; colores activados.
- [ ] **Windows:** Docker Desktop encendido y la imagen construida (`docker build -t agrosense-ministack docker/ministack`). Sin contenedor `ministack` corriendo ni `terraform.tfstate` en `envs/ministack` (se parte de cero en el minuto 4:00).

### Comandos exactos (Windows, modo Zero Trust: IAM evaluado en vivo)
Medido en el ensayo: `validate` 6 s · `apply` 89 s · transacción 2,4 s · pico 2,7 s · Athena 4 s · DLQ 187 s · `destroy` 44 s.
```powershell
# T1 · 4:00
docker run -d --name ministack -p 4566:4566 -e AUTH=true -e USE_SSL=1 agrosense-ministack
terraform -chdir=terraform/envs/ministack validate
terraform -chdir=terraform/envs/ministack apply -auto-approve -var "endpoint=https://localhost:4566" -var "lambda_ca_bundle=/tmp/ministack-tls/server.crt"
# T3 · 6:00
python scripts/demo.py dlq --endpoint https://localhost:4566
# T2 · 6:30 en adelante
python scripts/demo.py --pausa --endpoint https://localhost:4566
python scripts/demo.py pico --lotes 50 --endpoint https://localhost:4566
python scripts/demo.py athena --endpoint https://localhost:4566
python scripts/verificar_terraform.py
python scripts/demo.py zerotrust --endpoint https://localhost:4566
# T1 · 18:00
terraform -chdir=terraform/envs/ministack destroy -auto-approve -var "endpoint=https://localhost:4566" -var "lambda_ca_bundle=/tmp/ministack-tls/server.crt"
```
La demo es solo en MiniStack (el profesor confirmó que no se exige desplegar en AWS). `envs/aws` queda en el repo como evidencia de portabilidad.

---

| Min | Quién | Qué se hace | Qué se dice |
|---|---|---|---|
| 0:00 | José Pablo | Portada | "Mostramos AgroSense desplegado con Terraform en MiniStack, con IAM evaluado de verdad, y una transacción real de punta a punta." |
| 0:45 | José Pablo | Lámina del feedback | "Aplicamos las tres observaciones del Hito 2: el nivel 2 sin duplicados, el timeout de 10 s con visibilidad de 60 s (la DLQ llega en ~3 min, no en ~9), y Athena leyendo gzip, con Parquet como evolución." |
| 1:30 | Vicente | Editor: árbol `terraform/` | "Son 9 módulos, uno por capa, y dos entornos. El código es el mismo; MiniStack y AWS solo cambian el provider y unas variables." |
| 2:30 | Vicente | `modules/compute/main.tf`: *event source mapping* + `precondition` | "Lotes de 10, ventana de 5 s, respuesta parcial y máximo 10 Lambdas. Si alguien pone una visibilidad menor que 6 veces el timeout, Terraform no deja aplicar." |
| 3:15 | Vicente | `policies/processor-policy.json.tftpl` | "Las políticas son JSON. La Lambda solo puede leer `raw/`, escribir `curated/lecturas/` y sus dos tablas. Ningún Allow usa `*`, y un script lo verifica." |
| 4:00 | Vicente | T1: `docker run ... -e AUTH=true -e USE_SSL=1 agrosense-ministack` · `terraform ... validate` · `terraform ... apply -auto-approve -var ...` (ver comandos exactos) | Mientras corre: "Crea 72 recursos: buckets cifrados, la cola con DLQ, 3 tablas, 2 Lambdas, la API, Glue, Athena, alarmas y los roles de usuario." |
| 6:00 | José Pablo | T3: `python scripts/demo.py dlq` | "Subimos un lote corrupto. Lo dejamos corriendo: en unos 3 minutos debería quedar aislado en la DLQ." |
| 6:30 | José Pablo | T2: `python scripts/demo.py --pausa` | Narrar los 5 pasos (abajo). |
| 10:00 | José Pablo | T2: `python scripts/demo.py pico --lotes 50` | "Reconexión: 50 lotes de golpe. La cola los absorbe y como máximo trabajan 10 Lambdas. Se procesan en ~3 s." |
| 11:00 | Vicente | T2: `python scripts/demo.py athena` | "El historial está en JSONL.gz y Athena lo lee directo. Comprimido pesa 10 veces menos, y Athena cobra por los bytes que lee." |
| 12:00 | José Pablo | T3: resultado de la DLQ | "Llegó a la DLQ en ~185 s: 3 intentos × 60 s. La cola principal nunca se bloqueó y la alarma avisa." |
| 13:00 | Vicente | T2: `python scripts/verificar_terraform.py` → OK | "Un script revisa los 9 módulos y las 10 políticas: si alguien agrega un `*` en un Allow, falla." |
| 13:30 | José Pablo | T2: `python scripts/demo.py zerotrust` | "MiniStack está evaluando IAM de verdad. Probamos cada rol: el agrónomo sin etiqueta de predio no entra, el analista no toca DynamoDB ni los lotes crudos y el encargado no puede escribir alertas falsas ni hacer Scan. 7 de 7 como se esperaba." |
| 15:00 | Vicente | Editor: `envs/ministack/main.tf` junto a `envs/aws/main.tf` | "Para la nube es el mismo módulo: cambian el provider y unas variables (protección contra borrado, budget, concurrencia). El entorno `aws` valida con `terraform validate`." |
| 16:00 | José Pablo | Lámina anti-DDoS de costo | "Cada capa tiene un tope: throttling de 20 rps, token y URL de 5 min, 10 Lambdas, 100 MB por consulta y un budget de US$10." |
| 17:00 | Vicente | T1: `terraform -chdir=terraform/envs/ministack destroy -auto-approve -var ...` | "Y con un comando se desmonta todo." (tarda ~45 s) |
| 18:00 | Ambos | Cierre | "Terraform modular, permisos mínimos verificados con IAM real y una transacción completa en ~3 s, por unos US$2 por predio al año. ¿Preguntas?" |

Quedan ~2 min de holgura para imprevistos o preguntas.

## Narración de la transacción (`demo.py --pausa`)
1. **POST /v1/lotes:** "El gateway pide permiso. Con un token falso recibe 403; con el válido, una URL que sirve 5 minutos para un solo archivo, en una ruta que decide el servidor."
2. **PUT a S3:** "Sube el lote de 3,2 KB directo a S3 y recibe 200. Aquí el gateway terminó: todo lo que sigue es asíncrono."
3. **SQS:** "S3 publica el evento en la cola. El mensaje queda oculto 60 s mientras la Lambda lo procesa."
4. **Lambda:** "Valida cada fila, revisa que cada sensor pertenezca a su zona y evalúa umbrales por zona."
5. **Resultado:** "Se actualizaron 20 sensores en DynamoDB, apareció la alerta de helada en la zona 1 y el historial quedó comprimido en S3. Unos 3 segundos en total."

## Preguntas probables
- **¿Por qué la transacción tarda ~3 s y no milisegundos?** La Lambda espera hasta 5 s para juntar lotes. Es una decisión de costo; el gateway igual envía cada 5 minutos en heladas.
- **¿Por qué no hay VPC?** El control es IAM en cada llamada. Una VPC obligaría a pagar un NAT Gateway, que sería el mayor costo fijo, sin ganar seguridad real.
- **¿Qué pasa si se cae la Lambda a la mitad?** El mensaje reaparece a los 60 s y se reintenta. Las claves salen del archivo de origen, así que no se duplica nada.
- **¿Cómo se sabe que los permisos son mínimos?** Hay tres pruebas:
  1. `verificar_terraform.py` falla si aparece un comodín;
  2. en MiniStack con `AUTH=true` todo el flujo funciona con esos roles;
  3. `demo.py zerotrust` muestra los rechazos.
- **¿Y en AWS real?** El mismo código tiene un entorno `envs/aws` que valida; solo cambian provider y variables. Lo único que MiniStack no puede mostrar es `LeadingKeys` por predio (no sustituye `${aws:PrincipalTag/predio_id}`), y eso es justo lo que AWS sí hace.
- **¿Qué encontraron al probar con IAM real?** Que la condición `s3:content-type` del Hito 2 no existe en S3 y habría bloqueado todas las subidas. Se reemplazó por `NotResource raw/*.csv`, y el tipo de contenido queda firmado en la URL.
