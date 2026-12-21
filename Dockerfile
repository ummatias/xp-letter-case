# Node stage: installs the Rivet runtime from the lockfile.
FROM node:20-slim AS node-deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --omit=dev

# Runtime: Python pipeline, plus the node binary it shells out to for Rivet.
FROM python:3.11-slim
COPY --from=node-deps /usr/local/bin/node /usr/local/bin/node

ENV MPLBACKEND=Agg \
    MPLCONFIGDIR=/tmp/matplotlib \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTEST_ADDOPTS="-p no:cacheprovider"

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY --from=node-deps /app/node_modules ./node_modules
COPY . .

RUN useradd --uid 1000 --create-home app && mkdir -p output && chown app output
USER app

ENTRYPOINT ["python", "run.py"]
CMD ["--as-of", "2025-05-07", "--no-llm"]
