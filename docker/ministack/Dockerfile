# MiniStack 1.6.1 + DuckDB (para que Athena ejecute SQL real sobre el historial).
#
# Por qué existe: en Windows, MiniStack nativo crea los recursos pero NO puede
# ejecutar Lambdas (usa pass_fds, que no existe en Windows). Dentro de este
# contenedor Linux sí. Base Debian (no Alpine) porque DuckDB no publica wheels
# para musl.
#
#   docker build -t agrosense-ministack docker/ministack
#   docker run -d --name ministack -p 4566:4566 agrosense-ministack
FROM python:3.12-slim

RUN pip install --no-cache-dir "ministack==1.6.1" "duckdb>=1.0" "boto3>=1.34"

# Mismos valores que la imagen oficial ministackorg/ministack:1.6.1
ENV GATEWAY_PORT=4566 \
    LOG_LEVEL=INFO \
    LAMBDA_EXECUTOR=local \
    USE_SSL=0 \
    PYTHONUNBUFFERED=1

EXPOSE 4566
CMD ["ministack"]
