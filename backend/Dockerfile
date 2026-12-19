FROM python:3.12.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock && pip check && useradd -m resolve && mkdir -p /data/uploads && chown resolve /data/uploads
COPY --chown=resolve . .
USER resolve
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--no-access-log"]
