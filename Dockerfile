FROM node:22-slim AS web
WORKDIR /ui
COPY package*.json ./
RUN npm ci
COPY index.html tsconfig.json *.ts *.tsx *.css *.cjs ./
RUN npm run build
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m qc && mkdir /state && chown qc /state
COPY app.py engine.py planner.py monitor.py providers.py accounts.py knowledge.py ./
COPY --from=web /ui/dist dist
USER qc
CMD ["uvicorn","app:app","--host","0.0.0.0","--port","8090","--no-access-log","--no-proxy-headers"]
