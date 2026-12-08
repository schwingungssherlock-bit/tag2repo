# Multi-Stage-Build: React-Oberfläche + TypeScript Hono Backend (Tag 13)
FROM node:22-slim AS web-build
WORKDIR /web
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM node:22-slim
WORKDIR /app
COPY api-ts/package*.json ./api-ts/
RUN cd api-ts && npm ci
COPY api-ts ./api-ts
COPY data ./data
COPY skills ./skills
COPY evals ./evals
COPY --from=web-build /web/dist ./web/dist
RUN cd api-ts && npm run build
USER node
EXPOSE 8000
ENV FLOWDESK_UMGEBUNG=staging
CMD ["node", "api-ts/dist/server.js"]
