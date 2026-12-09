FROM node:22-bookworm-slim AS khalkha
WORKDIR /converter
COPY tools/khalkha/package.json tools/khalkha/package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund

FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/data

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
COPY --from=khalkha /converter/node_modules ./tools/khalkha/node_modules

# веб-сервер мини-приложений (bot/webapp.py): /jangar/ — «Джангар», /healthz — проверка
EXPOSE 8080

# база и лог фидбэка живут в volume, иначе пропадут при пересборке образа
VOLUME ["/data"]

CMD ["python", "-m", "bot.main"]
