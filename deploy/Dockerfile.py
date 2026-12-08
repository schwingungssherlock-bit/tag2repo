# Multi-Stage-Build: React-Oberfläche + Python FastAPI Backend (Tag 13)
FROM node:22-slim AS web-build
WORKDIR /web
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
RUN useradd --create-home appuser
COPY api-py/requirements.txt ./api-py/
RUN pip install --no-cache-dir -r api-py/requirements.txt
COPY api-py ./api-py
COPY data ./data
COPY skills ./skills
COPY evals ./evals
COPY --from=web-build /web/dist ./web/dist
RUN chown -R appuser:appuser /app
USER appuser
EXPOSE 8000
ENV FLOWDESK_UMGEBUNG=staging
CMD ["uvicorn", "flowdesk.main:app", "--app-dir", "api-py", "--host", "0.0.0.0", "--port", "8000"]
