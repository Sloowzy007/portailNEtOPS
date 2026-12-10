FROM python:3.12-slim

# Journaux affiches tout de suite (docker compose logs), pas de fichiers .pyc
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# iputils-ping : necessaire pour le controle ICMP depuis le conteneur
RUN apt-get update \
    && apt-get install -y --no-install-recommends iputils-ping \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# L'application ne tourne pas en root ; seul le dossier des migrations lui reste modifiable
# (flask db migrate y ecrit les nouveaux fichiers)
RUN useradd --system --no-create-home --uid 10001 netops \
    && chown -R netops:netops /app/migrations
USER netops

EXPOSE 8000
CMD ["gunicorn", "-b", "0.0.0.0:8000", "--worker-class", "gthread", "--workers", "2", "--threads", "4", "wsgi:app"]
