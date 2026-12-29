FROM node:24.14.0-bookworm-slim AS node
WORKDIR /src
COPY package*.json ./
COPY apps/admin/package.json apps/admin/package.json
COPY apps/render-cli/package.json apps/render-cli/package.json
COPY packages/editor-core/package.json packages/editor-core/package.json
COPY packages/renderer/package.json packages/renderer/package.json
RUN npm ci --no-fund --no-audit
COPY vite.config.ts tsconfig.json ./
COPY apps apps
COPY packages packages
COPY scripts scripts
COPY contracts contracts
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13.10 AS uv
FROM python:3.12-slim-bookworm
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources && apt-get update && apt-get install -y --no-install-recommends nginx supervisor libstdc++6 && rm -rf /var/lib/apt/lists/* && groupadd -g 2300 private && useradd -u 2301 -g private api && useradd -u 2302 -g private builder
WORKDIR /opt/site
COPY --from=uv /uv /usr/local/bin/uv
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY uv.lock pyproject.toml ./
RUN uv sync --frozen --no-dev --no-install-project
COPY services services
COPY contracts/*.json contracts/
COPY docker docker
COPY --from=node /src/apps/render-cli/dist apps/render-cli/dist
COPY --from=node /src/apps/admin/dist apps/admin/dist
COPY docker/supervisord.conf /etc/supervisor/supervisord.conf
RUN chmod -R a+rX,go-w services contracts docker apps && chmod 644 /etc/supervisor/supervisord.conf
ENV PATH=/opt/site/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8000 8080
ENTRYPOINT ["python","-m","docker.entry"]
