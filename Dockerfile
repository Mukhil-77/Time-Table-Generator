# One image recipe for every service:  docker build --build-arg SERVICE=schedule --build-arg MODULE=schedule_service.main:app .
FROM python:3.12-slim
ARG SERVICE
ARG MODULE
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MODULE=${MODULE} SERVICE=${SERVICE}
WORKDIR /app
COPY libs/common /app/libs/common
COPY services/${SERVICE}/requirements.txt /tmp/req.txt
RUN pip install --no-cache-dir /app/libs/common -r /tmp/req.txt "psycopg[binary]>=3.1" && useradd -m app
COPY services/${SERVICE} /app/services/${SERVICE}
COPY frontend/dist /app/frontend/dist
ENV PYTHONPATH=/app/libs/common:/app/services/${SERVICE} FRONTEND_DIST=/app/frontend/dist DATA_DIR=/data
RUN mkdir -p /data && chown app /data
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/health' if '$SERVICE' != 'gateway' else 'http://127.0.0.1:8000/api/health')"
CMD uvicorn ${MODULE} --host 0.0.0.0 --port 8000 --proxy-headers
