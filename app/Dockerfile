FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV POETRY_VIRTUALENVS_CREATE=false
ENV POETRY_NO_INTERACTION=1

WORKDIR /app
RUN pip install --no-cache-dir poetry
COPY pyproject.toml poetry.lock ./
RUN poetry install --no-root --only main --no-cache

COPY src/ ./src/
COPY alembic/ ./alembic/
COPY alembic.ini ./
RUN useradd --create-home appuser \
    && mkdir -p data/pdfs \
    && chown -R appuser:appuser /app/data

USER appuser

EXPOSE 8000

CMD ["sh", "-c", "uvicorn src.core.main:app --host 0.0.0.0 --port ${PORT:-8000}"]