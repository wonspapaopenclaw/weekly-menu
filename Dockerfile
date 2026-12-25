FROM python:3.12-slim

WORKDIR /app

# deps
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# app
COPY . .

# SQLite lives in data/ -> keep it in a volume so it survives container restarts
VOLUME ["/app/data"]

ENV PORT=5000
# From a container, LM Studio on the host is usually reached at host.docker.internal.
# On Synology/Linux you must add:  --add-host=host.docker.internal:host-gateway
# Override at run time:  -e LMSTUDIO_URL=http://<host-ip>:1234/v1
ENV LMSTUDIO_URL=http://host.docker.internal:1234/v1
ENV LMSTUDIO_MODEL=allenai/olmocr-2-7b

EXPOSE 5000
CMD ["gunicorn", "-b", "0.0.0.0:5000", "--timeout", "300", "app:app"]
