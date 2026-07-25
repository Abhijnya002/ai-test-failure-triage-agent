FROM python:3.12-slim

# git is used by the recent_changes tool to read commit history of a mounted repo
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Dependencies first so image layers cache across source edits
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN pip install --no-cache-dir --no-deps -e .

COPY samples/ ./samples/

# Analysed repos are mounted read-only here; see docker-compose.yml
RUN mkdir -p /workspace
ENV TRIAGE_REPO_ROOT=/workspace

# git refuses to read history for a repo owned by another uid
RUN git config --global --add safe.directory /workspace

ENTRYPOINT ["triage"]
CMD ["--help"]
