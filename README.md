# AgroSense — TICS400 Arquitectura Cloud

Plataforma serverless de monitoreo agrícola IoT sobre AWS, definida con Terraform y simulada en MiniStack.
José Pablo Bernal · Vicente Zapata

```
Gateway IoT ──HTTPS+token──▶ API Gateway ──▶ Lambda presign ──▶ URL prefirmada (300 s)
     │
     └──PUT CSV──▶ S3 raw ──evento──▶ SQS (+DLQ) ──lotes de 10──▶ Lambda processor
                                                                   ├─▶ DynamoDB (estado y alertas)
                                                                   └─▶ S3 curated ──▶ Glue + Athena
```

| Carpeta | Contenido |
|---|---|
| `terraform/modules/` | 9 módulos: `storage`, `queue`, `database`, `compute`, `api`, `analytics`, `monitoring`, `access` y `agrosense` (los compone) |
| `terraform/envs/ministack/` | Entorno local (MiniStack) |
| `terraform/envs/aws/` | Entorno nube (AWS real) |
| `terraform/modules/*/policies/` | 10 políticas IAM en JSON (plantillas `.json.tftpl`), sin comodines en Allow |
| `lambda/` | Código de las Lambdas `presign` y `processor` |
| `scripts/demo.py` | Demo en vivo: transacción, DLQ, pico, Athena, Zero Trust |
| `scripts/verificar_terraform.py` | Chequeo estático: referencias entre módulos y menor privilegio |
| `scripts/simular_sensores.py` | Simulador de gateways (flujo continuo) |
| `tests/desplegar_equivalente.py` | Despliegue equivalente con boto3 (prueba de integración y plan B) |
| `docs/` | Hito 1, Hito 2 y Hito 3 (documento, guion de la demo) |

## Requisitos
- Terraform ≥ 1.6 · Python ≥ 3.10
- `pip install -r requirements.txt` (MiniStack, boto3, duckdb, python-hcl2)

## Demo local (MiniStack)

**macOS / Linux / WSL**
```bash
make ministack            # o: ministack -d
make init apply           # terraform init + apply en envs/ministack
make demo                 # transacción completa con helada en PR-001
make dlq                  # lote malformado -> 3 intentos -> DLQ (~3 min)
make pico                 # 50 lotes en paralelo
make athena               # SQL sobre el historial
make destroy
```

**Windows (PowerShell + Docker Desktop)**

MiniStack nativo en Windows crea los recursos pero **no puede ejecutar Lambdas** (usa `pass_fds`, que no existe en Windows). Por eso se corre en Docker, con una imagen que agrega DuckDB (Athena real) y boto3 (Lambdas):
```powershell
docker build -t agrosense-ministack docker/ministack         # una vez
docker run -d --name ministack -p 4566:4566 agrosense-ministack
terraform -chdir=terraform/envs/ministack init
terraform -chdir=terraform/envs/ministack apply -auto-approve
python scripts/demo.py               # transacción
python scripts/demo.py dlq
python scripts/demo.py pico --lotes 50
python scripts/demo.py athena
terraform -chdir=terraform/envs/ministack destroy -auto-approve
```
MiniStack no persiste datos: si se reinicia el contenedor (`docker rm -f ministack`), borra también `terraform/envs/ministack/terraform.tfstate*` antes del próximo `apply`.
Si usas `ministack -d` nativo (solo para crear recursos), define antes `$env:TMPDIR = $env:TEMP`; si no, falla al abrir `/tmp`.

### Modo Zero Trust (IAM evaluado de verdad)
MiniStack puede evaluar las políticas IAM (`AUTH=true`). Como los buckets exigen TLS, también se activa HTTPS (`USE_SSL=1`).

```bash
AUTH=true USE_SSL=1 ministack                       # en otra terminal
CERT=$(python -c "from ministack.core import tls; print(tls.resolve_tls_material()[0])")
terraform -chdir=terraform/envs/ministack apply -auto-approve \
  -var endpoint=https://localhost:4566 -var lambda_ca_bundle=$CERT
make demo zerotrust ENDPOINT=https://localhost:4566
```
**Windows (Docker)**: las Lambdas corren dentro del contenedor, así que el certificado es la ruta *dentro* del contenedor.
```powershell
docker rm -f ministack; Remove-Item terraform/envs/ministack/terraform.tfstate* -ErrorAction SilentlyContinue
docker run -d --name ministack -p 4566:4566 -e AUTH=true -e USE_SSL=1 agrosense-ministack
terraform -chdir=terraform/envs/ministack apply -auto-approve -var "endpoint=https://localhost:4566" -var "lambda_ca_bundle=/tmp/ministack-tls/server.crt"
python scripts/demo.py --endpoint https://localhost:4566
python scripts/demo.py zerotrust --endpoint https://localhost:4566
```

## Nube (AWS)
```bash
export TF_VAR_demo_gateway_token="<token-secreto>"   # nunca en el repo
cp terraform/envs/aws/terraform.tfvars.example terraform/envs/aws/terraform.tfvars
make init apply ENV=aws
python scripts/demo.py --entorno aws --token "$TF_VAR_demo_gateway_token"
python scripts/demo.py zerotrust --entorno aws       # incluye LeadingKeys por predio
# desmontar:
terraform -chdir=terraform/envs/aws apply -var permitir_destroy=true
make destroy ENV=aws
```
Costo esperado: US$2,65 al mes (normal) y US$7,14 (pico) para 25 predios. La demo cabe en el nivel gratuito. Un AWS Budget de US$10 avisa por correo.

## Verificación
```bash
make verificar            # terraform fmt + validate + scripts/verificar_terraform.py
```
