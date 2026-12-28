# Déploiement Cloud SunuGL Studio (Render / Railway / Fly.io / VPS Docker)
# Embarque Python 3.12 + Node.js + SQLite3 pour l'exécution multi-langages en direct !
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    nodejs \
    gcc \
    g++ \
    libc6-dev \
    php-cli \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8080

CMD ["python", "web_app.py", "--host", "0.0.0.0", "--no-browser"]
