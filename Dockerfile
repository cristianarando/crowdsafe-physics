FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Create a non-root user for safe execution.
RUN useradd --create-home --shell /bin/bash crowdsafe

COPY pyproject.toml requirements.txt README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY src ./src
COPY data ./data
COPY outputs/empirical ./outputs/empirical
COPY examples ./examples

RUN pip install --upgrade pip && pip install . \
    && chown -R crowdsafe:crowdsafe /app

USER crowdsafe
EXPOSE 8000

CMD ["crowdsafe", "serve", "--host", "0.0.0.0", "--port", "8000"]
