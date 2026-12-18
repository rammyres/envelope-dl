FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FONT_DIR=/app/fonts

# Fonte substituta (métrica parecida com a BB) caso as fontes BB não sejam montadas
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-crosextra-carlito fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py ./
COPY assets ./assets
COPY static ./static
COPY templates ./templates

RUN useradd --system --uid 10001 --no-create-home app
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=2)" || exit 1

# Sem log de acesso: o gunicorn já não registra requisições por padrão (não passe
# --access-logfile "", pois a string vazia é tratada como caminho de arquivo e quebra o boot).
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--no-control-socket", "app:app"]
