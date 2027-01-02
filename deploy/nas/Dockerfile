# Build staticweb:source first using docker/Dockerfile from the project root.
FROM staticweb:source
ENV ADMIN_SIMPLE_HTTP=true ADMIN_ANY_HOST=true ADMIN_USERNAME=admin SITE_PORT=28081 \
    DATA_DIR=/data RELEASE_DIR=/releases PROBE_URL=http://127.0.0.1:8091/ \
    APP_VERSION=1.1.0-rc.15-nas
HEALTHCHECK --interval=15s --timeout=8s --start-period=40s --retries=5 CMD ["python","-m","docker.health"]
