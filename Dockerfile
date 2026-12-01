# One image for every Python workload: the API behind the web interface (default command),
# the scheduled jobs (ingestion, dbt, forecast, treasury note) and ad-hoc CLI use. The web
# interface itself is a separate Next.js image (frontend/Dockerfile).
#   docker build -t liquidity-intelligence .
#   docker run -p 8030:8030 --env-file .env -e LIQ_SQL__SERVER=host.docker.internal \
#     liquidity-intelligence
#   docker run --env-file .env liquidity-intelligence liquidity forecast
FROM python:3.11.18-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_HTTP_TIMEOUT=180

# Microsoft ODBC Driver 18 for SQL Server (pyodbc and dbt-sqlserver), Debian updates.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends curl gnupg ca-certificates \
    && curl -fsSL https://packages.microsoft.com/keys/microsoft.asc \
       | gpg --dearmor -o /usr/share/keyrings/microsoft-prod.gpg \
    && echo "deb [arch=amd64 signed-by=/usr/share/keyrings/microsoft-prod.gpg] https://packages.microsoft.com/debian/12/prod bookworm main" \
       > /etc/apt/sources.list.d/mssql-release.list \
    && apt-get update \
    && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18 unixodbc \
    && apt-get purge -y curl gnupg && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*
# The application runs from its own uv virtual environment: the base image's pip,
# setuptools and wheel are never used, so they leave the image (and its CVE surface).
RUN rm -rf /usr/local/lib/python3.11/site-packages/pip* \
       /usr/local/lib/python3.11/site-packages/setuptools* \
       /usr/local/lib/python3.11/site-packages/wheel* \
       /usr/local/lib/python3.11/site-packages/_distutils_hack \
       /usr/local/lib/python3.11/site-packages/distutils-precedence.pth \
       /usr/local/bin/pip /usr/local/bin/pip3 /usr/local/bin/pip3.11 /usr/local/bin/wheel
COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /usr/local/bin/uv

WORKDIR /app
# Dependencies first: this layer is cached until uv.lock changes.
COPY pyproject.toml uv.lock .python-version README.md ./
RUN uv sync --locked --no-dev --no-install-project

COPY src ./src
COPY contracts ./contracts
COPY dbt ./dbt
COPY functions ./functions
RUN uv sync --locked --no-dev \
    && rm -rf dbt/target dbt/logs

# Non-root runtime user. dbt writes its compiled artefacts under /tmp.
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin liquidity
USER 10001

ENV PATH="/app/.venv/bin:${PATH}" \
    LIQ_ENV=azure \
    LIQ_LOG_FORMAT=json \
    LIQ_CONTRACTS_DIR=/app/contracts \
    LIQ_SQL__DRIVER="ODBC Driver 18 for SQL Server" \
    DBT_TARGET_PATH=/tmp/dbt-target \
    DBT_LOG_PATH=/tmp/dbt-logs \
    LIQ_REPORTS_DIR=/tmp/reports
EXPOSE 8030
# Liveness only: /api/health also checks the database, which may legitimately be paused.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8030/api/openapi.json')"
CMD ["liquidity", "api", "--host", "0.0.0.0", "--port", "8030"]
