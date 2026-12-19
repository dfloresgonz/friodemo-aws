#!/bin/bash
# Arma el paquete del agente para AgentCore Runtime (Linux ARM, Python 3.13). Después: cd infra && terraform apply
set -euo pipefail
cd "$(dirname "$0")/.."
destino="$PWD/infra/.build"
mkdir -p "$destino"
trabajo=$(mktemp -d "$destino/agente.XXXXXX")
uv pip install -q --python-platform aarch64-manylinux2014 --python-version 3.13 --only-binary :all: --target "$trabajo" -r runtime/requirements.txt
cp -R frio documentos tablas.json runtime/main.py "$trabajo/"
# Los lanzadores apuntan al Python de esta computadora: se cambian por el del runtime.
find "$trabajo/bin" -type f ! -name opentelemetry-instrument -delete
sed -i.bak '1s|^#!.*|#!/usr/bin/env python3|' "$trabajo/bin/opentelemetry-instrument" && rm "$trabajo/bin/opentelemetry-instrument.bak"
chmod -R u=rwX,go=rX "$trabajo"
(cd "$trabajo" && zip -qr "$trabajo.zip" . -x '*__pycache__*')
mv "$trabajo.zip" "$destino/agente.zip"
rm -rf "${trabajo:?}"
du -h "$destino/agente.zip"
