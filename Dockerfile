FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir -r requirements.txt

RUN addgroup --system app \
    && adduser --system --ingroup app app

COPY --chown=app:app . .
RUN chmod +x /app/docker/entrypoint.sh \
    && mkdir -p /app/instance/uploads \
    && chown -R app:app /app/instance

USER app

EXPOSE 5000

ENTRYPOINT ["/app/docker/entrypoint.sh"]
