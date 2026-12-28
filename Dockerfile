FROM node:22-bookworm-slim AS frontend-build
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/vite.config.js ./
COPY frontend/src ./src
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.lock.txt ./
RUN pip install --no-cache-dir -r requirements.lock.txt \
    && install -d -o 10001 -g 10001 /app/data/runtime
COPY app.py hosted_app.py llm_layer.py model_client.py pipeline.py prepare_clean_corpus.py risk_methodology.py validators.py docx_exporter.py docx_importer.py product_review.py ./
COPY reports/LegalTech-stage3-revision.html reports/LegalTech-stage4.html ./reports/
COPY --from=frontend-build /build/dist ./frontend/dist
USER 10001:10001
CMD ["sh", "-c", "exec uvicorn hosted_app:app --host 0.0.0.0 --port \"${PORT:-8000}\""]
