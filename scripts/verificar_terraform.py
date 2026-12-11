#!/usr/bin/env python3
"""
AgroSense — Verificación estática del Terraform (complementa terraform validate).

Revisa sin descargar providers:
  1. Que todos los .tf se puedan parsear (sintaxis HCL).
  2. Que cada llamada a módulo pase variables que existen y todas las obligatorias.
  3. Que cada module.X.Y y var.Z usados existan.
  4. Que cada plantilla de política (.json.tftpl) genere JSON válido.
  5. Menor privilegio: ningún Allow con Action "*" / "servicio:*" ni Resource "*".

Uso:  pip install python-hcl2   ·   python scripts/verificar_terraform.py
"""
import json
import re
import sys
from pathlib import Path

import hcl2

RAIZ = Path(__file__).resolve().parent.parent / "terraform"
errores, avisos = [], []


def cargar(dir_):
    datos = {"variable": {}, "output": {}, "module": {}, "texto": ""}
    for tf in sorted(dir_.glob("*.tf")):
        texto = tf.read_text(encoding="utf-8")
        datos["texto"] += texto
        try:
            doc = hcl2.loads(texto)
        except Exception as exc:  # noqa: BLE001
            errores.append(f"{tf.relative_to(RAIZ)}: error de sintaxis HCL: {exc}")
            continue
        for bloque in ("variable", "output", "module"):
            for item in doc.get(bloque, []):
                for nombre, cuerpo in item.items():
                    datos[bloque][nombre.strip('"')] = cuerpo
    return datos


modulos = {d.name: cargar(d) for d in sorted((RAIZ / "modules").iterdir()) if d.is_dir()}
entornos = {d.name: cargar(d) for d in sorted((RAIZ / "envs").iterdir()) if d.is_dir()}

# --- 2 y 3: coherencia entre módulos -------------------------------------
for origen, datos in {**{f"modules/{k}": v for k, v in modulos.items()},
                      **{f"envs/{k}": v for k, v in entornos.items()}}.items():
    for llamada, cuerpo in datos["module"].items():
        destino = Path(str(cuerpo["source"]).strip('"')).name
        if destino not in modulos:
            errores.append(f"{origen}: módulo '{llamada}' apunta a fuente inexistente {cuerpo['source']}")
            continue
        vars_dest = modulos[destino]["variable"]
        pasadas = {k.strip('"') for k in cuerpo if not k.startswith("__") and k not in ("source", "depends_on", "providers")}
        for k in pasadas - vars_dest.keys():
            errores.append(f"{origen}: module.{llamada} pasa '{k}', que no es variable de {destino}")
        for k, v in vars_dest.items():
            if "default" not in v and k not in pasadas:
                errores.append(f"{origen}: module.{llamada} no pasa la variable obligatoria '{k}'")
    for m in set(re.findall(r"module\.(\w+)\.(\w+)", datos["texto"])):
        llamada, salida = m
        if llamada not in datos["module"]:
            errores.append(f"{origen}: usa module.{llamada}, que no está declarado")
            continue
        destino = Path(str(datos["module"][llamada]["source"]).strip('"')).name
        if salida not in modulos[destino]["output"]:
            errores.append(f"{origen}: module.{llamada}.{salida} no es output de {destino}")
    for v in set(re.findall(r"\bvar\.(\w+)", datos["texto"])):
        if v not in datos["variable"]:
            errores.append(f"{origen}: usa var.{v}, que no está declarada")
    for v in datos["variable"]:
        if not re.search(rf"\bvar\.{v}\b", datos["texto"]):
            avisos.append(f"{origen}: la variable '{v}' no se usa")

# --- 4 y 5: plantillas de políticas ---------------------------------------
def renderizar(texto):
    texto = re.sub(r"%\{\s*if\s+\w+\s*\}(.*?)%\{\s*endif\s*\}", r"\1", texto, flags=re.S)
    texto = texto.replace("$${", "\x00")
    texto = re.sub(r"\$\{(\w+)\}", lambda m: f"arn:aws:x:::{m.group(1)}", texto)
    return texto.replace("\x00", "${")


politicas = sorted(RAIZ.glob("modules/*/policies/*.json.tftpl"))
for p in politicas:
    nombre = p.relative_to(RAIZ)
    try:
        doc = json.loads(renderizar(p.read_text(encoding="utf-8")))
    except json.JSONDecodeError as exc:
        errores.append(f"{nombre}: JSON inválido: {exc}")
        continue
    for st in doc["Statement"]:
        if st["Effect"] != "Allow":
            continue
        acciones = st.get("Action", [])
        acciones = [acciones] if isinstance(acciones, str) else acciones
        for a in acciones:
            if a == "*" or a.endswith(":*"):
                errores.append(f"{nombre}: {st.get('Sid')} permite la acción comodín {a}")
        recursos = st.get("Resource", [])
        recursos = [recursos] if isinstance(recursos, str) else recursos
        if "*" in recursos:
            errores.append(f"{nombre}: {st.get('Sid')} permite Resource '*'")

print(f"Módulos: {len(modulos)} · entornos: {len(entornos)} · políticas JSON: {len(politicas)}")
for a in avisos:
    print(f"  aviso  {a}")
for e in errores:
    print(f"  ERROR  {e}")
print("OK: sintaxis, referencias y menor privilegio" if not errores else f"{len(errores)} error(es)")
sys.exit(1 if errores else 0)
