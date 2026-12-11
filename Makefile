# AgroSense · Hito 3 — atajos (macOS / Linux / WSL). En Windows ver README (PowerShell).
ENV       ?= ministack
TF        := terraform -chdir=terraform/envs/$(ENV)
PY        ?= python3
ENDPOINT  ?= http://localhost:4566

.PHONY: ministack ministack-zt init plan apply destroy verificar demo demo-pausa dlq pico athena zerotrust estado

ministack:            ## MiniStack modo simple (IAM no se evalúa)
	ministack -d

ministack-zt:         ## MiniStack modo Zero Trust (IAM + TLS). Deja la terminal ocupada.
	AUTH=true USE_SSL=1 ministack

init:
	$(TF) init

plan:
	$(TF) plan

apply:
	$(TF) apply -auto-approve

destroy:
	$(TF) destroy -auto-approve

verificar:            ## formato, validate y chequeos de menor privilegio
	terraform fmt -recursive terraform
	$(TF) validate
	$(PY) scripts/verificar_terraform.py

demo:
	$(PY) scripts/demo.py transaccion --entorno $(ENV) --endpoint $(ENDPOINT)

demo-pausa:
	$(PY) scripts/demo.py transaccion --entorno $(ENV) --endpoint $(ENDPOINT) --pausa

dlq:
	$(PY) scripts/demo.py dlq --entorno $(ENV) --endpoint $(ENDPOINT)

pico:
	$(PY) scripts/demo.py pico --lotes 50 --entorno $(ENV) --endpoint $(ENDPOINT)

athena:
	$(PY) scripts/demo.py athena --entorno $(ENV) --endpoint $(ENDPOINT)

zerotrust:
	$(PY) scripts/demo.py zerotrust --entorno $(ENV) --endpoint $(ENDPOINT)

estado:
	$(PY) scripts/demo.py estado --entorno $(ENV) --endpoint $(ENDPOINT)
