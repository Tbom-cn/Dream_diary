# Dream Diary 前端镜像：node 构建 dist → caddy 托管（里程碑 10 部署产物；构建 context = 仓库根）
FROM node:22-alpine AS build

WORKDIR /src

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
RUN npm run build

FROM caddy:2-alpine

COPY --from=build /src/dist /srv/dist
COPY deploy/Caddyfile /etc/caddy/Caddyfile
