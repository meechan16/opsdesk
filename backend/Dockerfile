FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
# Optional build secret "extra_ca" lets builds behind a TLS-inspecting proxy trust its CA.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export PIP_CERT=/run/secrets/extra_ca; fi; \
    pip install --no-cache-dir -r requirements.txt
COPY . .
RUN DJANGO_SECRET_KEY=build python manage.py collectstatic --noinput >/dev/null \
    && useradd --create-home --uid 1000 app && chown -R app /app
USER app
EXPOSE 8000
CMD ["sh", "/app/entrypoint.sh"]
