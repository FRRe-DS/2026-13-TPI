FROM python:3.10.19-slim-bookworm

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

COPY crear_tablas.py .

# OpenTelemetry (equipo DevOps, ver devops/contrato-devops-m5.md). opentelemetry-instrument
# configura el SDK al arrancar y autoinstrumenta FastAPI, SQLAlchemy, httpx y logging, sin
# cambios en el código. El destino se pasa al contenedor: OTEL_EXPORTER_OTLP_ENDPOINT y, para
# Grafana Cloud, OTEL_EXPORTER_OTLP_HEADERS (con "Basic%20" en lugar de "Basic ").
# OTEL_SDK_DISABLED=true apaga la telemetría.
ENV OTEL_SERVICE_NAME=m5-g13 \
    OTEL_RESOURCE_ATTRIBUTES=service.namespace=m5,m5.impl=G13 \
    OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf \
    OTEL_TRACES_EXPORTER=otlp \
    OTEL_METRICS_EXPORTER=otlp \
    OTEL_LOGS_EXPORTER=otlp \
    OTEL_METRIC_EXPORT_INTERVAL=15000 \
    OTEL_SEMCONV_STABILITY_OPT_IN=http \
    OTEL_PYTHON_LOGGING_AUTO_INSTRUMENTATION_ENABLED=true \
    OTEL_PYTHON_LOG_CORRELATION=true

EXPOSE 8000

CMD ["opentelemetry-instrument", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
